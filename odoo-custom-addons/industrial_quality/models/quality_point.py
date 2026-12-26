from statistics import mean, stdev

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

# A capability computed on fewer values would be misleading.
MIN_CAPABILITY_VALUES = 25


class IndustrialDefectType(models.Model):
    _name = 'industrial.defect.type'
    _description = 'Defect Type'
    _order = 'code'

    name = fields.Char(required=True, translate=True)
    code = fields.Char(required=True)
    active = fields.Boolean(default=True)
    severity = fields.Selection([('minor', 'Minor'), ('major', 'Major'), ('critical', 'Critical')], default='major', required=True)

    _sql_constraints = [('code_unique', 'UNIQUE(code)', 'The code of a defect type must be unique.')]


class IndustrialQualityPoint(models.Model):
    _name = 'industrial.quality.point'
    _description = 'Quality Control Point'
    _inherit = ['mail.thread']
    _order = 'product_id, name'
    _check_company_auto = True

    name = fields.Char('Characteristic', required=True)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    product_id = fields.Many2one('product.product', required=True, index=True, check_company=True)
    workcenter_id = fields.Many2one('mrp.workcenter', 'Work Center', check_company=True,
                                    help="Work center that creates the characteristic. Defects are charged to it.")
    check_type = fields.Selection([('measure', 'Measurement'), ('visual', 'Pass / Fail')], default='measure', required=True)
    unit = fields.Char()
    target = fields.Float(digits=(16, 3))
    tolerance_min = fields.Float('Lower Tolerance', digits=(16, 3), tracking=True)
    tolerance_max = fields.Float('Upper Tolerance', digits=(16, 3), tracking=True)
    sample_size = fields.Integer(default=5, required=True)
    is_blocking = fields.Boolean('Blocks the Order', default=True, tracking=True,
                                 help="The manufacturing order cannot be closed before this inspection is done.")
    instruction = fields.Text()
    inspection_ids = fields.One2many('industrial.quality.inspection', 'point_id', 'Inspections')
    value_count = fields.Integer('Measured Values', compute='_compute_capability')
    process_mean = fields.Float('Mean', compute='_compute_capability', digits=(16, 3))
    cpk = fields.Float('Cpk', compute='_compute_capability', digits=(16, 2),
                       help="min(upper - mean, mean - lower) / 3 sigma on the last 50 measures. Shown from 25 measures. "
                            "It assumes a stable process with a normal distribution.")

    @api.constrains('check_type', 'tolerance_min', 'tolerance_max', 'target', 'sample_size')
    def _check_tolerance(self):
        for point in self:
            if point.sample_size < 1:
                raise ValidationError(_("At least one part must be inspected."))
            if point.check_type == 'measure' and not (
                    point.tolerance_min < point.tolerance_max and point.tolerance_min <= point.target <= point.tolerance_max):
                raise ValidationError(_("Expected: lower tolerance <= target <= upper tolerance."))

    @api.depends('inspection_ids.state', 'inspection_ids.measure', 'tolerance_min', 'tolerance_max')
    def _compute_capability(self):
        for point in self:
            values = self.env['industrial.quality.inspection'].search([
                ('point_id', '=', point.id), ('state', 'in', ('pass', 'fail'))], order='date desc', limit=50).mapped('measure') \
                if point.check_type == 'measure' and isinstance(point.id, int) else []
            point.value_count = len(values)
            point.process_mean = mean(values) if values else 0.0
            sigma = stdev(values) if len(values) >= MIN_CAPABILITY_VALUES else 0.0
            point.cpk = min(point.tolerance_max - point.process_mean,
                            point.process_mean - point.tolerance_min) / (3 * sigma) if sigma else 0.0
