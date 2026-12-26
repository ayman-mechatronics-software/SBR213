from odoo import fields, models


class IndustrialFailureMode(models.Model):
    _name = 'industrial.failure.mode'
    _description = 'Failure Mode'
    _order = 'category, name'

    name = fields.Char(required=True, translate=True)
    code = fields.Char(required=True)
    active = fields.Boolean(default=True)
    category = fields.Selection([
        ('mechanical', 'Mechanical'), ('electrical', 'Electrical'), ('hydraulic', 'Hydraulic / Pneumatic'),
        ('control', 'Control / Sensor'), ('tooling', 'Tooling'), ('operation', 'Operation / Setting'),
    ], required=True)
    loss_id = fields.Many2one(
        'mrp.workcenter.productivity.loss', 'Stop Reason', domain=[('is_breakdown', '=', True)],
        help="Reason logged on the work center when this failure stops the machine.")

    _sql_constraints = [('code_unique', 'UNIQUE(code)', 'The code of a failure mode must be unique.')]


class MaintenanceTeam(models.Model):
    _inherit = 'maintenance.team'

    hourly_cost = fields.Float('Labour Cost per Hour', default=0.0)

    _sql_constraints = [('hourly_cost_positive', 'CHECK(hourly_cost >= 0)', 'The hourly cost cannot be negative.')]
