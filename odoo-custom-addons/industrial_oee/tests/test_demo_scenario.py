from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install', 'industrial_oee')
class TestDemoScenario(TransactionCase):
    """End-to-end: sale -> MTO manufacturing -> scrap -> delivery -> OEE -> alert."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._set_aside_loaded_scenario()
        cls.workcenters = cls.env['oee.demo.loader']._load()
        cls.cnc = cls.workcenters.filtered(lambda w: w.code == 'WC-CNC')
        cls.press = cls.workcenters - cls.cnc
        cls.workorders = cls.workcenters.order_ids

    @classmethod
    def _set_aside_loaded_scenario(cls):
        """The scenario may already be in the tested database: free its unique codes."""
        workcenters = cls.env['mrp.workcenter'].search([('code', 'in', ('WC-CNC', 'WC-PRS'))])
        workcenters.write({'code': 'OLD'})
        for equipment in workcenters.equipment_ids:
            equipment.serial_no = f'OLD-{equipment.id}'
        cls.env.flush_all()

    def test_standard_documents(self):
        productions = self.workorders.production_id
        self.assertEqual(len(productions), 10)
        self.assertEqual(set(productions.mapped('state')), {'done'})
        sales = self.env['sale.order'].search([('name', 'in', productions.mapped('origin'))])
        self.assertEqual(len(sales), 10)
        for sale in sales:
            self.assertEqual(sale.order_line.qty_delivered, sale.order_line.product_uom_qty)
        for product in productions.product_id:
            self.assertEqual(product.qty_available, 0, "launched = delivered + rejected")
        self.assertEqual(len(self.workorders.scrap_ids), 20)

    def test_all_days_are_computed_and_plausible(self):
        records = self.workcenters.oee_record_ids
        self.assertEqual(len(records), 40)
        self.assertFalse(records.filtered('data_issue'))
        self.assertEqual(set(records.mapped('opening_time')), {480.0})
        for record in records:
            self.assertAlmostEqual(record.unlogged_time, 0, 1)
            self.assertAlmostEqual(
                record.oee, record.availability * record.performance * record.quality / 1e4, 1)

    def test_hand_check_of_last_cnc_order(self):
        """Order 10: 235 good brackets x 2.4 min; 2 days minus a 20 min planned stop."""
        records = self.cnc.oee_record_ids.sorted('date')[-2:]
        self.assertAlmostEqual(sum(records.mapped('valuable_time')), 235 * 2.4, 1)
        self.assertAlmostEqual(sum(records.mapped('loading_time')), 940)
        self.assertAlmostEqual(sum(records.mapped('breakdown_time')), 90)

    def test_decisions(self):
        types = set(self.cnc.oee_alert_ids.mapped('alert_type'))
        self.assertIn('reliability', types)
        self.assertTrue(types - {'reliability'}, "the CNC rolling OEE is under its threshold")
        self.assertTrue(self.cnc.oee_alert_ids.maintenance_request_id)
        self.assertFalse(self.press.oee_alert_ids)

    def test_validation_wizard(self):
        wizard = self.env['oee.validation'].create({})
        wizard.action_validate()
        self.assertEqual(wizard.state, 'passed')
        self.assertLess(wizard.max_deviation, 0.1)
        lines = wizard.failure_line_ids.filtered(lambda l: l.workcenter_id == self.cnc)
        self.assertEqual(len(lines), 8)
        fourth = lines.filtered(lambda l: l.failure_number == 4)
        history = lines.filtered(lambda l: l.failure_number < 4).mapped('actual_hours')
        self.assertAlmostEqual(fourth.predicted_hours, sum(history) / 3, delta=0.1)

    def test_validation_detects_an_error(self):
        """A corrupted record must make the verification fail."""
        self.cnc.oee_record_ids[0].valuable_time += 60
        wizard = self.env['oee.validation'].create({})
        wizard.action_validate()
        self.assertEqual(wizard.state, 'failed')

    def test_dashboard(self):
        data = self.env['oee.record'].get_dashboard_data(60, self.cnc.id)
        self.assertEqual(len(data['trend']), 20)
        self.assertAlmostEqual(data['losses'][-1]['cumulated'], 100)
        cascade = data['cascade']
        self.assertAlmostEqual(sum(loss['minutes'] for loss in data['losses']),
                               cascade['loading'] - cascade['valuable'], 0)
        totals = self.cnc._get_oee_totals(fields.Date.today() - timedelta(days=59), fields.Date.today())
        self.assertAlmostEqual(data['kpis']['oee'], totals['oee'])

    def test_scenario_loads_only_once(self):
        with self.assertRaises(UserError):
            self.env['oee.demo.loader']._load()

    def test_administrator_loads_it_from_the_interface(self):
        manager = new_test_user(self.env, 'oee_admin', groups='industrial_oee.group_oee_manager',
                                context={'no_reset_password': True})
        self._set_aside_loaded_scenario()
        self.env['oee.demo.wizard'].with_user(manager).create({}).action_load()
        self.assertEqual(self.env['mrp.workcenter'].search_count([('code', 'in', ('WC-CNC', 'WC-PRS'))]), 2)

    def test_customers_are_listed_as_customers(self):
        customers = self.env['sale.order'].search(
            [('name', 'in', self.workorders.production_id.mapped('origin'))]).partner_id
        self.assertEqual(len(customers), 2)
        self.assertTrue(all(customer.customer_rank for customer in customers))
