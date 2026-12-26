from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged

from ..models.alert import rejection_z


@tagged('post_install', '-at_install')
class TestQuality(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True, no_reset_password=True))
        cls.quality = new_test_user(cls.env, 'test_quality', groups='industrial_quality.group_quality_manager')
        cls.operator = new_test_user(cls.env, 'test_operator', groups='industrial_oee.group_oee_user')
        cls.viewer = new_test_user(cls.env, 'test_viewer', groups='industrial_oee.group_industrial_viewer')
        calendar = cls.env['resource.calendar'].create({
            'name': 'Test 24/7', 'tz': 'UTC', 'attendance_ids': [fields.Command.clear()] + [fields.Command.create({
                'name': 'Day', 'dayofweek': str(day), 'hour_from': 0, 'hour_to': 24, 'day_period': 'morning'}) for day in range(7)]})
        cls.workcenter = cls.env['mrp.workcenter'].create({'name': 'Test Lathe', 'code': 'T-LTH', 'resource_calendar_id': calendar.id})
        cls.product = cls.env['product.product'].create({'name': 'Test Shaft', 'type': 'product', 'standard_price': 12.0})
        cls.bom = cls.env['mrp.bom'].create({
            'product_tmpl_id': cls.product.product_tmpl_id.id, 'product_qty': 1,
            'operation_ids': [fields.Command.create({'name': 'Turning', 'workcenter_id': cls.workcenter.id,
                                                     'time_mode': 'manual', 'time_cycle_manual': 6.0})]})
        cls.point = cls.env['industrial.quality.point'].create({
            'name': 'Diameter', 'product_id': cls.product.id, 'workcenter_id': cls.workcenter.id, 'unit': 'mm',
            'target': 20, 'tolerance_min': 19.95, 'tolerance_max': 20.05, 'sample_size': 5})
        cls.defect = cls.env.ref('industrial_quality.defect_dimension')
        cls.productive = cls.env['mrp.workcenter.productivity.loss'].search([('loss_type', '=', 'productive')], limit=1)

    def _produce(self, quantity=10):
        production = self.env['mrp.production'].create({
            'product_id': self.product.id, 'product_qty': quantity, 'bom_id': self.bom.id})
        production.action_confirm()
        production.qty_producing = quantity
        start = fields.Datetime.now() - timedelta(hours=3)
        self.env['mrp.workcenter.productivity'].create({
            'workcenter_id': self.workcenter.id, 'workorder_id': production.workorder_ids.id, 'loss_id': self.productive.id,
            'company_id': self.env.company.id, 'date_start': start, 'date_end': start + timedelta(hours=1)})
        return production

    def test_blocking_inspection(self):
        production = self._produce()
        inspection = production.inspection_ids
        self.assertEqual((len(inspection), inspection.workcenter_id, inspection.inspected_qty), (1, self.workcenter, 5))
        production.action_confirm()
        self.assertEqual(len(production.inspection_ids), 1)
        with self.assertRaisesRegex(UserError, 'inspections to do'):
            production.button_mark_done()
        inspection.measure = 20.01
        inspection.with_user(self.operator).action_validate()
        self.assertEqual((inspection.state, inspection.user_id), ('pass', self.operator))
        production.button_mark_done()
        self.assertEqual(production.state, 'done')

    def _failed(self, quantity, disposition):
        production = self._produce()
        inspection = production.inspection_ids.with_user(self.operator)
        inspection.write({'measure': 20.2, 'rejected_qty': quantity})
        with self.assertRaisesRegex(UserError, 'defect'):
            inspection.action_validate()
        inspection.defect_type_id = self.defect
        inspection.action_validate()
        record = inspection.nonconformity_id.with_user(self.quality)
        record.disposition = disposition
        return production, record

    def _quality_rate(self):
        today = self.workcenter._get_local_today()
        return self.workcenter._get_oee_totals(today - timedelta(days=2), today)['quality']

    def test_scrap_lowers_stock_and_oee(self):
        production, record = self._failed(2, 'scrap')
        with self.assertRaisesRegex(UserError, 'Finish manufacturing order'):
            record.action_apply_disposition()
        production.button_mark_done()
        self.assertEqual(self.product.qty_available, 10)
        record.action_apply_disposition()
        self.assertEqual((self.product.qty_available, record.cost, record.state), (8, 24, 'action'))
        self.assertEqual(record.sudo().scrap_id.defect_type_id, self.defect)
        self.assertAlmostEqual(self._quality_rate(), 80.0)

    def test_defects_count_every_rejected_part_once(self):
        """A scrap made by a non-conformity counts once; a direct scrap counts too; accepted parts do not."""
        before = self._defects()
        for quantity, disposition in ((3, 'scrap'), (5, 'accept')):
            production, record = self._failed(quantity, disposition)
            production.button_mark_done()
            record.action_apply_disposition()
        production = self._produce()
        production.inspection_ids.measure = 20
        production.inspection_ids.action_validate()
        production.button_mark_done()
        self.env['stock.scrap'].create({
            'product_id': self.product.id, 'product_uom_id': self.product.uom_id.id, 'scrap_qty': 2, 'production_id': production.id,
            'workorder_id': production.workorder_ids.id, 'location_id': production.location_dest_id.id, 'defect_type_id': self.defect.id}).do_scrap()
        self.assertEqual((before, self._defects()), (0, 5))

    def _defects(self):
        rows = self.env['industrial.nonconformity']._get_defects(fields.Date.today(), self.workcenter)
        return sum(item['quantity'] for item in rows.values())

    def test_rework_lowers_oee_but_not_stock(self):
        production, record = self._failed(3, 'rework')
        production.button_mark_done()
        record.action_apply_disposition()
        self.assertEqual(self.product.qty_available, 10)
        self.assertAlmostEqual(self._quality_rate(), 70.0)
        with self.assertRaises(UserError):
            record.action_apply_disposition()
        with self.assertRaises(UserError):
            record.quantity = 1

    def test_scrap_more_than_stock(self):
        record = self.env['industrial.nonconformity'].create({
            'product_id': self.product.id, 'defect_type_id': self.defect.id, 'quantity': 5, 'disposition': 'scrap'})
        with self.assertRaisesRegex(UserError, 'cannot be scrapped'):
            record.action_apply_disposition()

    def test_closing_needs_corrective_action(self):
        record = self._failed(1, 'accept')[1]
        with self.assertRaises(UserError):
            record.action_close()
        record.action_apply_disposition()
        with self.assertRaisesRegex(UserError, 'root cause'):
            record.action_close()
        record.write({'root_cause': 'Tool wear', 'action_ids': [fields.Command.create({
            'name': 'Change the insert every 200 parts', 'date_deadline': fields.Date.today() - timedelta(days=1)})]})
        with self.assertRaisesRegex(UserError, 'Complete'):
            record.action_close()
        service = self.env['industrial.alert.service']
        alert = service._rule_overdue_actions().filtered(lambda a: a.rule_key == f'quality_action:{record.action_ids.id}')
        self.assertEqual(alert.category, 'quality')
        record.action_ids.action_complete()
        service._rule_overdue_actions()
        self.assertEqual(alert.state, 'done')
        record.action_close()
        with self.assertRaises(UserError):
            record.root_cause = 'Other'

    def test_result_cannot_be_changed(self):
        inspection = self._produce().inspection_ids
        with self.assertRaises(ValidationError):
            inspection.rejected_qty = 9
        inspection.write({'rejected_qty': 0, 'measure': 20.0})
        inspection.action_validate()
        for action in (lambda: inspection.write({'measure': 21}), inspection.action_validate, inspection.unlink,
                       lambda: inspection.write({'state': 'todo'})):
            with self.assertRaises(UserError):
                action()

    def test_tolerance_and_capability(self):
        with self.assertRaises(ValidationError):
            self.point.tolerance_max = 19
        inspections = self.env['industrial.quality.inspection'].create([{'point_id': self.point.id}] * 30)
        for index, inspection in enumerate(inspections):
            inspection.measure = 20.0 + (0.01 if index % 2 else -0.01)
            inspection.action_validate()
        self.point.invalidate_recordset()
        # sigma = 0.01 x sqrt(30/29); Cpk = 0.05 / (3 sigma) = 1.639
        self.assertAlmostEqual(self.point.cpk, 1.639, places=2)

    def test_drift_rule(self):
        self.assertAlmostEqual(rejection_z(20, 200, 20, 800), 4.841, places=2)
        self.assertEqual(rejection_z(0, 10, 0, 10), 0.0)
        today = fields.Date.today()
        for offset, bad in ((20, 5), (10, 5), (2, 20)):
            self.env['oee.record'].create({
                'workcenter_id': self.workcenter.id, 'date': today - timedelta(days=offset),
                'produced_qty': 200, 'good_qty': 200 - bad, 'scrap_qty': bad})
        service = self.env['industrial.alert.service']
        key = f'quality_drift:{self.workcenter.id}'
        alert = service._rule_quality_drift().filtered(lambda a: a.rule_key == key)
        self.assertEqual((alert.severity, round(alert.value, 1), round(alert.threshold, 1)), ('1_critical', 10.0, 2.5))
        alert._resolve()
        self.assertFalse(service._rule_quality_drift().filtered(lambda a: a.rule_key == key))
        alert.resolved_date = today - timedelta(days=3)
        self.assertTrue(service._rule_quality_drift().filtered(lambda a: a.rule_key == key), "new bad parts raise it again")

    def test_security(self):
        record = self._failed(1, 'accept')[1]
        with self.assertRaises(AccessError):
            record.with_user(self.operator).disposition = 'scrap'
        with self.assertRaises(AccessError):
            record.with_user(self.viewer).action_apply_disposition()
        with self.assertRaises(AccessError):
            self.point.with_user(self.operator).tolerance_max = 25
        self.assertFalse(self.quality.has_group('stock.group_stock_manager'))
        self.assertFalse(self.quality.has_group('mrp.group_mrp_user'))
        for user in (self.viewer, self.quality, self.operator):
            for item in (record, record.production_id.inspection_ids if user != self.viewer else self.point, self.point):
                item = item.with_user(user)
                item.read(list(item.get_view(False, 'form')['models'][item._name]))
