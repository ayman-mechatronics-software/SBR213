from datetime import timedelta

from odoo import _, api, fields, models

# Failures within a week that reveal an unstable machine.
FAILURES_PER_WEEK = 3


class OeeAlert(models.Model):
    _inherit = 'oee.alert'

    alert_type = fields.Selection(selection_add=[
        ('breakdown', 'Breakdown'), ('condition', 'Condition Out of Limits'), ('overdue', 'Overdue Work Order'),
        ('failure_rate', 'Frequent Failures'), ('spare_stock', 'Spare Part Shortage'),
    ], ondelete={key: 'cascade' for key in ('breakdown', 'condition', 'overdue', 'failure_rate', 'spare_stock')})
    work_order_id = fields.Many2one('industrial.work.order', 'Work Order', compute='_compute_work_order_id')

    @api.model
    def _get_categories(self):
        return {**super()._get_categories(), 'spare_stock': 'inventory'}

    @api.depends('maintenance_request_id.work_order_ids')
    def _compute_work_order_id(self):
        for alert in self:
            alert.work_order_id = alert.sudo().maintenance_request_id.work_order_ids[:1]

    def _create_maintenance_request(self):
        """The request comes with its work order."""
        super()._create_maintenance_request()
        for alert in self.filtered(lambda a: a.maintenance_request_id and not a.work_order_id
                                   and not a.maintenance_request_id.stage_id.done):
            alert.maintenance_request_id._create_work_order(
                order_type='condition' if alert.alert_type == 'condition' else alert.maintenance_request_id.maintenance_type)

    def action_view_work_order(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'name': _("Work Order"), 'res_model': 'industrial.work.order', 'view_mode': 'form',
                'res_id': self.work_order_id.id}


class OeeEngine(models.AbstractModel):
    _inherit = 'oee.engine'

    @api.model
    def _check_reliability(self, workcenter, today):
        """A machine with its own running-hours or condition plan follows that plan."""
        if workcenter.sudo().equipment_ids.plan_ids.filtered(lambda p: p.trigger != 'calendar'):
            return False
        return super()._check_reliability(workcenter, today)


class IndustrialAlertService(models.AbstractModel):
    _inherit = 'industrial.alert.service'

    @api.model
    def _get_rules(self):
        return super()._get_rules() + ['_rule_overdue_orders', '_rule_frequent_failures', '_rule_spare_stock']

    @api.model
    def _clear_others(self, prefix, active_keys, note):
        """Resolve the alerts of a rule whose condition has disappeared."""
        alerts = self.env['oee.alert'].search([
            ('rule_key', '=like', f'{prefix}:%'), ('state', '!=', 'done'), ('company_id', '=', self.env.company.id)])
        alerts.filtered(lambda a: a.rule_key not in active_keys)._resolve(note)

    @api.model
    def _rule_overdue_orders(self):
        Alert = self.env['oee.alert']
        alerts, keys = Alert, set()
        orders = self.env['industrial.work.order'].search([('is_overdue', '=', True), ('company_id', '=', self.env.company.id)])
        for order in orders:
            key = f'overdue:{order.id}'
            keys.add(key)
            hours = (fields.Datetime.now() - order.planned_stop).total_seconds() / 3600
            alerts |= Alert._raise_event(key, {
                'alert_type': 'overdue', 'equipment_id': order.equipment_id.id, 'workcenter_id': order.workcenter_id.id,
                'user_id': order.technician_id.id, 'value': hours, 'value_unit': 'h',
                'severity': '1_critical' if order.criticality == 'a' and hours > 24 else '2_warning',
                'title': _("%(order)s is overdue: %(title)s", order=order.name, title=order.title),
                'recommendation': _("Planned to end %(date)s. Start it, plan it again or cancel it.", date=order.planned_stop)})
        self._clear_others('overdue', keys, _("The work order is no longer overdue."))
        return alerts

    @api.model
    def _rule_frequent_failures(self):
        Alert = self.env['oee.alert']
        alerts, keys = Alert, set()
        groups = self.env['mrp.workcenter.productivity']._read_group([
            ('loss_id.is_breakdown', '=', True), ('company_id', '=', self.env.company.id),
            ('date_start', '>=', fields.Datetime.now() - timedelta(days=7))], ['workcenter_id'], ['__count', 'date_start:max'],
            having=[('__count', '>=', FAILURES_PER_WEEK)])
        for workcenter, count, last in groups:
            key = f'failure_rate:{workcenter.id}'
            keys.add(key)
            alerts |= Alert._raise_event(key, {
                'alert_type': 'failure_rate', 'workcenter_id': workcenter.id, 'equipment_id': workcenter.equipment_ids[:1].id,
                'severity': '1_critical' if count >= 2 * FAILURES_PER_WEEK else '2_warning',
                'value': count, 'threshold': FAILURES_PER_WEEK, 'value_unit': _("failures in 7 days"),
                'title': _("%(count)d breakdowns in 7 days on %(name)s", count=count, name=workcenter.name),
                'recommendation': _("Look for a common root cause in the failure history before the next repair.")},
                evidence_date=last)
        self._clear_others('failure_rate', keys, _("Fewer than %d breakdowns in the last 7 days.", FAILURES_PER_WEEK))
        return alerts

    @api.model
    def _rule_spare_stock(self):
        Alert = self.env['oee.alert']
        alerts, keys = Alert, set()
        points = self.env['stock.warehouse.orderpoint'].search([
            ('product_id.is_spare_part', '=', True), ('company_id', '=', self.env.company.id)])
        critical = self.env['industrial.equipment.part'].search([('is_critical', '=', True)]).product_id
        for product in points.product_id | critical:
            if product.spare_state == 'ok' or not (product.spare_min_qty or product in critical):
                continue
            key = f'spare_stock:{self.env.company.id}:{product.id}'
            keys.add(key)
            machines = product.equipment_part_ids.equipment_id
            alerts |= Alert._raise_event(key, {
                'alert_type': 'spare_stock', 'product_id': product.id, 'equipment_id': machines[:1].id,
                'severity': '1_critical' if product.spare_state == 'out' and product in critical else '2_warning',
                'value': product.spare_free_qty, 'threshold': product.spare_min_qty, 'value_unit': product.uom_id.name,
                'title': _("Spare part shortage: %s", product.display_name),
                'recommendation': _("%(free)g available for a minimum of %(min)g. Machines concerned: %(machines)s. "
                                    "Replenish the part.", free=product.spare_free_qty, min=product.spare_min_qty,
                                    machines=", ".join(machines.mapped('name')) or '-')})
        self._clear_others('spare_stock', keys, _("The stock is above its minimum again."))
        return alerts
