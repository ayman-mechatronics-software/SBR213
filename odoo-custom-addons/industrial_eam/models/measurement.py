from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class IndustrialMeasurementPoint(models.Model):
    _name = 'industrial.measurement.point'
    _description = 'Measurement Point'
    _order = 'equipment_id, name'

    name = fields.Char(required=True)
    code = fields.Char(required=True, help="Identifier used by the acquisition gateway.")
    active = fields.Boolean(default=True)
    equipment_id = fields.Many2one('maintenance.equipment', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='equipment_id.company_id', store=True)
    unit = fields.Char(required=True)
    direction = fields.Selection([('max', 'Must Stay Below'), ('min', 'Must Stay Above')], default='max', required=True)
    warning_limit = fields.Float(required=True)
    critical_limit = fields.Float(required=True)
    range_min = fields.Float('Sensor Minimum', help="A value outside the sensor range is rejected.")
    range_max = fields.Float('Sensor Maximum', default=1000.0)
    reading_ids = fields.One2many('industrial.reading', 'point_id', 'Readings')
    last_value = fields.Float(compute='_compute_last', store=True)
    last_date = fields.Datetime(compute='_compute_last', store=True)
    last_source = fields.Char(compute='_compute_last', store=True)
    state = fields.Selection([('none', 'No Reading'), ('normal', 'Normal'), ('warning', 'Warning'), ('critical', 'Critical')],
                             compute='_compute_state', store=True)

    _sql_constraints = [('code_unique', 'UNIQUE(code)', 'The code of a measurement point must be unique.')]

    @api.depends('name', 'equipment_id')
    def _compute_display_name(self):
        for point in self:
            point.display_name = f"{point.name} - {point.equipment_id.name}" if point.equipment_id else point.name

    @api.constrains('direction', 'warning_limit', 'critical_limit', 'range_min', 'range_max')
    def _check_limits(self):
        for point in self:
            sign = 1 if point.direction == 'max' else -1
            if sign * point.critical_limit <= sign * point.warning_limit:
                raise ValidationError(_("The critical limit must lie beyond the warning limit."))
            if point.range_min >= point.range_max:
                raise ValidationError(_("The sensor range is empty."))

    @api.depends('reading_ids.value', 'reading_ids.date')
    def _compute_last(self):
        for point in self:
            last = self.env['industrial.reading'].search([('point_id', '=', point.id)], order='date desc', limit=1)
            point.last_value, point.last_date, point.last_source = last.value, last.date, last.source

    @api.depends('last_date', 'last_value', 'direction', 'warning_limit', 'critical_limit')
    def _compute_state(self):
        for point in self:
            point.state = point._classify(point.last_value) if point.last_date else 'none'

    def _classify(self, value):
        self.ensure_one()
        sign = 1 if self.direction == 'max' else -1
        if sign * value >= sign * self.critical_limit:
            return 'critical'
        return 'warning' if sign * value >= sign * self.warning_limit else 'normal'

    def _evaluate(self):
        """Raise or clear the condition alert, then open the condition-based orders."""
        Alert = self.env['oee.alert'].sudo()
        for point in self.sudo():
            key = f'condition:{point.id}'
            if point.state not in ('warning', 'critical'):
                Alert._clear_event(key, _("The measured value is back to normal."))
                continue
            limit = point.critical_limit if point.state == 'critical' else point.warning_limit
            simulated = _(" (simulated value)") if point.last_source == 'simulation' else ''
            Alert._raise_event(key, {
                'alert_type': 'condition', 'equipment_id': point.equipment_id.id,
                'workcenter_id': point.equipment_id.workcenter_id.id,
                'severity': '1_critical' if point.state == 'critical' else '2_warning',
                'title': _("%(point)s out of limits on %(machine)s", point=point.name, machine=point.equipment_id.name),
                'value': point.last_value, 'threshold': limit, 'value_unit': point.unit,
                'recommendation': _("%(point)s measured at %(value).2f %(unit)s%(simulated)s for a limit of %(limit).2f. "
                                    "Inspect the machine before the next production order.",
                                    point=point.name, value=point.last_value, unit=point.unit,
                                    simulated=simulated, limit=limit),
            }, evidence_date=point.last_date)
            self.env['industrial.maintenance.plan'].sudo().search(
                [('trigger', '=', 'condition'), ('point_id', '=', point.id)])._generate_orders()


class IndustrialReading(models.Model):
    _name = 'industrial.reading'
    _description = 'Equipment Reading'
    _order = 'date desc, id desc'

    point_id = fields.Many2one('industrial.measurement.point', required=True, ondelete='cascade')
    equipment_id = fields.Many2one(related='point_id.equipment_id', store=True, index=True)
    company_id = fields.Many2one(related='point_id.company_id', store=True)
    unit = fields.Char(related='point_id.unit')
    date = fields.Datetime(required=True, default=fields.Datetime.now)
    value = fields.Float(required=True, group_operator='avg')
    source = fields.Selection([('manual', 'Manual'), ('gateway', 'Machine Gateway'), ('simulation', 'Simulation')],
                              required=True, default='manual', readonly=True)

    _sql_constraints = [
        ('point_date_unique', 'UNIQUE(point_id, date)', 'A reading already exists for this point at this time.')]

    @api.constrains('value', 'date')
    def _check_reading(self):
        limit = fields.Datetime.now() + timedelta(minutes=5)
        for reading in self:
            point = reading.point_id
            if not point.range_min <= reading.value <= point.range_max:
                raise ValidationError(_("%(value)s is outside the sensor range of %(point)s.", value=reading.value, point=point.name))
            if reading.date > limit:
                raise ValidationError(_("A reading cannot be dated in the future."))

    @api.autovacuum
    def _gc_readings(self):
        """Keep the raw values for a limited time (400 days unless configured)."""
        days = int(self.env['ir.config_parameter'].sudo().get_param('industrial.reading_retention_days', 400))
        self.sudo().search([('date', '<', fields.Datetime.now() - timedelta(days=max(days, 90)))], limit=50000).unlink()

    @api.model_create_multi
    def create(self, vals_list):
        readings = super().create(vals_list)
        if not self.env.context.get('skip_evaluation'):
            readings.point_id._evaluate()
        return readings
