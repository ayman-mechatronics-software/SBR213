from datetime import timedelta

from odoo import fields
from odoo.tests import TransactionCase, new_test_user


class IndustrialCase(TransactionCase):
    """One machine with its line, work center, team and one spare part in stock."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True, no_reset_password=True))
        cls.now = fields.Datetime.now().replace(second=0)
        calendar = cls.env['resource.calendar'].create({
            'name': 'Test 24/7', 'tz': 'UTC', 'attendance_ids': [fields.Command.clear()] + [fields.Command.create({
                'name': 'Day', 'dayofweek': str(day), 'hour_from': 0, 'hour_to': 24, 'day_period': 'morning'})
                for day in range(7)]})
        cls.line = cls.env['industrial.line'].create({'name': 'Test Line', 'code': 'T-LINE'})
        cls.workcenter = cls.env['mrp.workcenter'].create({
            'name': 'Test Press', 'code': 'T-PRS', 'line_id': cls.line.id, 'costs_hour': 60.0,
            'resource_calendar_id': calendar.id})
        cls.team = cls.env['maintenance.team'].create({'name': 'Test Team', 'hourly_cost': 30.0})
        users = {name: new_test_user(cls.env, f'test_{name}', groups=group) for name, group in {
            'viewer': 'industrial_oee.group_industrial_viewer', 'operator': 'industrial_oee.group_oee_user',
            'technician': 'industrial_eam.group_technician', 'colleague': 'industrial_eam.group_technician',
            'manager': 'industrial_eam.group_maintenance_manager',
            'storekeeper': 'industrial_eam.group_inventory_manager'}.items()}
        for name, user in users.items():
            setattr(cls, name, user)
        cls.machine = cls.env['maintenance.equipment'].create({
            'name': 'Test Machine', 'asset_code': 'T-001', 'workcenter_id': cls.workcenter.id,
            'maintenance_team_id': cls.team.id, 'technician_user_id': cls.technician.id,
            'crit_safety': '3', 'crit_production': '5', 'crit_quality': '3', 'crit_cost': '3'})
        cls.loss = cls.env['mrp.workcenter.productivity.loss'].create({
            'name': 'Test breakdown', 'manual': True, 'is_breakdown': True,
            'loss_id': cls.env['mrp.workcenter.productivity.loss.type'].search([('loss_type', '=', 'availability')], limit=1).id})
        cls.productive = cls.env['mrp.workcenter.productivity.loss'].search([('loss_type', '=', 'productive')], limit=1)
        cls.mode = cls.env['industrial.failure.mode'].create({
            'name': 'Test bearing', 'code': 'T-BRG', 'category': 'mechanical', 'loss_id': cls.loss.id})
        cls.part = cls.env['product.product'].create({
            'name': 'Test Bearing', 'type': 'product', 'is_spare_part': True, 'standard_price': 40.0})
        cls.env['industrial.equipment.part'].create({
            'equipment_id': cls.machine.id, 'product_id': cls.part.id, 'is_critical': True})
        cls.stock = cls.env['stock.warehouse'].search([('company_id', '=', cls.env.company.id)], limit=1).lot_stock_id
        cls._set_stock(5)

    @classmethod
    def _set_stock(cls, quantity):
        cls.env['stock.quant'].with_context(inventory_mode=True).create({
            'product_id': cls.part.id, 'location_id': cls.stock.id, 'inventory_quantity': quantity})._apply_inventory()

    def _log(self, loss, start, hours, **values):
        return self.env['mrp.workcenter.productivity'].create({
            'workcenter_id': self.workcenter.id, 'loss_id': loss.id, 'company_id': self.env.company.id,
            'date_start': start, 'date_end': start + timedelta(hours=hours), **values})

    def _report(self, user=None, start=None, mode=None):
        return self.env['industrial.breakdown.wizard'].with_user(user or self.operator).create({
            'equipment_id': self.machine.id, 'failure_mode_id': (mode or self.mode).id,
            'date_start': start or self.now - timedelta(hours=1), 'description': 'Noise then stop'})._report()

    def _order(self, **values):
        return self.env['industrial.work.order'].create({
            'title': 'Test order', 'equipment_id': self.machine.id, 'order_type': 'preventive', **values})

    def _diagnose(self, order):
        order.write({'failure_mode_id': self.mode.id, 'root_cause': 'wear', 'corrective_action': 'Bearing replaced'})
