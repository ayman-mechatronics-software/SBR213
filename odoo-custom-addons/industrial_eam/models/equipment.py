from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

LEVELS = [('1', '1 - Negligible'), ('2', '2 - Minor'), ('3', '3 - Moderate'), ('4', '4 - Major'), ('5', '5 - Severe')]
# Weights of the criticality matrix; their sum is 1.
CRITICALITY_WEIGHTS = {'crit_safety': 0.30, 'crit_production': 0.35, 'crit_quality': 0.20, 'crit_cost': 0.15}


class MaintenanceEquipment(models.Model):
    _inherit = 'maintenance.equipment'
    _parent_store = True

    asset_code = fields.Char('Asset Code', tracking=True, index=True)
    parent_id = fields.Many2one('maintenance.equipment', 'Part of', index=True, ondelete='restrict', check_company=True)
    parent_path = fields.Char(index=True, unaccent=False)
    child_ids = fields.One2many('maintenance.equipment', 'parent_id', 'Sub-assemblies')
    line_id = fields.Many2one(related='workcenter_id.line_id', store=True, index=True)
    manufacturer = fields.Char()
    installation_date = fields.Date()
    expected_life_years = fields.Float('Expected Life (years)')
    age_years = fields.Float('Age (years)', compute='_compute_age_years', digits=(16, 1))
    lifecycle_state = fields.Selection([
        ('commissioning', 'Commissioning'), ('operation', 'In Operation'),
        ('ageing', 'End of Life'), ('decommissioned', 'Decommissioned'),
    ], default='operation', required=True, tracking=True)

    crit_safety = fields.Selection(LEVELS, 'Safety Impact', default='2', required=True)
    crit_production = fields.Selection(LEVELS, 'Production Impact', default='3', required=True)
    crit_quality = fields.Selection(LEVELS, 'Quality Impact', default='2', required=True)
    crit_cost = fields.Selection(LEVELS, 'Repair Cost Impact', default='2', required=True)
    criticality_score = fields.Float(compute='_compute_criticality', store=True, digits=(16, 2))
    criticality = fields.Selection([('a', 'A - Critical'), ('b', 'B - Important'), ('c', 'C - Standard')],
                                   compute='_compute_criticality', store=True, tracking=True,
                                   help="A: score of 3.5 or more, or a severe safety impact. B: 2.5 or more. C: below.")
    operational_state = fields.Selection([
        ('running', 'Running'), ('idle', 'Idle'), ('maintenance', 'Under Maintenance'),
        ('down', 'Breakdown'), ('out', 'Out of Service'),
    ], compute='_compute_operational_state')

    spec_ids = fields.One2many('industrial.equipment.spec', 'equipment_id', 'Technical Data', copy=True)
    part_ids = fields.One2many('industrial.equipment.part', 'equipment_id', 'Spare Parts', copy=True)
    document_ids = fields.Many2many('ir.attachment', 'equipment_document_rel', 'equipment_id', 'attachment_id', 'Documents')
    plan_ids = fields.One2many('industrial.maintenance.plan', 'equipment_id', 'Maintenance Plans')
    point_ids = fields.One2many('industrial.measurement.point', 'equipment_id', 'Measurement Points')
    work_order_ids = fields.One2many('industrial.work.order', 'equipment_id', 'Work Orders')
    alert_ids = fields.One2many('oee.alert', 'equipment_id', 'Alerts')
    open_order_count = fields.Integer(compute='_compute_counts')
    active_alert_count = fields.Integer(compute='_compute_counts')
    maintenance_cost_12m = fields.Float('Maintenance Cost (12 months)', compute='_compute_counts')

    _sql_constraints = [
        ('asset_code_unique', 'UNIQUE(asset_code)', 'The asset code must be unique.')]

    @api.constrains('parent_id')
    def _check_hierarchy(self):
        if not self._check_recursion():
            raise ValidationError(_("An equipment cannot be part of itself."))

    @api.depends('installation_date')
    def _compute_age_years(self):
        today = fields.Date.context_today(self)
        for equipment in self:
            equipment.age_years = max((today - equipment.installation_date).days, 0) / 365.25 \
                if equipment.installation_date else 0.0

    @api.depends(*CRITICALITY_WEIGHTS)
    def _compute_criticality(self):
        for equipment in self:
            score = sum(int(equipment[name] or 1) * weight for name, weight in CRITICALITY_WEIGHTS.items())
            equipment.criticality_score = score
            equipment.criticality = 'a' if round(score, 2) >= 3.5 or equipment.crit_safety == '5' \
                else 'b' if round(score, 2) >= 2.5 else 'c'

    @api.depends('lifecycle_state', 'workcenter_id.time_ids.date_end', 'work_order_ids.state')
    def _compute_operational_state(self):
        # sudo: the state of a machine is public information, its time logs are not.
        machines = self.sudo()
        logs = machines.env['mrp.workcenter.productivity'].search([
            ('workcenter_id', 'in', machines.workcenter_id.ids), ('date_end', '=', False)])
        running = logs.filtered(lambda l: l.loss_type in ('productive', 'performance')).workcenter_id
        broken = logs.filtered('loss_id.is_breakdown').workcenter_id
        active = {equipment.id for [equipment] in machines.env['industrial.work.order']._read_group(
            [('equipment_id', 'in', self.ids), ('state', '=', 'in_progress')], ['equipment_id'])}
        for equipment, machine in zip(self, machines):
            equipment.operational_state = (
                'out' if equipment.lifecycle_state == 'decommissioned'
                else 'maintenance' if equipment.id in active
                else 'down' if machine.workcenter_id in broken
                else 'running' if machine.workcenter_id in running
                else 'idle')

    def _compute_counts(self):
        orders = dict(self.env['industrial.work.order']._read_group(
            [('equipment_id', 'in', self.ids), ('state', 'not in', ('done', 'cancel'))], ['equipment_id'], ['__count']))
        alerts = dict(self.env['oee.alert']._read_group(
            [('equipment_id', 'in', self.ids), ('state', '!=', 'done')], ['equipment_id'], ['__count']))
        costs = dict(self.env['industrial.work.order']._read_group(
            [('equipment_id', 'in', self.ids), ('state', '=', 'done'),
             ('finished_at', '>=', fields.Datetime.subtract(fields.Datetime.now(), years=1))],
            ['equipment_id'], ['maintenance_cost:sum']))
        for equipment in self:
            equipment.open_order_count = orders.get(equipment, 0)
            equipment.active_alert_count = alerts.get(equipment, 0)
            equipment.maintenance_cost_12m = costs.get(equipment, 0.0)

    def _action_related(self, xmlid, domain, **context):
        action = self.env['ir.actions.act_window']._for_xml_id(xmlid)
        return {**action, 'domain': domain, 'context': context}

    def action_view_work_orders(self):
        self.ensure_one()
        return self._action_related('industrial_eam.action_work_order', [('equipment_id', '=', self.id)],
                                    default_equipment_id=self.id)

    def action_view_alerts(self):
        self.ensure_one()
        return self._action_related('industrial_oee.action_oee_alert', [('equipment_id', '=', self.id)])

    def action_view_performance(self):
        self.ensure_one()
        return self._action_related('industrial_oee.action_oee_record', [('workcenter_id', '=', self.workcenter_id.id)])

    def action_view_readings(self):
        self.ensure_one()
        return self._action_related('industrial_eam.action_reading', [('equipment_id', '=', self.id)])

    def action_report_breakdown(self):
        self.ensure_one()
        return self._action_related('industrial_eam.action_breakdown_wizard', [], default_equipment_id=self.id)


class IndustrialEquipmentSpec(models.Model):
    _name = 'industrial.equipment.spec'
    _description = 'Equipment Technical Data'
    _order = 'sequence, id'

    equipment_id = fields.Many2one('maintenance.equipment', required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(default=10)
    name = fields.Char('Characteristic', required=True)
    value = fields.Char(required=True)
    unit = fields.Char()
