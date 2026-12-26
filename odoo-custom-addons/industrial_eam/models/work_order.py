from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

TRANSITIONS = {
    'draft': ('planned', 'in_progress', 'cancel'),
    'planned': ('draft', 'in_progress', 'cancel'),
    'in_progress': ('on_hold', 'done'),
    'on_hold': ('in_progress', 'cancel'),
    'done': (),
    'cancel': ('draft',),
}
CLOSED = ('done', 'cancel')
# A repair is judged effective when the same failure does not return within this delay.
EFFECTIVENESS_DAYS = 30


class IndustrialWorkOrder(models.Model):
    """Execution document of maintenance.

    Each order owns one standard maintenance request, so the native calendar, the
    reliability clock of the OEE engine and the alerts stay consistent.
    """
    _name = 'industrial.work.order'
    _description = 'Maintenance Work Order'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'priority_score desc, planned_start, id desc'
    _check_company_auto = True

    name = fields.Char('Reference', default='New', readonly=True, copy=False)
    title = fields.Char(required=True, tracking=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    equipment_id = fields.Many2one('maintenance.equipment', required=True, index=True, check_company=True, tracking=True)
    workcenter_id = fields.Many2one(related='equipment_id.workcenter_id', store=True, index=True)
    line_id = fields.Many2one(related='equipment_id.line_id', store=True, index=True)
    criticality = fields.Selection(related='equipment_id.criticality', store=True)
    order_type = fields.Selection([
        ('preventive', 'Preventive'), ('corrective', 'Corrective'), ('condition', 'Condition-based'),
    ], required=True, default='corrective', tracking=True)
    state = fields.Selection([
        ('draft', 'New'), ('planned', 'Planned'), ('in_progress', 'In Progress'),
        ('on_hold', 'On Hold'), ('done', 'Done'), ('cancel', 'Cancelled'),
    ], default='draft', required=True, readonly=True, copy=False, tracking=True, index=True,
        group_expand='_group_expand_state')
    request_id = fields.Many2one('maintenance.request', 'Maintenance Request', readonly=True, copy=False, index=True)
    alert_ids = fields.One2many(related='request_id.oee_alert_ids')
    plan_id = fields.Many2one('industrial.maintenance.plan', 'Maintenance Plan', readonly=True, copy=False, index=True)

    team_id = fields.Many2one('maintenance.team', 'Team', check_company=True)
    technician_id = fields.Many2one('res.users', 'Technician', tracking=True, index=True, domain=[('share', '=', False)])
    planned_start = fields.Datetime(tracking=True, copy=False, index=True)
    planned_hours = fields.Float('Planned Duration (h)', default=1.0)
    planned_stop = fields.Datetime(compute='_compute_planned_stop', store=True)
    is_overdue = fields.Boolean(compute='_compute_is_overdue', search='_search_is_overdue')
    occurred_at = fields.Datetime('Failure / Request Date', default=fields.Datetime.now, copy=False, readonly=True)
    started_at = fields.Datetime(readonly=True, copy=False)
    finished_at = fields.Datetime(readonly=True, copy=False, index=True)
    hold_reason = fields.Char(copy=False)

    priority_score = fields.Float(
        'Priority', compute='_compute_priority', store=True, digits=(16, 0), group_operator='avg',
        help="0 to 100: 40 % machine criticality, 25 % failures of the last 30 days, 35 % operational impact.")
    priority_level = fields.Selection([('1_urgent', 'Urgent'), ('2_high', 'High'), ('3_normal', 'Normal')],
                                      compute='_compute_priority', store=True)

    description = fields.Text('Problem / Scope')
    instruction = fields.Html('Work Instructions')
    task_ids = fields.One2many('industrial.work.task', 'order_id', 'Checklist', copy=True)
    part_ids = fields.One2many('industrial.work.part', 'order_id', 'Spare Parts', copy=True)
    labor_ids = fields.One2many('industrial.work.labor', 'order_id', 'Labour')
    picking_id = fields.Many2one('stock.picking', 'Parts Transfer', readonly=True, copy=False)
    parts_state = fields.Selection([
        ('none', 'No Part'), ('missing', 'Shortage'), ('available', 'Available'),
        ('reserved', 'Reserved'), ('consumed', 'Consumed'),
    ], compute='_compute_parts_state', string='Parts')

    downtime_log_id = fields.Many2one('mrp.workcenter.productivity', 'Machine Stop', readonly=True, copy=False, ondelete='set null')
    downtime_hours = fields.Float('Downtime (h)', readonly=True, copy=False)
    failure_mode_id = fields.Many2one('industrial.failure.mode', 'Failure Mode', tracking=True)
    failure_category = fields.Selection(related='failure_mode_id.category', store=True)
    root_cause = fields.Selection([
        ('wear', 'Normal Wear'), ('lubrication', 'Lubrication'), ('misuse', 'Operating Error'),
        ('setting', 'Wrong Setting'), ('material', 'Material / Part Defect'), ('design', 'Design'),
        ('maintenance', 'Insufficient Maintenance'), ('external', 'External Cause'), ('unknown', 'Not Identified'),
    ], tracking=True)
    root_cause_note = fields.Text('Cause Analysis (5 Why)')
    corrective_action = fields.Text('Action Taken')
    effectiveness = fields.Selection([
        ('pending', 'Under Observation'), ('effective', 'Effective'), ('recurrent', 'Failure Came Back'),
    ], compute='_compute_effectiveness', help="Same failure mode on the same machine within 30 days of the repair.")

    currency_id = fields.Many2one(related='company_id.currency_id')
    labor_hours = fields.Float(compute='_compute_costs', store=True)
    labor_cost = fields.Monetary(compute='_compute_costs', store=True)
    parts_cost = fields.Monetary(compute='_compute_costs', store=True)
    external_cost = fields.Monetary('Subcontracting Cost')
    maintenance_cost = fields.Monetary(compute='_compute_costs', store=True)
    downtime_cost = fields.Monetary(readonly=True, copy=False, help="Downtime x hourly cost of the work center.")

    _sql_constraints = [
        ('planned_hours_positive', 'CHECK(planned_hours >= 0)', 'The planned duration cannot be negative.'),
        ('external_cost_positive', 'CHECK(external_cost >= 0)', 'The subcontracting cost cannot be negative.')]

    def init(self):
        self._cr.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS industrial_work_order_active_plan_uniq
                ON industrial_work_order (plan_id) WHERE plan_id IS NOT NULL AND state NOT IN ('done', 'cancel')""")

    # -- computed fields ---------------------------------------------------
    @api.model
    def _group_expand_state(self, states, domain, order):
        return ['draft', 'planned', 'in_progress', 'on_hold', 'done']

    @api.depends('planned_start', 'planned_hours')
    def _compute_planned_stop(self):
        for order in self:
            order.planned_stop = order.planned_start + timedelta(hours=order.planned_hours or 1.0) \
                if order.planned_start else False

    @api.depends('planned_stop', 'state')
    def _compute_is_overdue(self):
        now = fields.Datetime.now()
        for order in self:
            order.is_overdue = bool(order.state in ('draft', 'planned') and order.planned_stop and order.planned_stop < now)

    def _search_is_overdue(self, operator, value):
        domain = ['&', ('state', 'in', ('draft', 'planned')), ('planned_stop', '<', fields.Datetime.now())]
        return domain if (operator == '=') == bool(value) else ['!'] + domain

    @api.depends('equipment_id.criticality_score', 'order_type', 'downtime_log_id', 'request_id.oee_alert_ids.severity')
    def _compute_priority(self):
        since = fields.Datetime.now() - timedelta(days=30)
        failures = dict(self.env['mrp.workcenter.productivity'].sudo()._read_group([
            ('workcenter_id', 'in', self.equipment_id.sudo().workcenter_id.ids), ('loss_id.is_breakdown', '=', True),
            ('date_start', '>=', since)], ['workcenter_id'], ['__count']))
        for order in self:
            machine = order.equipment_id.sudo()
            critical_alert = '1_critical' in order.sudo().request_id.oee_alert_ids.mapped('severity')
            impact = 100 if order.downtime_log_id else 70 if critical_alert else 40 if order.order_type != 'preventive' else 20
            history = min(failures.get(machine.workcenter_id, 0), 5) * 20
            score = 0.40 * (machine.criticality_score - 1) * 25 + 0.25 * history + 0.35 * impact
            order.priority_score = score
            order.priority_level = '1_urgent' if score >= 65 else '2_high' if score >= 40 else '3_normal'

    @api.depends('part_ids.consumed', 'part_ids.available_qty', 'part_ids.planned_qty', 'part_ids.reserved_qty')
    def _compute_parts_state(self):
        for order in self:
            parts = order.part_ids
            if not parts:
                order.parts_state = 'none'
            elif all(parts.mapped('consumed')):
                order.parts_state = 'consumed'
            elif all(part.reserved_qty >= part.planned_qty for part in parts):
                order.parts_state = 'reserved'
            else:
                order.parts_state = 'available' if all(p.available_qty >= p.planned_qty for p in parts) else 'missing'

    @api.depends('labor_ids.cost', 'labor_ids.hours', 'part_ids.cost', 'external_cost')
    def _compute_costs(self):
        for order in self:
            order.labor_hours = sum(order.labor_ids.mapped('hours'))
            order.labor_cost = sum(order.labor_ids.mapped('cost'))
            order.parts_cost = sum(order.part_ids.mapped('cost'))
            order.maintenance_cost = order.labor_cost + order.parts_cost + order.external_cost

    @api.depends('state', 'failure_mode_id', 'finished_at')
    def _compute_effectiveness(self):
        now = fields.Datetime.now()
        for order in self:
            order.effectiveness = False
            if order.state != 'done' or order.order_type == 'preventive' or not order.failure_mode_id:
                continue
            limit = order.finished_at + timedelta(days=EFFECTIVENESS_DAYS)
            recurrence = self.sudo().search_count([
                ('equipment_id', '=', order.equipment_id.id), ('failure_mode_id', '=', order.failure_mode_id.id),
                ('id', '!=', order.id), ('order_type', '=', 'corrective'), ('state', '!=', 'cancel'),
                ('occurred_at', '>', order.finished_at), ('occurred_at', '<=', limit)])
            order.effectiveness = 'recurrent' if recurrence else 'pending' if now < limit else 'effective'

    @api.onchange('equipment_id')
    def _onchange_equipment_id(self):
        if self.equipment_id:
            self.team_id = self.equipment_id.maintenance_team_id or self.team_id
            self.technician_id = self.equipment_id.technician_user_id or self.technician_id

    # -- integrity ---------------------------------------------------------
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            vals['state'] = 'draft'
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('industrial.work.order') or 'New'
        orders = super().create(vals_list)
        for order in orders:
            machine = order.equipment_id
            if machine.lifecycle_state == 'decommissioned':
                raise ValidationError(_("%s is decommissioned: no work order can be opened.", machine.name))
            if not order.team_id:
                order.team_id = machine.maintenance_team_id
            if not order.request_id:
                order.request_id = self.env['maintenance.request'].sudo().create(order._prepare_request())
        return orders

    def _prepare_request(self):
        self.ensure_one()
        values = {
            'name': f"[{self.name}] {self.title}", 'equipment_id': self.equipment_id.id,
            'maintenance_type': 'corrective' if self.order_type == 'corrective' else 'preventive',
            'schedule_date': self.planned_start or fields.Datetime.now(), 'duration': self.planned_hours,
            'company_id': self.company_id.id, 'user_id': self.technician_id.id}
        if self.team_id:
            values['maintenance_team_id'] = self.team_id.id
        return values

    def write(self, vals):
        if 'state' in vals:
            raise UserError(_("The status changes only through the buttons of the work order."))
        technical = {'message_main_attachment_id', 'activity_ids', 'message_ids', 'message_follower_ids'}
        if set(vals) - technical and self.filtered(lambda o: o.state in CLOSED) and not self.env.su:
            raise UserError(_("A closed work order can no longer be changed."))
        res = super().write(vals)
        if {'planned_start', 'technician_id'} & set(vals):
            for order in self.filtered('request_id'):
                order.sudo().request_id.write({
                    'schedule_date': order.planned_start or order.request_id.schedule_date,
                    'user_id': order.technician_id.id})
        return res

    def unlink(self):
        if self.filtered(lambda o: o.state not in ('draft', 'cancel')):
            raise UserError(_("Only a new or cancelled work order can be deleted."))
        return super().unlink()

    def _set_state(self, state, **vals):
        """Single door of the workflow. Writing the state directly is refused."""
        for order in self:
            if state not in TRANSITIONS[order.state]:
                labels = dict(self._fields['state']._description_selection(self.env))
                raise UserError(_("%(name)s cannot go from %(old)s to %(new)s.",
                                  name=order.name, old=labels[order.state], new=labels[state]))
        return super().write({**vals, 'state': state})

    # -- workflow ----------------------------------------------------------
    def action_plan(self):
        for order in self:
            if not order.technician_id or not order.planned_start:
                raise UserError(_("Choose a technician and a planned start before planning %s.", order.name))
            order._set_state('planned')
            if order.technician_id != self.env.user:
                order.activity_schedule('mail.mail_activity_data_todo', user_id=order.technician_id.id,
                                        date_deadline=order.planned_start.date(), summary=order.title)

    def action_start(self):
        self._start()

    def _start(self, at=None):
        at = at or fields.Datetime.now()
        for order in self:
            technician = order.technician_id or self.env.user
            order._set_state('in_progress', started_at=order.started_at or at, technician_id=technician.id, hold_reason=False)
            order.env['industrial.work.labor'].create({
                'order_id': order.id, 'user_id': technician.id, 'date_start': at})
            request = order.sudo().request_id
            stage = request.env['maintenance.stage'].search([('done', '=', False)], order='sequence desc', limit=1)
            request.write({'user_id': technician.id, **({'stage_id': stage.id} if stage else {})})
            request.oee_alert_ids.filtered(lambda a: a.state == 'open').write({
                'state': 'in_progress', 'user_id': technician.id,
                'acknowledged_by_id': self.env.uid, 'acknowledged_at': at})

    def action_hold(self):
        for order in self:
            if not order.hold_reason:
                raise UserError(_("Give the reason of the interruption (field Hold Reason) first."))
            order._close_labor()
            order._set_state('on_hold')

    def _close_labor(self, at=None):
        for line in self.labor_ids.filtered(lambda l: not l.date_end):
            line.date_end = max(at or fields.Datetime.now(), line.date_start)

    def _check_completion(self):
        self.ensure_one()
        missing = self.task_ids.filtered(lambda t: t.is_mandatory and not t.is_done)
        if missing:
            raise UserError(_("Mandatory checks not done: %s", ", ".join(missing.mapped('name'))))
        if self.order_type == 'corrective' and not (self.failure_mode_id and self.root_cause and self.corrective_action):
            raise UserError(_("A corrective order needs its failure mode, root cause and action taken before closing."))

    def action_done(self):
        self._finish()
        return True

    def _finish(self, at=None):
        """Consume parts, restart the machine, close the request and refresh the OEE."""
        for order in self:
            if 'done' not in TRANSITIONS[order.state]:
                order._set_state('done')  # raises the workflow error
            order._check_completion()
            finished = at or fields.Datetime.now()
            order._close_labor(finished)
            order._consume_parts()
            downtime = order._restart_machine(finished)
            order._set_state('done', finished_at=finished, **downtime)
            order.activity_ids.action_feedback(feedback=_("Work order done."))
            order._close_request(finished)
            if order.plan_id:
                order.plan_id.sudo()._register_execution(finished)
            if not at:
                order._refresh_performance()

    def _close_request(self, finished):
        request = self.sudo().request_id
        stage = request.env['maintenance.stage'].search([('done', '=', True)], order='sequence', limit=1)
        if request and stage:
            hours = sum(self.labor_ids.mapped('hours'))
            request.write({'stage_id': stage.id, 'duration': hours})
            request.close_date = fields.Datetime.context_timestamp(self, finished).date()

    def _restart_machine(self, finished):
        """End the running stop: Odoo unblocks the work center."""
        log = self.sudo().downtime_log_id
        if not log:
            return {}
        if not log.date_end:
            log.date_end = max(finished, log.date_start)
            self._resume_production(log)
        hours = log.duration / 60.0
        return {'downtime_hours': hours, 'downtime_cost': hours * log.workcenter_id.costs_hour}

    def _resume_production(self, downtime):
        """Restart the timer of the production that this breakdown interrupted, if it is still in progress."""
        Log = downtime.env['mrp.workcenter.productivity']
        if Log.search_count([('workcenter_id', '=', downtime.workcenter_id.id), ('date_end', '=', False)]):
            return
        interrupted = Log.search([
            ('workcenter_id', '=', downtime.workcenter_id.id), ('date_end', '=', downtime.date_start),
            ('loss_type', 'in', ('productive', 'performance')), ('workorder_id.state', '=', 'progress')], order='id desc', limit=1)
        if interrupted:
            interrupted.copy({'date_start': downtime.date_end, 'date_end': False})

    def _refresh_performance(self):
        workcenter = self.sudo().workcenter_id
        if workcenter:
            engine = self.env['oee.engine'].sudo()
            today = workcenter._get_local_today()
            start = min(self.started_at.date(), today) - timedelta(days=1)
            engine._compute_records(workcenter, start, today)
            engine._evaluate(workcenter)

    def action_cancel(self):
        for order in self:
            order._close_labor()
            order._set_state('cancel')
            log = order.sudo().downtime_log_id
            if log and not log.date_end:
                raise UserError(_("The machine is still stopped by this breakdown. Finish the work order to restart it."))
            order.sudo().picking_id.filtered(lambda p: p.state != 'done').action_cancel()
            request = order.sudo().request_id
            if not request.stage_id.done:
                request.archive_equipment_request()
            order.activity_ids.unlink()

    def action_draft(self):
        self._set_state('draft')
        self.picking_id = False
        self.sudo().request_id.filtered('archive').reset_equipment_request()

    # -- spare parts -------------------------------------------------------
    def _get_warehouse(self):
        return self.env['stock.warehouse'].sudo().search([('company_id', '=', self.company_id.id)], limit=1)

    def action_load_parts(self):
        """Propose the parts listed on the machine."""
        for order in self:
            known = order.part_ids.product_id
            order.part_ids = [fields.Command.create({'product_id': line.product_id.id, 'planned_qty': line.quantity})
                              for line in order.equipment_id.part_ids if line.product_id not in known]

    def action_reserve_parts(self):
        for order in self:
            parts = order.part_ids.filtered(lambda p: not p.consumed and not p.move_id)
            if order.state in CLOSED:
                raise UserError(_("The work order is closed."))
            if not order.part_ids:
                raise UserError(_("Add the spare parts to reserve first."))
            if parts:
                order._create_moves(parts)
            order.sudo().picking_id.move_ids.filtered(lambda m: m.state not in ('done', 'cancel'))._action_assign()
            order.part_ids.invalidate_recordset(['reserved_qty', 'available_qty'])
            short = order.part_ids.filtered(lambda p: not p.consumed and p.reserved_qty < p.planned_qty)
            if short:
                order.message_post(body=_("Shortage: %s", ", ".join(
                    f"{p.product_id.display_name} ({p.reserved_qty:g}/{p.planned_qty:g})" for p in short)))

    def _create_moves(self, parts):
        self.ensure_one()
        picking_type = self._get_warehouse()._get_maintenance_picking_type()
        locations = {'location_id': picking_type.default_location_src_id.id,
                     'location_dest_id': picking_type.default_location_dest_id.id}
        if not self.picking_id or self.picking_id.sudo().state in ('done', 'cancel'):
            self.picking_id = self.env['stock.picking'].sudo().create({
                'picking_type_id': picking_type.id, 'origin': self.name, 'company_id': self.company_id.id, **locations})
        for part in parts:
            part.sudo().move_id = self.env['stock.move'].sudo().create({
                'name': self.name, 'product_id': part.product_id.id, 'product_uom_qty': part.planned_qty,
                'product_uom': part.product_id.uom_id.id, 'picking_id': self.picking_id.id,
                'company_id': self.company_id.id, **locations})
        self.picking_id.sudo().action_confirm()

    def _consume_parts(self):
        """Post the real consumption. A quantity that is not in stock is refused."""
        self.ensure_one()
        parts = self.part_ids.filtered(lambda p: not p.consumed)
        if not parts:
            return
        used = parts.filtered(lambda p: p.consumed_qty > 0)
        for part in used:
            if part.consumed_qty > part.available_qty:
                raise UserError(_(
                    "%(part)s: %(need)g needed but only %(have)g available. Correct the quantity or receive the part.",
                    part=part.product_id.display_name, need=part.consumed_qty, have=part.available_qty))
        if used:
            self._create_moves(used.filtered(lambda p: not p.move_id or p.sudo().move_id.state == 'cancel'))
            for part in used:
                move = part.sudo().move_id
                move.write({'quantity': part.consumed_qty, 'picked': True})
        moves = parts.sudo().move_id
        (moves - used.sudo().move_id)._action_cancel()
        used.sudo().move_id.with_context(cancel_backorder=True)._action_done(cancel_backorder=True)
        for part in parts:
            part.sudo().write({'consumed': True, 'unit_cost': part.product_id.sudo().standard_price})

    def action_view_picking(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'name': _("Parts Transfer"), 'res_model': 'stock.picking', 'view_mode': 'form', 'res_id': self.picking_id.id}
