from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import SQL

from ..tools import oee_math

# A ratio must never be averaged: it is rebuilt from the sums of its two durations.
WEIGHTED_RATIOS = {
    'availability:avg': ('run_time', 'loading_time'),
    'performance:avg': ('ideal_time', 'run_time'),
    'quality:avg': ('valuable_time', 'ideal_time'),
    'oee:avg': ('valuable_time', 'loading_time'),
    'utilization:avg': ('logged_run_time', 'opening_time'),
}


class OeeRecord(models.Model):
    _name = 'oee.record'
    _description = 'Daily OEE Record'
    _order = 'date desc, workcenter_id, shift_id'
    _check_company_auto = True

    workcenter_id = fields.Many2one('mrp.workcenter', 'Work Center', required=True, index=True,
                                    ondelete='cascade', check_company=True)
    company_id = fields.Many2one(related='workcenter_id.company_id', store=True)
    line_id = fields.Many2one(related='workcenter_id.line_id', store=True, index=True)
    date = fields.Date(required=True, index=True)
    shift_id = fields.Many2one('industrial.shift', 'Shift', readonly=True, ondelete='restrict')
    workorder_ids = fields.Many2many('mrp.workorder', string='Work Orders', readonly=True)

    # Time cascade, in minutes
    opening_time = fields.Float('Opening Time', readonly=True, help="Calendar hours of the day plus overtime.")
    planned_stop_time = fields.Float('Planned Stops', readonly=True)
    loading_time = fields.Float('Loading Time', compute='_compute_oee', store=True)
    breakdown_time = fields.Float('Breakdowns', readonly=True)
    other_stop_time = fields.Float('Other Stops', readonly=True)
    run_time = fields.Float('Run Time', compute='_compute_oee', store=True)
    logged_run_time = fields.Float('Logged Run Time', readonly=True)
    unlogged_time = fields.Float('Unlogged Time', compute='_compute_oee', store=True,
                                 help="Run time without any production or stop log: undeclared micro-stops or idling.")
    ideal_time = fields.Float('Net Time', readonly=True, help="Rated cycle time x total quantity.")
    valuable_time = fields.Float('Valuable Time', readonly=True, help="Rated cycle time x good quantity.")

    produced_qty = fields.Float('Total Quantity', readonly=True, digits='Product Unit of Measure')
    scrap_qty = fields.Float('Rejected Quantity', readonly=True, digits='Product Unit of Measure')
    good_qty = fields.Float('Good Quantity', readonly=True, digits='Product Unit of Measure')

    availability = fields.Float(compute='_compute_oee', store=True, group_operator='avg', digits=(16, 2))
    performance = fields.Float(compute='_compute_oee', store=True, group_operator='avg', digits=(16, 2))
    quality = fields.Float(compute='_compute_oee', store=True, group_operator='avg', digits=(16, 2))
    oee = fields.Float('OEE', compute='_compute_oee', store=True, group_operator='avg', digits=(16, 2))
    utilization = fields.Float(
        compute='_compute_oee', store=True, group_operator='avg', digits=(16, 2),
        help="Logged run time / opening time. Unlike availability, planned stops and idle time lower it.")
    target_qty = fields.Float(
        'Target Quantity', compute='_compute_target_qty', store=True, digits='Product Unit of Measure',
        help="Quantity at rated speed over the loading time, multiplied by the OEE target.")
    data_issue = fields.Boolean(
        'Data to Check', compute='_compute_oee', store=True,
        help="A factor exceeds 100 %: the rated cycle time or the time logs are wrong.")
    status = fields.Selection([
        ('good', 'On target'), ('warning', 'Below target'), ('critical', 'Critical'),
    ], compute='_compute_status')

    def init(self):
        self._cr.execute("""
            ALTER TABLE oee_record DROP CONSTRAINT IF EXISTS oee_record_workcenter_date_unique;
            CREATE UNIQUE INDEX IF NOT EXISTS oee_record_workcenter_date_shift_uniq
                ON oee_record (workcenter_id, date, COALESCE(shift_id, 0))""")

    @api.depends('opening_time', 'planned_stop_time', 'breakdown_time', 'other_stop_time',
                 'logged_run_time', 'ideal_time', 'valuable_time')
    def _compute_oee(self):
        for record in self:
            loading = max(record.opening_time - record.planned_stop_time, 0.0)
            run = max(loading - record.breakdown_time - record.other_stop_time, 0.0)
            values = oee_math.ratios(loading, run, record.ideal_time, record.valuable_time)
            record.loading_time = loading
            record.run_time = run
            record.unlogged_time = max(run - record.logged_run_time, 0.0)
            record.availability = values['availability']
            record.performance = values['performance']
            record.quality = values['quality']
            record.oee = values['oee']
            record.utilization = 100.0 * record.logged_run_time / record.opening_time if record.opening_time else 0.0
            record.data_issue = any(value > 100.5 for value in values.values()) or (
                run <= 0 and record.ideal_time > 0)

    @api.depends('loading_time', 'ideal_time', 'produced_qty', 'workcenter_id.oee_target')
    def _compute_target_qty(self):
        for record in self:
            cycle = record.ideal_time / record.produced_qty if record.produced_qty else 0.0
            record.target_qty = record.loading_time / cycle * record.workcenter_id.oee_target / 100.0 if cycle else 0.0

    @api.depends('oee', 'workcenter_id.oee_target', 'workcenter_id.oee_alert_threshold')
    def _compute_status(self):
        for record in self:
            record.status = record.workcenter_id._get_oee_status({'count': 1, 'oee': record.oee}) \
                if record.workcenter_id else False

    @api.depends('workcenter_id', 'date')
    def _compute_display_name(self):
        for record in self:
            shift = f" - {record.shift_id.name}" if record.shift_id else ''
            record.display_name = f"{record.workcenter_id.name} - {record.date}{shift}"

    def _read_group_select(self, aggregate_spec, query):
        if aggregate_spec in WEIGHTED_RATIOS:
            part, whole = WEIGHTED_RATIOS[aggregate_spec]
            return SQL(
                "COALESCE(100.0 * SUM(%s) / NULLIF(SUM(%s), 0), 0)",
                self._field_to_sql(self._table, part, query),
                self._field_to_sql(self._table, whole, query),
            ), [aggregate_spec.split(':')[0], part, whole]
        return super()._read_group_select(aggregate_spec, query)

    def action_view_logs(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('mrp.mrp_workcenter_productivity_report')
        start = self.workcenter_id._to_utc(self.date)
        stop = self.workcenter_id._to_utc(self.date + timedelta(days=1))
        return {**action, 'context': {}, 'views': [(False, 'tree'), (False, 'form')], 'domain': [
            ('workcenter_id', '=', self.workcenter_id.id),
            ('date_start', '<', stop), '|', ('date_end', '=', False), ('date_end', '>', start)]}

    # -- dashboard ---------------------------------------------------------
    @api.model
    def get_dashboard_data(self, days=30, workcenter_id=False, line_id=False, shift_id=False,
                           date_from=False, date_to=False):
        """Everything the performance dashboard shows, computed from stored records."""
        self.check_access_rights('read')
        date_to = fields.Date.to_date(date_to) or fields.Date.context_today(self)
        days = min(max(int(days), 1), 730)
        date_from = fields.Date.to_date(date_from) or date_to - timedelta(days=days - 1)
        if date_from > date_to:
            raise UserError(_("The start date must be before the end date."))
        days = (date_to - date_from).days + 1
        # sudo: a management viewer has no right on manufacturing. The company filter is explicit.
        Workcenter = self.env['mrp.workcenter'].sudo()
        all_workcenters = Workcenter.search([('company_id', 'in', [False] + self.env.companies.ids)])
        workcenters = all_workcenters.filtered(
            lambda w: (not workcenter_id or w.id == workcenter_id) and (not line_id or w.line_id.id == line_id))
        scope = [('workcenter_id', 'in', workcenters.ids)] + ([('shift_id', '=', shift_id)] if shift_id else [])
        domain = scope + [('date', '>=', date_from), ('date', '<=', date_to)]
        sums = ['loading_time:sum', 'run_time:sum', 'ideal_time:sum', 'valuable_time:sum']

        [row] = self._read_group(domain, [], [
            'opening_time:sum', 'planned_stop_time:sum', *sums, 'unlogged_time:sum', 'produced_qty:sum',
            'good_qty:sum', 'scrap_qty:sum', 'breakdown_time:sum', 'other_stop_time:sum',
            'logged_run_time:sum', 'target_qty:sum', '__count'])
        (opening, planned, loading, run, ideal, valuable, unlogged, produced, good, scrap,
         breakdown, other_stops, logged, target_qty, count) = [value or 0.0 for value in row]
        [before] = self._read_group(scope + [
            ('date', '>=', date_from - timedelta(days=days)), ('date', '<', date_from)], [], sums)
        before = [value or 0.0 for value in before]
        step = 'date:day' if days <= 62 else 'date:week' if days <= 370 else 'date:month'
        trend = [
            {'date': fields.Date.to_string(day), 'produced': made or 0.0, 'target': goal or 0.0, 'scrap': bad or 0.0,
             **oee_math.ratios(*[value or 0.0 for value in values])}
            for day, *values, made, goal, bad in self._read_group(
                domain, [step], sums + ['good_qty:sum', 'target_qty:sum', 'scrap_qty:sum'], order=step)]
        table, cost, target_weighted = [], 0.0, 0.0
        for workcenter, *values, machine_logged, machine_opening in self._read_group(
                domain, ['workcenter_id'], sums + ['logged_run_time:sum', 'opening_time:sum']):
            values = [value or 0.0 for value in values]
            workcenter = workcenter.sudo()
            totals = {**oee_math.ratios(*values), 'count': 1}
            lost_cost = (values[0] - values[3]) / 60.0 * workcenter.costs_hour
            cost += lost_cost
            target_weighted += workcenter.oee_target * values[0]
            table.append({
                'id': workcenter.id, 'name': workcenter.name, 'target': workcenter.oee_target,
                'line': workcenter.line_id.name or '', 'status': workcenter._get_oee_status(totals),
                'lost_cost': lost_cost,
                'utilization': 100.0 * (machine_logged or 0.0) / machine_opening if machine_opening else 0.0,
                **{key: totals[key] for key in ('availability', 'performance', 'quality', 'oee')},
                'mtbf': workcenter.mtbf_hours, 'mttr': workcenter.mttr_hours,
                'failures': workcenter.failure_count, 'interval': workcenter.pm_interval_hours,
                'since': workcenter.hours_since_maintenance,
            })
        table.sort(key=lambda line: (line['line'], line['name']))
        alert_domain = [('workcenter_id', 'in', workcenters.ids), ('state', '!=', 'done')]
        alerts = self.env['oee.alert'].search(alert_domain, limit=8)
        ratios = oee_math.ratios(loading, run, ideal, valuable)
        return {
            'date_from': fields.Date.to_string(date_from),
            'date_to': fields.Date.to_string(date_to),
            'currency': self.env.company.currency_id.symbol,
            'demo': bool(self.env['ir.config_parameter'].sudo().get_param('industrial.demonstration_data')),
            'has_data': bool(count),
            'kpis': {**ratios, 'target': target_weighted / loading if loading else 0.0,
                     'previous': oee_math.ratios(*before)['oee'] if before[0] else False,
                     'utilization': 100.0 * logged / opening if opening else 0.0,
                     'lost_cost': cost, 'produced': produced, 'good': good, 'scrap': scrap, 'target_qty': target_qty,
                     'planned_downtime': planned, 'unplanned_downtime': breakdown + other_stops},
            'cascade': {'opening': opening, 'loading': loading, 'run': run, 'ideal': ideal, 'valuable': valuable},
            'trend': trend,
            'losses': self._get_loss_pareto(workcenters, date_from, date_to, {
                _('Reduced speed'): run - unlogged - ideal,
                _('Unlogged idle time'): unlogged,
                _('Rejected parts'): ideal - valuable,
            }, {_('Breakdowns'): breakdown, _('Other stops'): other_stops} if shift_id else None),
            'workcenters': table,
            'workcenter_options': [{'id': w.id, 'name': w.name} for w in all_workcenters],
            'line_options': [{'id': line.id, 'name': line.name} for line in all_workcenters.line_id],
            'shift_options': [{'id': shift.id, 'name': shift.name} for shift in self.env['industrial.shift'].sudo().search(
                [('calendar_id', 'in', all_workcenters.resource_calendar_id.ids)])],
            'alerts': [{
                'id': alert.id, 'name': alert.name, 'title': alert.title, 'severity': alert.severity,
                'workcenter': alert.sudo().workcenter_id.name, 'request': bool(alert.sudo().maintenance_request_id),
            } for alert in alerts],
            'open_alerts': self.env['oee.alert'].search_count(alert_domain),
        }

    @api.model
    def _get_loss_pareto(self, workcenters, date_from, date_to, computed_losses, stop_totals=None):
        """Losses in descending order with their share and cumulated share.

        Stops are detailed by reason from the logs. With a shift filter only the
        totals of the records are available (stop_totals).
        """
        minutes = {name: value for name, value in {**computed_losses, **(stop_totals or {})}.items() if value > 0.5}
        zones = {}
        for workcenter in workcenters if stop_totals is None else []:
            zones.setdefault(workcenter._get_plant_tz().zone, self.env['mrp.workcenter'].sudo())
            zones[workcenter._get_plant_tz().zone] |= workcenter
        for group in zones.values():
            stops = self.env['mrp.workcenter.productivity'].sudo()._read_group([
                ('workcenter_id', 'in', group.ids), ('date_end', '!=', False),
                ('loss_type', 'not in', ('productive', 'performance')), ('loss_id.is_planned_stop', '=', False),
                ('date_start', '>=', group[0]._to_utc(date_from)),
                ('date_start', '<', group[0]._to_utc(date_to + timedelta(days=1))),
            ], ['loss_id'], ['duration:sum'])
            for loss, duration in stops:
                minutes[loss.name] = minutes.get(loss.name, 0.0) + duration
        return oee_math.pareto(minutes)
