from datetime import datetime, time, timedelta

import pytz

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

from ..tools import oee_math

# Below this number of failures an MTBF is not used to trigger a decision.
MIN_FAILURES = 2


class MrpWorkcenter(models.Model):
    _inherit = 'mrp.workcenter'

    line_id = fields.Many2one('industrial.line', 'Production Line', check_company=True, index=True)
    equipment_ids = fields.One2many('maintenance.equipment', 'workcenter_id', 'Equipment')
    oee_record_ids = fields.One2many('oee.record', 'workcenter_id', 'OEE Records')
    oee_alert_ids = fields.One2many('oee.alert', 'workcenter_id', 'OEE Alerts')
    open_alert_count = fields.Integer(compute='_compute_open_alert_count')

    oee_alert_threshold = fields.Float(
        'OEE Alert Threshold', default=65.0,
        help="An alert is raised when the rolling OEE falls below this percentage.")
    oee_window_days = fields.Integer('Rolling Window (days)', default=7)
    reliability_window_days = fields.Integer('Reliability Window (days)', default=90)
    reliability_target = fields.Float(
        'Target Reliability', default=70.0,
        help="Minimum probability of running without failure until the next preventive "
             "action. It sets the preventive interval T = -MTBF x ln(R).")
    auto_maintenance_request = fields.Boolean('Create Maintenance Requests', default=True)

    rolling_oee = fields.Float('Rolling OEE', compute='_compute_oee_indicators', digits=(16, 1))
    oee_status = fields.Selection([
        ('no_data', 'No data'),
        ('good', 'On target'),
        ('warning', 'Below target'),
        ('critical', 'Critical'),
    ], compute='_compute_oee_indicators', string='OEE Status')
    failure_count = fields.Integer('Failures', compute='_compute_oee_indicators')
    mtbf_hours = fields.Float('MTBF (h)', compute='_compute_oee_indicators', digits=(16, 1))
    mttr_hours = fields.Float('MTTR (h)', compute='_compute_oee_indicators', digits=(16, 2))
    pm_interval_hours = fields.Float('Preventive Interval (h)', compute='_compute_oee_indicators', digits=(16, 1))
    hours_since_maintenance = fields.Float('Run Hours Since Service', compute='_compute_oee_indicators', digits=(16, 1))

    @api.constrains('oee_alert_threshold', 'oee_target', 'reliability_target',
                    'oee_window_days', 'reliability_window_days')
    def _check_oee_settings(self):
        for workcenter in self:
            if not 0 <= workcenter.oee_alert_threshold <= workcenter.oee_target <= 100:
                raise ValidationError(_("Expected 0 <= OEE alert threshold <= OEE target <= 100."))
            if not 0 < workcenter.reliability_target < 100:
                raise ValidationError(_("The target reliability must be strictly between 0 and 100 %."))
            if workcenter.oee_window_days < 1 or workcenter.reliability_window_days < 1:
                raise ValidationError(_("Analysis windows must last at least one day."))

    @api.depends('oee_alert_ids.state')
    def _compute_open_alert_count(self):
        counts = dict(self.env['oee.alert']._read_group(
            [('workcenter_id', 'in', self.ids), ('state', '!=', 'done')],
            ['workcenter_id'], ['__count']))
        for workcenter in self:
            workcenter.open_alert_count = counts.get(workcenter, 0)

    @api.depends('oee_record_ids.valuable_time', 'oee_record_ids.loading_time', 'time_ids.duration',
                 'oee_target', 'oee_alert_threshold', 'reliability_target',
                 'oee_window_days', 'reliability_window_days')
    def _compute_oee_indicators(self):
        for workcenter in self:
            totals = workcenter._get_oee_totals()
            workcenter.rolling_oee = totals['oee']
            workcenter.oee_status = workcenter._get_oee_status(totals)
            figures = workcenter._get_reliability()
            workcenter.failure_count = figures['failures']
            workcenter.mtbf_hours = figures['mtbf']
            workcenter.mttr_hours = figures['mttr']
            workcenter.pm_interval_hours = figures['interval']
            workcenter.hours_since_maintenance = figures['hours_since']

    # -- time helpers ------------------------------------------------------
    def _get_plant_tz(self):
        return pytz.timezone(self.resource_calendar_id.tz or self.tz or 'UTC')

    def _to_utc(self, day, hour=time.min):
        """Naive UTC datetime of a local wall-clock moment of the plant."""
        local = self._get_plant_tz().localize(datetime.combine(day, hour))
        return local.astimezone(pytz.utc).replace(tzinfo=None)

    def _get_local_today(self):
        return datetime.now(self._get_plant_tz()).date()

    # -- indicators --------------------------------------------------------
    def _get_oee_totals(self, date_from=None, date_to=None):
        """Time-weighted OEE over a period (default: the rolling window)."""
        self.ensure_one()
        date_to = date_to or self._get_local_today()
        date_from = date_from or date_to - timedelta(days=self.oee_window_days - 1)
        [(loading, run, ideal, valuable, count)] = self.env['oee.record']._read_group(
            [('workcenter_id', '=', self.id), ('date', '>=', date_from), ('date', '<=', date_to)],
            [], ['loading_time:sum', 'run_time:sum', 'ideal_time:sum', 'valuable_time:sum', '__count'])
        times = {'loading': loading or 0.0, 'run': run or 0.0,
                 'ideal': ideal or 0.0, 'valuable': valuable or 0.0}
        return {**times, **oee_math.ratios(**times), 'count': count}

    def _get_oee_status(self, totals):
        self.ensure_one()
        if not totals['count']:
            return 'no_data'
        if totals['oee'] < self.oee_alert_threshold:
            return 'critical'
        return 'warning' if totals['oee'] < self.oee_target else 'good'

    def _get_failure_history(self, start, stop):
        """Chronological [(operating hours before failure, repair hours, log)].

        Operating hours come from productive logs only: a machine that is
        stopped does not age. Also returns the hours run after the last failure.
        """
        self.ensure_one()
        logs = self.env['mrp.workcenter.productivity'].search([
            ('workcenter_id', '=', self.id), ('date_end', '!=', False),
            ('date_start', '>=', start), ('date_start', '<', stop),
        ], order='date_start, id')
        history, running = [], 0.0
        for record in logs:
            if record.loss_type in ('productive', 'performance'):
                running += record.duration / 60.0
            elif record.loss_id.is_breakdown:
                history.append((running, record.duration / 60.0, record))
                running = 0.0
        return history, running

    def _get_last_service_end(self, date_to):
        """End of the day of the last request completed up to date_to, or False."""
        self.ensure_one()
        # sudo: maintenance rules hide the requests a user does not follow, which
        # would give each user a different figure.
        request = self.env['maintenance.request'].sudo().search([
            ('equipment_id', 'in', self.sudo().equipment_ids.ids), ('stage_id.done', '=', True),
            ('close_date', '!=', False), ('close_date', '<=', date_to),
        ], order='close_date desc', limit=1)
        return self._to_utc(request.close_date + timedelta(days=1)) if request else False

    def _get_reliability(self, date_to=None):
        self.ensure_one()
        date_to = date_to or self._get_local_today()
        start = self._to_utc(date_to - timedelta(days=self.reliability_window_days - 1))
        stop = self._to_utc(date_to + timedelta(days=1))
        history, hours_since = self._get_failure_history(start, stop)
        failures = len(history)
        uptime = sum(item[0] for item in history) + hours_since
        mtbf = oee_math.mean_time(uptime, failures)
        # A repair or a completed maintenance request restarts the clock.
        service_end = self._get_last_service_end(date_to)
        if service_end and service_end > start:
            after_service = self._get_failure_history(service_end, stop)[1]
            hours_since = min(hours_since, after_service)
        return {
            'failures': failures,
            'uptime': uptime,
            'mtbf': mtbf,
            'mttr': oee_math.mean_time(sum(item[1] for item in history), failures),
            'interval': oee_math.preventive_interval(mtbf, self.reliability_target) if failures >= MIN_FAILURES else 0.0,
            'hours_since': hours_since,
            'reliability_now': 100.0 * oee_math.reliability(hours_since, mtbf),
        }

    # -- actions -----------------------------------------------------------
    def action_view_oee_records(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('industrial_oee.action_oee_record')
        return {**action, 'domain': [('workcenter_id', '=', self.id)], 'context': {}}

    def action_view_oee_alerts(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('industrial_oee.action_oee_alert')
        return {**action, 'domain': [('workcenter_id', '=', self.id)], 'context': {}}
