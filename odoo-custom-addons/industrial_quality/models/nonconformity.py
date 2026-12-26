from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import float_compare


class IndustrialNonconformity(models.Model):
    """Open -> decision on the parts -> corrective actions -> closed."""
    _name = 'industrial.nonconformity'
    _description = 'Non-conformity'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'
    _check_company_auto = True

    name = fields.Char(default='New', readonly=True, copy=False)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    date = fields.Date(required=True, default=fields.Date.context_today, index=True)
    product_id = fields.Many2one('product.product', required=True, check_company=True)
    production_id = fields.Many2one('mrp.production', 'Manufacturing Order', check_company=True, index=True,
                                    domain="[('product_id', '=', product_id)]")
    workorder_id = fields.Many2one('mrp.workorder', domain="[('production_id', '=', production_id)]")
    workcenter_id = fields.Many2one('mrp.workcenter', 'Work Center', index=True)
    defect_type_id = fields.Many2one('industrial.defect.type', 'Defect', required=True, index=True)
    severity = fields.Selection(related='defect_type_id.severity', store=True)
    quantity = fields.Float(required=True, default=1.0, digits='Product Unit of Measure')
    description = fields.Text()
    user_id = fields.Many2one('res.users', 'Responsible', tracking=True, default=lambda self: self.env.user)
    disposition = fields.Selection([
        ('scrap', 'Scrap'), ('rework', 'Rework'), ('accept', 'Accept as Is')], tracking=True, copy=False)
    disposition_done = fields.Boolean(readonly=True, copy=False)
    scrap_id = fields.Many2one('stock.scrap', readonly=True, copy=False)
    root_cause = fields.Text()
    action_ids = fields.One2many('industrial.corrective.action', 'nonconformity_id', 'Corrective Actions')
    currency_id = fields.Many2one(related='company_id.currency_id')
    cost = fields.Monetary('Cost of Scrap', readonly=True, copy=False)
    state = fields.Selection([('open', 'Open'), ('action', 'Corrective Action'), ('done', 'Closed')],
                             default='open', required=True, readonly=True, copy=False, tracking=True)

    _sql_constraints = [('quantity_positive', 'CHECK(quantity > 0)', 'The quantity must be positive.')]

    @api.model
    def _get_defects(self, since, workcenters=None):
        """{(work center, defect): {'count', 'quantity', 'cost'}} of every rejected part since a date.

        Non-conformities, except the parts accepted as is, plus the production scrap
        recorded without one. A scrap made by a non-conformity is counted once.
        """
        records = self.sudo().search([('company_id', '=', self.env.company.id), ('date', '>=', since),
                                      '|', ('disposition', '=', False), ('disposition', '!=', 'accept')])
        handled = self.sudo().search([('scrap_id', '!=', False), ('company_id', '=', self.env.company.id)]).scrap_id
        scraps = self.env['stock.scrap'].sudo().search([
            ('company_id', '=', self.env.company.id), ('state', '=', 'done'), ('production_id', '!=', False),
            ('product_id', '!=', False), ('id', 'not in', handled.ids), ('date_done', '>=', fields.Datetime.to_datetime(since))])
        rows = [(r.workcenter_id, r.defect_type_id, r.quantity, r.cost) for r in records]
        # Scrapped components are a material loss, not a defect of the product.
        rows += [(s.workorder_id.workcenter_id, s.defect_type_id, s.product_uom_id._compute_quantity(s.scrap_qty, s.product_id.uom_id),
                  s.scrap_qty * s.product_id.standard_price) for s in scraps if s.product_id == s.production_id.product_id]
        result = {}
        for workcenter, defect, quantity, cost in rows:
            if workcenters is not None and workcenter not in workcenters:
                continue
            item = result.setdefault((workcenter, defect), {'count': 0, 'quantity': 0.0, 'cost': 0.0})
            item['count'] += 1
            item['quantity'] += quantity
            item['cost'] += cost
        return result

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            vals.update(state='open', disposition_done=False)
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('industrial.nonconformity') or 'New'
        return super().create(vals_list)

    def write(self, vals):
        if 'state' in vals or {'disposition_done', 'scrap_id', 'cost'} & set(vals) and not self.env.su:
            raise UserError(_("The progress of a non-conformity is recorded with its buttons."))
        if {'quantity', 'disposition', 'product_id', 'production_id', 'workorder_id'} & set(vals) and self.filtered('disposition_done'):
            raise UserError(_("The decision on the parts is already applied."))
        if {'root_cause', 'defect_type_id'} & set(vals) and self.filtered(lambda n: n.state == 'done'):
            raise UserError(_("A closed non-conformity can no longer be changed."))
        return super().write(vals)

    def unlink(self):
        if self.filtered(lambda n: n.disposition_done or n.state != 'open'):
            raise UserError(_("A processed non-conformity cannot be deleted."))
        return super().unlink()

    def _set_state(self, state):
        return super().write({'state': state})

    def action_apply_disposition(self):
        """Scrap moves the stock; rework lowers the first-pass quality of the machine."""
        self.check_access_rights('write')
        self.check_access_rule('write')
        for record in self:
            if record.disposition_done or not record.disposition:
                raise UserError(_("Choose a decision that has not been applied yet."))
            values = {'disposition_done': True}
            if record.disposition == 'scrap':
                scrap = record._scrap()
                values.update(scrap_id=scrap.id, cost=record.quantity * record.sudo().product_id.standard_price)
            elif record.disposition == 'rework' and record.workorder_id:
                workorder = record.sudo().workorder_id
                workorder.oee_defect_qty += record.quantity
            record.sudo().write(values)
            record._set_state('action')
            record._refresh_performance()

    def _scrap(self):
        self.ensure_one()
        production = self.sudo().production_id
        if production and production.state != 'done':
            raise UserError(_("Finish manufacturing order %s first: the parts are not in stock yet.", production.name))
        location = production.location_dest_id or self.env['stock.warehouse'].sudo().search(
            [('company_id', '=', self.company_id.id)], limit=1).lot_stock_id
        product = self.sudo().product_id
        available = product.with_context(location=location.id).qty_available
        if float_compare(available, self.quantity, precision_rounding=product.uom_id.rounding) < 0:
            raise UserError(_("Only %(qty)g %(product)s in stock: %(need)g cannot be scrapped.",
                              qty=available, product=product.display_name, need=self.quantity))
        scrap = self.env['stock.scrap'].sudo().create({
            'product_id': product.id, 'scrap_qty': self.quantity, 'product_uom_id': product.uom_id.id,
            'production_id': production.id, 'workorder_id': self.workorder_id.id, 'location_id': location.id,
            'origin': self.name, 'defect_type_id': self.defect_type_id.id, 'company_id': self.company_id.id})
        scrap.do_scrap()
        return scrap

    def _refresh_performance(self):
        """The quality factor of the day of production changes."""
        logs = self.sudo().workorder_id.time_ids
        if logs and not self.env.context.get('skip_performance'):
            workcenter = self.sudo().workorder_id.workcenter_id
            days = [day.date() for day in logs.mapped('date_start') + logs.filtered('date_end').mapped('date_end')]
            self.env['oee.engine'].sudo()._compute_records(
                workcenter, fields.Date.subtract(min(days), days=1), fields.Date.add(max(days), days=1))

    def action_close(self):
        for record in self:
            if record.state != 'action':
                raise UserError(_("Apply the decision on the parts first."))
            if record.severity != 'minor' and not (record.root_cause and record.action_ids):
                raise UserError(_("A %s defect needs its root cause and at least one corrective action.", record.severity))
            if record.action_ids.filtered(lambda a: a.state != 'done'):
                raise UserError(_("Complete the corrective actions first."))
            record._set_state('done')


class IndustrialCorrectiveAction(models.Model):
    _name = 'industrial.corrective.action'
    _description = 'Corrective Action'
    _order = 'date_deadline, id'

    nonconformity_id = fields.Many2one('industrial.nonconformity', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='nonconformity_id.company_id', store=True)
    name = fields.Char('Action', required=True)
    user_id = fields.Many2one('res.users', 'Responsible', required=True, default=lambda self: self.env.user)
    date_deadline = fields.Date('Due Date', required=True)
    date_done = fields.Date('Completed On', readonly=True)
    state = fields.Selection([('todo', 'To Do'), ('done', 'Done')], default='todo', readonly=True, required=True)

    def action_complete(self):
        if self.nonconformity_id.filtered(lambda n: n.state == 'done'):
            raise UserError(_("The non-conformity is closed."))
        self.write({'state': 'done', 'date_done': fields.Date.context_today(self)})


class StockScrap(models.Model):
    _inherit = 'stock.scrap'

    defect_type_id = fields.Many2one('industrial.defect.type', 'Defect', index=True)
