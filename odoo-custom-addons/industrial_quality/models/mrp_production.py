from odoo import _, fields, models
from odoo.exceptions import UserError


class MrpProduction(models.Model):
    _inherit = 'mrp.production'

    inspection_ids = fields.One2many('industrial.quality.inspection', 'production_id', 'Inspections')
    inspection_todo_count = fields.Integer(compute='_compute_inspection_todo_count')

    def _compute_inspection_todo_count(self):
        for production in self:
            production.inspection_todo_count = len(production.sudo().inspection_ids.filtered(lambda i: i.state == 'todo'))

    def action_confirm(self):
        res = super().action_confirm()
        self._create_inspections()
        return res

    def _create_inspections(self):
        """One inspection per control point of the product, created once."""
        Inspection = self.env['industrial.quality.inspection'].sudo()
        for production in self:
            points = self.env['industrial.quality.point'].sudo().search([
                ('product_id', '=', production.product_id.id), ('company_id', '=', production.company_id.id)])
            Inspection.create([{'point_id': point.id, 'production_id': production.id}
                               for point in points - production.sudo().inspection_ids.point_id])

    def button_mark_done(self):
        waiting = self.sudo().inspection_ids.filtered(lambda i: i.state == 'todo' and i.point_id.is_blocking)
        if waiting:
            raise UserError(_("Quality inspections to do first: %s", ", ".join(
                f"{i.production_id.name} - {i.point_id.name}" for i in waiting)))
        return super().button_mark_done()

    def action_cancel(self):
        res = super().action_cancel()
        self.sudo().inspection_ids.filtered(lambda i: i.state == 'todo').unlink()
        return res

    def action_view_inspections(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('industrial_quality.action_inspection')
        return {**action, 'domain': [('production_id', '=', self.id)], 'context': {}}
