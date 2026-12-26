from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError


class MaintenanceEquipment(models.Model):
    _inherit = 'maintenance.equipment'

    flow_sequence = fields.Integer('Position on the Line', default=10, help="Order of the machine in the material flow of its line.")
    drawing = fields.Selection([
        ('generic', 'Generic Machine'), ('turning', 'Turning Center'), ('milling', 'Milling Center'), ('washing', 'Washing Station'),
        ('press', 'Press'), ('robot', 'Welding Robot'), ('assembly', 'Assembly Station')], 'Drawing in the Plant View', default='generic', required=True)


class IndustrialTwin(models.AbstractModel):
    """Live picture of the plant, built only from ERP records and received readings."""
    _name = 'industrial.twin'
    _description = 'Plant Twin'

    @api.model
    def get_state(self):
        if not self.env.user.has_group('industrial_oee.group_industrial_viewer'):
            raise AccessError(_("The plant view needs an SBR213 role."))
        center = self.sudo().env['industrial.control.center']
        scope = {'days': 30, 'date_to': fields.Date.context_today(self), 'line_id': False,
                 'workcenters': self.sudo().env['mrp.workcenter'].search([('company_id', 'in', (False, self.env.company.id))])}
        scope['date_from'] = scope['date_to'] - timedelta(days=29)
        rows = center._machines(scope)
        machines = self.sudo().env['maintenance.equipment'].browse([row['id'] for row in rows])
        totals = {keys[0].id: values for keys, values in center._oee(scope, groupby=['workcenter_id'])}
        now = fields.Datetime.now()
        for row, machine in zip(rows, machines):
            stop = self.sudo().env['mrp.workcenter.productivity'].search([
                ('workcenter_id', '=', machine.workcenter_id.id), ('date_end', '=', False), ('loss_id.is_breakdown', '=', True)], limit=1)
            order = machine.work_order_ids.filtered(lambda o: o.state in ('in_progress', 'planned', 'draft') and (
                o.state == 'in_progress' or o.downtime_log_id))[:1]
            row.update({
                'sequence': machine.flow_sequence, 'drawing': machine.drawing, 'stop_minutes': int((now - stop.date_start).total_seconds() / 60) if stop else 0,
                'stop_reason': stop.loss_id.name or '', 'order': {'id': order.id, 'name': order.name, 'title': order.title,
                                                                 'technician': order.technician_id.name or ''} if order else False,
                'good': totals.get(machine.workcenter_id.id, {}).get('good', 0.0),
                'points': [{'id': p.id, 'name': p.name, 'value': p.last_value, 'unit': p.unit, 'state': p.state, 'warning': p.warning_limit,
                            'critical': p.critical_limit, 'simulated': p.last_source == 'simulation',
                            'age': int((now - p.last_date).total_seconds() / 60) if p.last_date else False} for p in machine.point_ids]})
        lines = {}
        for row in rows:
            lines.setdefault(row['line'] or _("Other machines"), []).append(row)
        return {
            'lines': [{'name': name, 'machines': sorted(items, key=lambda r: (r['sequence'], r['name']))} for name, items in lines.items()],
            'demo': bool(self.sudo().env['ir.config_parameter'].get_param('industrial.demonstration_data')),
            'updated': fields.Datetime.to_string(fields.Datetime.context_timestamp(self, now))[11:19]}
