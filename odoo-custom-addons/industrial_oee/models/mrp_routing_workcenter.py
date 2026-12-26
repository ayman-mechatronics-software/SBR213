from odoo import fields, models


class MrpRoutingWorkcenter(models.Model):
    _inherit = 'mrp.routing.workcenter'

    ideal_cycle_time = fields.Float(
        'Rated Cycle Time', digits=(16, 3),
        help="Nominal machine time in minutes for one cycle, used as the OEE "
             "performance reference. If empty, the default duration is used.")

    _sql_constraints = [
        ('ideal_cycle_time_positive', 'CHECK(ideal_cycle_time >= 0)',
         'The rated cycle time cannot be negative.'),
    ]
