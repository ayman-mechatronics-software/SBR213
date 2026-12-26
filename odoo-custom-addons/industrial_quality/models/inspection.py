from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


class IndustrialQualityInspection(models.Model):
    _name = 'industrial.quality.inspection'
    _description = 'Quality Inspection'
    _inherit = ['mail.thread']
    _order = 'date desc, id desc'
    _check_company_auto = True

    name = fields.Char(default='New', readonly=True, copy=False)
    point_id = fields.Many2one('industrial.quality.point', 'Control Point', required=True, index=True, check_company=True)
    company_id = fields.Many2one(related='point_id.company_id', store=True)
    product_id = fields.Many2one(related='point_id.product_id', store=True, index=True)
    check_type = fields.Selection(related='point_id.check_type')
    unit = fields.Char(related='point_id.unit')
    tolerance_min = fields.Float(related='point_id.tolerance_min')
    tolerance_max = fields.Float(related='point_id.tolerance_max')
    instruction = fields.Text(related='point_id.instruction')
    production_id = fields.Many2one('mrp.production', 'Manufacturing Order', index=True, check_company=True,
                                    domain="[('product_id', '=', product_id)]")
    workorder_id = fields.Many2one('mrp.workorder', compute='_compute_workorder_id', store=True)
    workcenter_id = fields.Many2one('mrp.workcenter', compute='_compute_workorder_id', store=True, index=True)
    date = fields.Datetime('Inspected On', readonly=True, copy=False)
    user_id = fields.Many2one('res.users', 'Inspector', readonly=True, copy=False)
    inspected_qty = fields.Integer('Parts Inspected', compute='_compute_inspected_qty', store=True, readonly=False, precompute=True)
    rejected_qty = fields.Integer('Parts Rejected', copy=False)
    measure = fields.Float('Mean Measured Value', digits=(16, 3), copy=False, group_operator='avg')
    defect_type_id = fields.Many2one('industrial.defect.type', 'Defect', copy=False)
    note = fields.Char('Observation', copy=False)
    state = fields.Selection([('todo', 'To Do'), ('pass', 'Passed'), ('fail', 'Failed')],
                             default='todo', readonly=True, required=True, copy=False, tracking=True)
    nonconformity_id = fields.Many2one('industrial.nonconformity', 'Non-conformity', readonly=True, copy=False)

    @api.constrains('inspected_qty', 'rejected_qty')
    def _check_quantities(self):
        for inspection in self:
            if inspection.inspected_qty < 1 or not 0 <= inspection.rejected_qty <= inspection.inspected_qty:
                raise ValidationError(_("The rejected quantity must lie between 0 and the inspected quantity."))

    @api.depends('point_id')
    def _compute_inspected_qty(self):
        for inspection in self:
            inspection.inspected_qty = inspection.point_id.sample_size or 1

    @api.depends('production_id.workorder_ids', 'point_id.workcenter_id')
    def _compute_workorder_id(self):
        for inspection in self:
            workcenter = inspection.point_id.workcenter_id
            workorders = inspection.sudo().production_id.workorder_ids
            workorder = workorders.filtered(lambda w: w.workcenter_id.id == workcenter.id)[:1] if workcenter else workorders[-1:]
            inspection.workorder_id = workorder
            inspection.workcenter_id = workcenter.id or workorder.workcenter_id.id

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            vals['state'] = 'todo'
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('industrial.quality.inspection') or 'New'
        return super().create(vals_list)

    def write(self, vals):
        result = {'point_id', 'production_id', 'inspected_qty', 'rejected_qty', 'measure', 'defect_type_id', 'state', 'date', 'user_id'}
        if 'state' in vals or (result & set(vals) and self.filtered(lambda i: i.state != 'todo')):
            raise UserError(_("The result of an inspection is recorded with its button and cannot be changed afterwards."))
        return super().write(vals)

    def unlink(self):
        if self.filtered(lambda i: i.state != 'todo'):
            raise UserError(_("A completed inspection cannot be deleted."))
        return super().unlink()

    def action_validate(self):
        self._record_result()

    def _record_result(self, at=None):
        """Decide from the tolerance and the rejected parts, then open the non-conformity."""
        for inspection in self:
            if inspection.state != 'todo':
                raise UserError(_("%s is already completed.", inspection.name))
            point = inspection.point_id
            out = point.check_type == 'measure' and not point.tolerance_min <= inspection.measure <= point.tolerance_max
            failed = out or inspection.rejected_qty > 0
            if failed and not inspection.defect_type_id:
                raise UserError(_("Choose the defect found before recording a failed inspection."))
            super(IndustrialQualityInspection, inspection).write({
                'state': 'fail' if failed else 'pass', 'date': at or fields.Datetime.now(), 'user_id': self.env.uid})
            if failed:
                inspection.nonconformity_id = self.env['industrial.nonconformity'].sudo().create({
                    'product_id': inspection.product_id.id, 'production_id': inspection.production_id.id,
                    'workorder_id': inspection.workorder_id.id, 'workcenter_id': inspection.workcenter_id.id,
                    'defect_type_id': inspection.defect_type_id.id, 'quantity': inspection.rejected_qty or inspection.inspected_qty,
                    'company_id': inspection.company_id.id, 'date': fields.Datetime.context_timestamp(self, at or fields.Datetime.now()).date(),
                    'description': _("%(name)s: %(point)s, measured %(value).3f %(unit)s", name=inspection.name,
                                     point=point.name, value=inspection.measure, unit=point.unit or '')
                    if point.check_type == 'measure' else _("%(name)s: %(point)s", name=inspection.name, point=point.name)})

    def action_view_nonconformity(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'name': _("Non-conformity"), 'res_model': 'industrial.nonconformity', 'view_mode': 'form', 'res_id': self.nonconformity_id.id}
