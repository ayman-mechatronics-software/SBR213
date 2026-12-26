import logging
from datetime import timedelta

from psycopg2 import errors

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)


class IndustrialMaintenancePlan(models.Model):
    _name = 'industrial.maintenance.plan'
    _description = 'Maintenance Plan'
    _inherit = ['mail.thread']
    _order = 'equipment_id, name'
    _check_company_auto = True

    name = fields.Char(required=True)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    equipment_id = fields.Many2one('maintenance.equipment', required=True, index=True, ondelete='cascade', check_company=True)
    trigger = fields.Selection([
        ('calendar', 'Calendar'), ('run_hours', 'Running Hours'), ('condition', 'Measured Condition'),
    ], required=True, default='calendar', tracking=True)
    interval_days = fields.Integer('Every (days)', default=30, tracking=True)
    interval_hours = fields.Float('Every (run hours)', default=200.0, tracking=True)
    point_id = fields.Many2one('industrial.measurement.point', 'Measurement Point',
                               domain="[('equipment_id', '=', equipment_id)]")
    lead_days = fields.Integer('Open the Order Before (days)', default=3)
    planned_hours = fields.Float('Duration (h)', default=1.0)
    team_id = fields.Many2one('maintenance.team', 'Team', check_company=True)
    technician_id = fields.Many2one('res.users', 'Technician', domain=[('share', '=', False)])
    instruction = fields.Html('Work Instructions')
    task_ids = fields.One2many('industrial.plan.task', 'plan_id', 'Checklist', copy=True)
    part_ids = fields.One2many('industrial.plan.part', 'plan_id', 'Spare Parts', copy=True)
    order_ids = fields.One2many('industrial.work.order', 'plan_id', 'Work Orders')
    start_date = fields.Date('In Force Since', required=True, default=fields.Date.context_today)
    last_done = fields.Datetime('Last Execution', readonly=True, copy=False)
    next_date = fields.Date('Next Date', compute='_compute_next_date', store=True)
    run_hours = fields.Float('Run Hours Since Last', compute='_compute_run_hours', digits=(16, 1))

    @api.constrains('trigger', 'interval_days', 'interval_hours', 'point_id', 'lead_days')
    def _check_trigger(self):
        for plan in self:
            if plan.trigger == 'calendar' and (plan.interval_days < 1 or not 0 <= plan.lead_days < plan.interval_days):
                raise ValidationError(_("The interval must be at least one day and longer than the lead time."))
            if plan.trigger == 'run_hours' and plan.interval_hours <= 0:
                raise ValidationError(_("The interval in running hours must be positive."))
            if plan.trigger == 'condition' and plan.point_id.equipment_id != plan.equipment_id:
                raise ValidationError(_("Choose a measurement point of the same equipment."))

    @api.depends('trigger', 'interval_days', 'last_done', 'start_date')
    def _compute_next_date(self):
        for plan in self:
            base = plan.last_done.date() if plan.last_done else plan.start_date
            plan.next_date = base + timedelta(days=plan.interval_days) if plan.trigger == 'calendar' and base else False

    def _compute_run_hours(self):
        for plan in self:
            since = plan.last_done or fields.Datetime.to_datetime(plan.start_date)
            [(minutes,)] = self.env['mrp.workcenter.productivity'].sudo()._read_group([
                ('workcenter_id', '=', plan.equipment_id.sudo().workcenter_id.id), ('date_end', '!=', False),
                ('loss_type', 'in', ('productive', 'performance')), ('date_start', '>=', since),
            ], [], ['duration:sum']) if since else [(0.0,)]
            plan.run_hours = (minutes or 0.0) / 60.0

    def _is_due(self):
        self.ensure_one()
        if self.trigger == 'calendar':
            return self.next_date - timedelta(days=self.lead_days) <= fields.Date.context_today(self)
        if self.trigger == 'run_hours':
            return self.run_hours >= self.interval_hours
        # A reading older than the last execution does not prove a new degradation.
        point = self.point_id
        return point.state in ('warning', 'critical') and (not self.last_done or point.last_date > self.last_done)

    def _generate_orders(self):
        """One open order per plan at most, guaranteed by a unique index."""
        orders = self.env['industrial.work.order']
        for plan in self:
            if plan.equipment_id.lifecycle_state == 'decommissioned' or not plan._is_due() \
                    or plan.order_ids.filtered(lambda o: o.state not in ('done', 'cancel')):
                continue
            try:
                with self.env.cr.savepoint():
                    orders |= orders.create(plan._prepare_order())
            except errors.UniqueViolation:
                continue
        return orders

    def _prepare_order(self):
        self.ensure_one()
        now = fields.Datetime.now()
        start = max(fields.Datetime.to_datetime(self.next_date) + timedelta(hours=8), now) if self.next_date else now
        return {
            'title': self.name, 'equipment_id': self.equipment_id.id, 'plan_id': self.id, 'company_id': self.company_id.id,
            'order_type': 'condition' if self.trigger == 'condition' else 'preventive',
            'team_id': (self.team_id or self.equipment_id.maintenance_team_id).id,
            'technician_id': (self.technician_id or self.equipment_id.technician_user_id).id,
            'planned_start': start, 'planned_hours': self.planned_hours, 'instruction': self.instruction,
            'task_ids': [fields.Command.create({'name': t.name, 'sequence': t.sequence, 'is_mandatory': t.is_mandatory})
                         for t in self.task_ids],
            'part_ids': [fields.Command.create({'product_id': p.product_id.id, 'planned_qty': p.quantity})
                         for p in self.part_ids]}

    def _register_execution(self, finished):
        self.last_done = max(finished, self.last_done or finished)

    def action_generate(self):
        orders = self._generate_orders()
        return {'type': 'ir.actions.client', 'tag': 'display_notification', 'params': {
            'type': 'success' if orders else 'info',
            'message': _("%d work order(s) created.", len(orders)) if orders
            else _("Nothing is due, or an order is already open."),
            'next': {'type': 'ir.actions.act_window_close'}}}

    @api.model
    def _cron_generate(self):
        for plan in self.search([]):
            try:
                with self.env.cr.savepoint():
                    plan.with_company(plan.company_id)._generate_orders()
            except Exception:
                _logger.exception("Maintenance plan %s could not be processed", plan.id)


class IndustrialPlanTask(models.Model):
    _name = 'industrial.plan.task'
    _description = 'Maintenance Plan Check'
    _order = 'sequence, id'

    plan_id = fields.Many2one('industrial.maintenance.plan', required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(default=10)
    name = fields.Char('Operation', required=True)
    is_mandatory = fields.Boolean('Mandatory', default=True)


class IndustrialPlanPart(models.Model):
    _name = 'industrial.plan.part'
    _description = 'Maintenance Plan Part'

    plan_id = fields.Many2one('industrial.maintenance.plan', required=True, ondelete='cascade', index=True)
    product_id = fields.Many2one('product.product', 'Spare Part', required=True, domain=[('is_spare_part', '=', True)])
    quantity = fields.Float(default=1.0)

    _sql_constraints = [('quantity_positive', 'CHECK(quantity > 0)', 'The quantity must be positive.')]
