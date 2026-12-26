from odoo import _, fields, models


class MaintenanceEquipment(models.Model):
    _inherit = 'maintenance.equipment'

    workcenter_id = fields.Many2one(
        'mrp.workcenter', 'Work Center', check_company=True, index=True, tracking=True,
        help="Work center driven by this equipment. OEE alerts of the work center "
             "create maintenance requests on this equipment.")
    oee_status = fields.Selection(related='workcenter_id.oee_status')
    rolling_oee = fields.Float(related='workcenter_id.rolling_oee')
    mtbf_hours = fields.Float(related='workcenter_id.mtbf_hours')
    mttr_hours = fields.Float(related='workcenter_id.mttr_hours')
    pm_interval_hours = fields.Float(related='workcenter_id.pm_interval_hours')
    hours_since_maintenance = fields.Float(related='workcenter_id.hours_since_maintenance')


class MaintenanceRequest(models.Model):
    _inherit = 'maintenance.request'

    oee_alert_ids = fields.One2many('oee.alert', 'maintenance_request_id', 'OEE Alerts')

    def write(self, vals):
        res = super().write(vals)
        if 'stage_id' in vals:
            alerts = self.filtered('stage_id.done').sudo().oee_alert_ids.filtered(lambda a: a.state != 'done')
            alerts._resolve(_("Closed by the completion of the maintenance request."))
        return res
