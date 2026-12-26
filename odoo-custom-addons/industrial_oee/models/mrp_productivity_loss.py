from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class MrpWorkcenterProductivityLoss(models.Model):
    _inherit = 'mrp.workcenter.productivity.loss'

    is_breakdown = fields.Boolean(
        'Is a Breakdown',
        help="Logs with this reason count as failures in MTBF and MTTR.")
    is_planned_stop = fields.Boolean(
        'Is a Planned Stop',
        help="Logs with this reason are removed from the loading time and do not degrade the OEE.")

    @api.constrains('is_breakdown', 'is_planned_stop', 'loss_id')
    def _check_stop_nature(self):
        for loss in self:
            if loss.is_breakdown and loss.is_planned_stop:
                raise ValidationError(_("A reason cannot be both a breakdown and a planned stop."))
            if (loss.is_breakdown or loss.is_planned_stop) and loss.loss_type != 'availability':
                raise ValidationError(_("Breakdowns and planned stops must belong to the Availability category."))
