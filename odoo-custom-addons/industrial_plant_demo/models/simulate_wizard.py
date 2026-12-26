from datetime import timedelta

from odoo import _, fields, models


class IndustrialSimulateWizard(models.TransientModel):
    """Plays the role of the sensors in the live demonstration."""
    _name = 'industrial.simulate.wizard'
    _description = 'Simulate Sensor Values'

    point_id = fields.Many2one('industrial.measurement.point', 'Measurement Point', required=True,
                               default=lambda self: self.env['industrial.measurement.point'].search([('code', '=', 'TRN-01-1')], limit=1))
    last_value = fields.Float(related='point_id.last_value', string='Present Value')
    warning_limit = fields.Float(related='point_id.warning_limit')
    critical_limit = fields.Float(related='point_id.critical_limit')
    unit = fields.Char(related='point_id.unit')
    end_value = fields.Float('Value to Reach', required=True, default=6.2)

    def action_simulate(self):
        """Six values over the last ten minutes, through the same door as a real gateway."""
        self.ensure_one()
        now = fields.Datetime.now().replace(microsecond=0)
        start = self.last_value or self.end_value
        result = self.env['industrial.gateway'].sudo()._store([{
            'code': self.point_id.code, 'value': round(start + (self.end_value - start) * (index + 1) / 6, 2),
            'date': fields.Datetime.to_string(now - timedelta(seconds=100 * (5 - index)))} for index in range(6)], 'simulation')
        return {'type': 'ir.actions.client', 'tag': 'display_notification', 'params': {
            'title': _("Simulated values sent"), 'type': 'info',
            'message': _("%(count)d values stored on %(point)s.", count=result['accepted'], point=self.point_id.name),
            'next': {'type': 'ir.actions.client', 'name': _("Plant View"), 'tag': 'industrial_twin.plant'}}}
