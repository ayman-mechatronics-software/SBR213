from odoo import _, fields, models
from odoo.exceptions import UserError


class MaintenanceRequest(models.Model):
    _inherit = 'maintenance.request'

    work_order_ids = fields.One2many('industrial.work.order', 'request_id', 'Work Orders')

    def write(self, vals):
        res = super().write(vals)
        if 'stage_id' in vals:
            for order in self.filtered('stage_id.done').sudo().work_order_ids:
                if order.state in ('in_progress', 'on_hold'):
                    raise UserError(_("Work order %s is running. Finish it to close the request.", order.name))
                if order.state in ('draft', 'planned'):
                    order.message_post(body=_("Request closed directly: the work order was not executed."))
                    order.action_cancel()
        return res

    def action_open_work_order(self):
        """Open the work order of the request, creating it when needed."""
        self.ensure_one()
        order = self.work_order_ids[:1] or self._create_work_order()
        return {'type': 'ir.actions.act_window', 'name': _("Work Order"), 'res_model': 'industrial.work.order', 'view_mode': 'form', 'res_id': order.id}

    def _create_work_order(self, **values):
        self.ensure_one()
        if self.stage_id.done or not self.equipment_id:
            raise UserError(_("An open request with an equipment is needed to create a work order."))
        return self.env['industrial.work.order'].create({
            'title': self.name, 'equipment_id': self.equipment_id.id, 'request_id': self.id,
            'order_type': self.maintenance_type, 'team_id': self.maintenance_team_id.id,
            'technician_id': (self.user_id or self.equipment_id.technician_user_id).id,
            'planned_start': self.schedule_date, 'description': self.description, 'company_id': self.company_id.id, **values})
