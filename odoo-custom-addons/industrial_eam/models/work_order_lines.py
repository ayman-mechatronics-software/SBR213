from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


class IndustrialWorkLine(models.AbstractModel):
    """Lines follow their order: nothing changes once it is closed."""
    _name = 'industrial.work.line'
    _description = 'Work Order Line'

    order_id = fields.Many2one('industrial.work.order', required=True, ondelete='cascade', index=True)
    state = fields.Selection(related='order_id.state', store=True, string='Order Status')
    company_id = fields.Many2one(related='order_id.company_id', store=True)

    def _check_open(self):
        if not self.env.su and self.order_id.filtered(lambda o: o.state in ('done', 'cancel')):
            raise UserError(_("A closed work order can no longer be changed."))

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        lines._check_open()
        return lines

    def write(self, vals):
        self._check_open()
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_if_open(self):
        self._check_open()


class IndustrialWorkTask(models.Model):
    _name = 'industrial.work.task'
    _description = 'Work Order Check'
    _inherit = 'industrial.work.line'
    _order = 'sequence, id'

    sequence = fields.Integer(default=10)
    name = fields.Char('Operation', required=True)
    is_mandatory = fields.Boolean('Mandatory', default=True)
    is_done = fields.Boolean('Done', copy=False)
    note = fields.Char('Observation', copy=False)


class IndustrialWorkPart(models.Model):
    _name = 'industrial.work.part'
    _description = 'Work Order Spare Part'
    _inherit = 'industrial.work.line'

    product_id = fields.Many2one('product.product', 'Spare Part', required=True, index=True,
                                 domain=[('is_spare_part', '=', True)])
    planned_qty = fields.Float('Planned', default=1.0, digits='Product Unit of Measure')
    consumed_qty = fields.Float('Used', compute='_compute_consumed_qty', store=True, readonly=False, precompute=True,
                                digits='Product Unit of Measure')
    consumed = fields.Boolean('Posted', readonly=True, copy=False)
    move_id = fields.Many2one('stock.move', readonly=True, copy=False)
    reserved_qty = fields.Float('Reserved', compute='_compute_availability')
    available_qty = fields.Float('Available', compute='_compute_availability',
                                 help="Free stock plus what is reserved for this order.")
    unit_cost = fields.Float(readonly=True, copy=False)
    cost = fields.Float(compute='_compute_cost', store=True)

    _sql_constraints = [
        ('planned_positive', 'CHECK(planned_qty > 0)', 'The planned quantity must be positive.'),
        ('consumed_positive', 'CHECK(consumed_qty >= 0)', 'The used quantity cannot be negative.'),
        ('product_unique', 'UNIQUE(order_id, product_id)', 'This part is already on the work order.')]

    @api.depends('planned_qty')
    def _compute_consumed_qty(self):
        for part in self:
            part.consumed_qty = part.planned_qty

    @api.depends('product_id', 'move_id.quantity', 'move_id.state', 'consumed')
    def _compute_availability(self):
        for part in self:
            move = part.sudo().move_id
            part.reserved_qty = move.quantity if move and move.state not in ('done', 'cancel') else 0.0
            warehouse = (part.order_id.company_id and part.order_id._get_warehouse()) or self.env['stock.warehouse']
            free = part.product_id.sudo().with_context(warehouse=warehouse.id).free_qty if part.product_id else 0.0
            part.available_qty = free + part.reserved_qty

    @api.depends('unit_cost', 'consumed', 'consumed_qty')
    def _compute_cost(self):
        for part in self:
            part.cost = part.consumed_qty * part.unit_cost if part.consumed else 0.0

    def write(self, vals):
        if not self.env.su and {'consumed', 'unit_cost', 'move_id'} & set(vals):
            raise UserError(_("Stock figures are written by the system only."))
        if {'product_id', 'planned_qty'} & set(vals) and self.sudo().move_id.filtered(lambda m: m.state not in ('cancel',)):
            raise UserError(_("This part is already reserved. Change the used quantity instead."))
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_reservation(self):
        self.sudo().move_id.filtered(lambda m: m.state not in ('done', 'cancel'))._action_cancel()


class IndustrialWorkLabor(models.Model):
    _name = 'industrial.work.labor'
    _description = 'Work Order Labour'
    _inherit = 'industrial.work.line'
    _order = 'date_start'

    user_id = fields.Many2one('res.users', 'Technician', required=True, default=lambda self: self.env.user)
    date_start = fields.Datetime('Start', required=True, default=fields.Datetime.now)
    date_end = fields.Datetime('End')
    hours = fields.Float(compute='_compute_hours', store=True)
    hourly_cost = fields.Float(compute='_compute_hourly_cost', store=True, precompute=True)
    cost = fields.Float(compute='_compute_hours', store=True)

    @api.constrains('date_start', 'date_end')
    def _check_dates(self):
        if self.filtered(lambda l: l.date_end and l.date_end < l.date_start):
            raise ValidationError(_("Labour cannot end before it starts."))

    @api.depends('order_id')
    def _compute_hourly_cost(self):
        for line in self:
            line.hourly_cost = line.order_id.sudo().team_id.hourly_cost

    @api.depends('date_start', 'date_end', 'hourly_cost')
    def _compute_hours(self):
        for line in self:
            line.hours = (line.date_end - line.date_start).total_seconds() / 3600.0 if line.date_end else 0.0
            line.cost = line.hours * line.hourly_cost
