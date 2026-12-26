from odoo import fields, models, tools


class MrpWorkorder(models.Model):
    _inherit = 'mrp.workorder'

    oee_defect_qty = fields.Float(
        'Defective Units Not Scrapped', copy=False, digits='Product Unit of Measure',
        help="Units reworked or rejected by the machine without a scrap order. They were not "
             "right first time, so they lower the quality factor of the OEE.")

    _sql_constraints = [
        ('oee_defect_qty_positive', 'CHECK(oee_defect_qty >= 0)', 'The defective quantity cannot be negative.')]


class MrpWorkcenterProductivity(models.Model):
    _inherit = 'mrp.workcenter.productivity'

    def init(self):
        tools.create_index(self._cr, 'mrp_productivity_workcenter_date_idx', self._table, ['workcenter_id', 'date_start'])
