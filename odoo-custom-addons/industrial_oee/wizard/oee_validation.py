from datetime import datetime, timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

from ..tools import oee_math

TOLERANCE = 0.1   # percentage points
MIN_HISTORY = 3   # failures needed before the first prediction


class OeeValidation(models.TransientModel):
    """Phase 4: checks the engine against raw data and backtests the MTBF."""
    _name = 'oee.validation'
    _description = 'OEE Validation'

    date_from = fields.Date(required=True, default=lambda self: fields.Date.context_today(self) - timedelta(days=60))
    date_to = fields.Date(required=True, default=lambda self: fields.Date.context_today(self) - timedelta(days=1),
                          help="Use completed days: the SQL check ignores the timers and quantities of the work in progress.")
    kpi_line_ids = fields.One2many('oee.validation.kpi', 'validation_id', 'KPI Verification', readonly=True)
    failure_line_ids = fields.One2many('oee.validation.failure', 'validation_id', 'Failure Backtest', readonly=True)
    state = fields.Selection([('draft', 'To run'), ('passed', 'Passed'), ('failed', 'Failed')],
                             default='draft', readonly=True)
    max_deviation = fields.Float('Largest KPI Deviation (points)', readonly=True, digits=(16, 4))
    mape = fields.Float('Mean Absolute Error of the MTBF Prediction (%)', readonly=True, digits=(16, 1))
    observed_reliability = fields.Float(
        'Failures After the Preventive Interval (%)', readonly=True, digits=(16, 1),
        help="Share of failures that a service at the recommended interval would have preceded. "
             "To be compared with the target reliability.")
    prediction_count = fields.Integer('Predictions', readonly=True)

    @api.depends('date_from', 'date_to')
    def _compute_display_name(self):
        for wizard in self:
            wizard.display_name = _("Validation %(start)s - %(end)s", start=wizard.date_from, end=wizard.date_to)

    @api.constrains('date_from', 'date_to')
    def _check_dates(self):
        for wizard in self:
            if wizard.date_from > wizard.date_to:
                raise ValidationError(_("The start date must be before the end date."))

    def action_validate(self):
        self.ensure_one()
        workcenters = self.env['mrp.workcenter'].search(
            [('company_id', 'in', [False] + self.env.companies.ids)])
        kpis = [values for values in map(self._verify_kpi, workcenters) if values]
        if not kpis:
            raise UserError(_("There is no OEE record on this period. Run the analysis first."))
        failures = [line for workcenter in workcenters for line in self._backtest(workcenter)]
        predicted = [line for line in failures if line['predicted_hours']]
        self.write({
            'kpi_line_ids': [fields.Command.clear()] + [fields.Command.create(v) for v in kpis],
            'failure_line_ids': [fields.Command.clear()] + [fields.Command.create(v) for v in failures],
            'max_deviation': max(line['deviation'] for line in kpis),
            'state': 'passed' if all(line['passed'] for line in kpis) else 'failed',
            'prediction_count': len(predicted),
            'mape': sum(line['error'] for line in predicted) / len(predicted) if predicted else 0.0,
            'observed_reliability': 100.0 * sum(line['avoidable'] for line in predicted) / len(predicted)
            if predicted else 0.0,
        })
        return True

    def _verify_kpi(self, workcenter):
        engine = workcenter._get_oee_totals(self.date_from, self.date_to)
        if not engine['count']:
            return False
        loading, valuable = self._recompute_from_sql(workcenter)
        reference = 100.0 * valuable / loading if loading else 0.0
        deviation = abs(engine['oee'] - reference)
        return {
            'workcenter_id': workcenter.id, 'days': self.env['oee.record']._read_group([
                ('workcenter_id', '=', workcenter.id), ('date', '>=', self.date_from), ('date', '<=', self.date_to)],
                [], ['date:count_distinct'])[0][0],
            'availability': engine['availability'], 'performance': engine['performance'],
            'quality': engine['quality'], 'engine_oee': engine['oee'], 'reference_oee': reference,
            'native_oee': workcenter.oee, 'deviation': deviation, 'passed': deviation <= TOLERANCE,
        }

    def _recompute_from_sql(self, workcenter):
        """Second, independent calculation: OEE = good pieces x rated cycle / loading time.

        It reads the source tables directly, never oee_record nor the engine, and
        does not go through A, P and Q. Limits: it ignores public holidays, assumes
        logs do not cross midnight, and expects scrap in the product unit.
        """
        self.env.flush_all()
        self.env.cr.execute("""
            WITH logs AS (
                SELECT p.workorder_id, p.duration, p.loss_type,
                       COALESCE(l.is_planned_stop, FALSE) AS planned,
                       p.date_start AT TIME ZONE 'UTC' AT TIME ZONE %(tz)s AS t0,
                       p.date_end AT TIME ZONE 'UTC' AT TIME ZONE %(tz)s AS t1
                  FROM mrp_workcenter_productivity p
                  JOIN mrp_workcenter_productivity_loss l ON l.id = p.loss_id
                 WHERE p.workcenter_id = %(workcenter)s AND p.date_end IS NOT NULL
            ), period AS (
                SELECT * FROM logs WHERE t0::date BETWEEN %(date_from)s AND %(date_to)s
            ), shifts AS (
                SELECT d.day + a.hour_from * INTERVAL '1 hour' AS s0,
                       LEAST(d.day + a.hour_to * INTERVAL '1 hour', %(now)s) AS s1
                  FROM (SELECT DISTINCT t0::date::timestamp AS day FROM period) d
                  JOIN resource_calendar_attendance a
                    ON a.calendar_id = %(calendar)s
                   AND a.dayofweek::int = EXTRACT(ISODOW FROM d.day)::int - 1
                   AND COALESCE(a.day_period, '') <> 'lunch'
                   AND d.day + a.hour_from * INTERVAL '1 hour' < %(now)s
            ), opening AS (
                SELECT COALESCE((SELECT SUM(EXTRACT(EPOCH FROM s1 - s0)) / 60 FROM shifts), 0)
                     + COALESCE((SELECT SUM(duration) FROM period
                                  WHERE loss_type IN ('productive', 'performance')), 0)
                     - COALESCE((SELECT SUM(EXTRACT(EPOCH FROM LEAST(p.t1, s.s1) - GREATEST(p.t0, s.s0))) / 60
                                   FROM period p JOIN shifts s ON p.t0 < s.s1 AND p.t1 > s.s0
                                  WHERE p.loss_type IN ('productive', 'performance')), 0) AS minutes
            ), run AS (
                SELECT l.workorder_id, SUM(l.duration) AS total,
                       SUM(l.duration) FILTER (WHERE l.t0::date BETWEEN %(date_from)s AND %(date_to)s) AS inside
                  FROM logs l
                 WHERE l.loss_type IN ('productive', 'performance') AND l.workorder_id IS NOT NULL
                 GROUP BY l.workorder_id
            ), good AS (
                SELECT SUM(
                    GREATEST(w.qty_produced - COALESCE(w.oee_defect_qty, 0) - COALESCE((
                        SELECT SUM(s.scrap_qty) FROM stock_scrap s
                         WHERE s.workorder_id = w.id AND s.state = 'done' AND s.product_id = m.product_id), 0), 0)
                    * COALESCE(NULLIF(o.ideal_cycle_time, 0), o.time_cycle_manual)
                    / COALESCE((SELECT c.capacity FROM mrp_workcenter_capacity c
                                 WHERE c.workcenter_id = w.workcenter_id AND c.product_id = m.product_id),
                               wc.default_capacity)
                    * run.inside / NULLIF(run.total, 0)) AS minutes
                  FROM run
                  JOIN mrp_workorder w ON w.id = run.workorder_id
                  JOIN mrp_production m ON m.id = w.production_id
                  JOIN mrp_routing_workcenter o ON o.id = w.operation_id
                  JOIN mrp_workcenter wc ON wc.id = w.workcenter_id
            )
            SELECT opening.minutes - COALESCE((SELECT SUM(duration) FROM period WHERE planned), 0),
                   COALESCE(good.minutes, 0)
              FROM opening, good
        """, {
            'now': datetime.now(workcenter._get_plant_tz()).replace(tzinfo=None),
            'tz': workcenter._get_plant_tz().zone, 'workcenter': workcenter.id,
            'calendar': workcenter.resource_calendar_id.id,
            'date_from': self.date_from, 'date_to': self.date_to,
        })
        loading, valuable = self.env.cr.fetchone()
        return float(loading), float(valuable)

    def _backtest(self, workcenter):
        """Predict each failure using only the failures that came before it."""
        start = workcenter._to_utc(self.date_from)
        stop = workcenter._to_utc(self.date_to + timedelta(days=1))
        history = workcenter._get_failure_history(start, stop)[0]
        lines = []
        for rank, (actual, _repair, log) in enumerate(history):
            predicted = interval = 0.0
            if rank >= MIN_HISTORY:
                predicted = oee_math.mean_time(sum(item[0] for item in history[:rank]), rank)
                interval = oee_math.preventive_interval(predicted, workcenter.reliability_target)
            lines.append({
                'workcenter_id': workcenter.id, 'failure_number': rank + 1,
                'failure_date': log.date_start, 'description': log.description or log.loss_id.name,
                'actual_hours': actual, 'predicted_hours': predicted, 'interval_hours': interval,
                'error': 100.0 * abs(predicted - actual) / actual if predicted and actual else 0.0,
                'avoidable': bool(predicted) and actual >= interval,
            })
        return lines


class OeeValidationKpi(models.TransientModel):
    _name = 'oee.validation.kpi'
    _description = 'OEE KPI Verification Line'

    validation_id = fields.Many2one('oee.validation', required=True, ondelete='cascade')
    workcenter_id = fields.Many2one('mrp.workcenter', 'Work Center')
    days = fields.Integer('Active Days')
    availability = fields.Float('Availability (%)', digits=(16, 2))
    performance = fields.Float('Performance (%)', digits=(16, 2))
    quality = fields.Float('Quality (%)', digits=(16, 2))
    engine_oee = fields.Float('Module OEE (%)', digits=(16, 2))
    reference_oee = fields.Float('Independent SQL OEE (%)', digits=(16, 2))
    native_oee = fields.Float('Odoo Native OEE (%)', digits=(16, 2),
                              help="Value displayed by Odoo: productive time / logged time over the last month. Rejects are never "
                                   "counted, and slow running only beyond the expected duration of an order. "
                                   "Shown for information.")
    deviation = fields.Float('Deviation (points)', digits=(16, 4))
    passed = fields.Boolean()


class OeeValidationFailure(models.TransientModel):
    _name = 'oee.validation.failure'
    _description = 'Failure Backtest Line'

    validation_id = fields.Many2one('oee.validation', required=True, ondelete='cascade')
    workcenter_id = fields.Many2one('mrp.workcenter', 'Work Center')
    failure_number = fields.Integer('Failure')
    failure_date = fields.Datetime()
    description = fields.Char('Cause')
    actual_hours = fields.Float('Actual Run Hours', digits=(16, 1))
    predicted_hours = fields.Float('Predicted MTBF (h)', digits=(16, 1))
    interval_hours = fields.Float('Preventive Interval (h)', digits=(16, 1))
    error = fields.Float('Error (%)', digits=(16, 1))
    avoidable = fields.Boolean('Service Due Before Failure')
