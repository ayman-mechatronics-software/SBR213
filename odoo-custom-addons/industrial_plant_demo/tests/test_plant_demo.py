from datetime import timedelta

from odoo import SUPERUSER_ID, fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, new_test_user, tagged

from ..tools.factory_model import MACHINES, simulate

DAYS = 14


@tagged('post_install', '-at_install')
class TestPlantDemo(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(user=SUPERUSER_ID, context={'tz': 'Europe/Paris', 'lang': 'en_US'})
        if cls.env['industrial.line'].search_count([('code', 'in', ('L1', 'L2'))]):
            cls.skipTest(cls, "The plant is already loaded in this database")
        cls.mails = cls.env['mail.mail'].search_count([])
        cls.workcenters = cls.env['industrial.plant.demo']._load(days=DAYS)
        cls.today = fields.Date.context_today(cls.workcenters)

    def test_events_become_records(self):
        """Every simulated breakdown and service has exactly one finished work order."""
        history = simulate(DAYS)
        for kind, order_type in (('breakdown', 'corrective'), ('service', 'preventive')):
            expected = sum(event[2] == kind for day in history for code in MACHINES for event in day[code]['events'])
            self.assertEqual(self.env['industrial.work.order'].search_count(
                [('state', '=', 'done'), ('order_type', '=', order_type)]), expected, kind)

    def test_nobody_is_notified(self):
        self.assertEqual(self.env['mail.mail'].search_count([]), self.mails)

    def test_simulated_data_is_labelled(self):
        self.assertTrue(self.env['ir.config_parameter'].get_param('industrial.demonstration_data'))
        self.assertEqual(set(self.env['industrial.reading'].search([]).mapped('source')), {'simulation'})

    def test_reorder_rules_survive_the_scheduler(self):
        Rule = self.env['stock.warehouse.orderpoint']
        Rule._unlink_processed_orderpoints()
        self.assertEqual(Rule.search_count([('product_id.is_spare_part', '=', True)]), 6)

    def test_no_password_is_created(self):
        self.env.cr.execute("SELECT count(*), count(password) FROM res_users WHERE login LIKE 'demo.%'")
        self.assertEqual(self.env.cr.fetchone(), (8, 0))

    def test_stock_stays_consistent(self):
        internal = self.env['stock.quant'].search([('location_id.usage', '=', 'internal')])
        self.assertFalse(internal.filtered(lambda quant: quant.quantity < 0))
        self.assertFalse(self.env['mrp.production'].search_count([('state', 'not in', ('done', 'progress')), ('origin', '=', 'Demonstration')]))

    def test_oee_matches_the_events(self):
        """Availability recomputed from the simulator, without Odoo."""
        history = simulate(DAYS)
        for workcenter in self.workcenters:
            events = [event for day in history for event in day[workcenter.code]['events']]
            run = sum(stop - start for start, stop, kind in events if kind == 'run')
            planned = sum(stop - start for start, stop, kind in events if kind in ('planned', 'service'))
            records = self.env['oee.record'].search([('workcenter_id', '=', workcenter.id), ('date', '<', self.today)])
            self.assertAlmostEqual(sum(records.mapped('run_time')), run, delta=5)
            self.assertAlmostEqual(sum(records.mapped('loading_time')), 1440 * DAYS - planned, delta=5)

    def test_independent_sql_validation(self):
        validation = self.env['oee.validation'].create({})
        validation.action_validate()
        self.assertEqual((validation.state, len(validation.kpi_line_ids)), ('passed', len(self.workcenters)))
        self.assertLess(validation.max_deviation, 0.01)

    def test_cannot_be_loaded_twice(self):
        with self.assertRaises(UserError):
            self.env['industrial.plant.demo']._load(days=DAYS)

    def test_live_scenario(self):
        """Simulated values raise one alert; the wizard is reserved to administrators."""
        point = self.env['industrial.measurement.point'].search([('code', '=', 'TRN-01-1')])
        manager = new_test_user(self.env, 'demo_test_manager', groups='industrial_eam.group_maintenance_manager')
        with self.assertRaises(AccessError):
            self.env['industrial.simulate.wizard'].with_user(manager).create({'point_id': point.id})
        alerts = self.env['oee.alert'].search([])
        self.env['industrial.simulate.wizard'].create({'point_id': point.id, 'end_value': 6.2}).action_simulate()
        self.assertAlmostEqual(point.last_value, 6.2)
        self.assertGreaterEqual(point.last_date, fields.Datetime.now() - timedelta(minutes=1))
        raised = self.env['oee.alert'].search([]) - alerts
        self.assertEqual(raised.equipment_id.asset_code, 'TRN-01')
        self.env['industrial.simulate.wizard'].create({'point_id': point.id, 'end_value': 6.3}).action_simulate()
        self.assertEqual(self.env['oee.alert'].search([]) - alerts, raised, "a repeated value must not duplicate the alert")

    def test_ten_step_scenario(self):
        """The scenario of the video, each step done by the role in charge."""
        def as_role(record, role):
            return record.with_user(self.env['res.users'].search([('login', '=', f'demo.{role}')]))

        machine = self.env['maintenance.equipment'].search([('asset_code', '=', 'TRN-01')])
        workcenter = machine.workcenter_id
        point = machine.point_ids
        Log = self.env['mrp.workcenter.productivity']
        # 1. Normal production
        running = Log.search([('workcenter_id', '=', workcenter.id), ('date_end', '=', False)])
        self.assertEqual((running.loss_type, machine.operational_state, point.state), ('productive', 'running', 'normal'))
        # 2-3. Degradation, automatic alert and condition-based order
        self.env['industrial.simulate.wizard'].create({'point_id': point.id, 'end_value': 6.2}).action_simulate()
        alert = self.env['oee.alert'].search([('rule_key', '=', f'condition:{point.id}'), ('state', '!=', 'done')])
        self.assertEqual(len(alert), 1)
        self.assertTrue(machine.work_order_ids.filtered(lambda o: o.order_type == 'condition' and o.state not in ('done', 'cancel')))
        # 4. Breakdown reported from the workshop
        wizard = as_role(self.env['industrial.breakdown.wizard'], 'production').create({
            'equipment_id': machine.id, 'failure_mode_id': self.env.ref('industrial_eam.failure_bearing').id, 'description': 'Loud noise'})
        order = self.env['industrial.work.order'].browse(wizard.action_report()['res_id'])
        self.assertTrue(running.date_end)
        self.assertEqual(machine.operational_state, 'down')
        self.assertEqual(self.env['oee.alert'].search_count([('rule_key', '=', f'breakdown:{machine.id}'), ('state', '!=', 'done')]), 1)
        # 5. Spare part reserved, then the intervention starts
        bearing = self.env['product.product'].search([('default_code', '=', 'SP-BRG')])
        stock = bearing.qty_available
        technician = as_role(order, 'technician1')
        technician.part_ids = [fields.Command.create({'product_id': bearing.id, 'planned_qty': 1})]
        technician.action_reserve_parts()
        self.assertEqual((bearing.qty_available, bearing.free_qty), (stock, stock - 1))
        technician.action_start()
        # 6-8. Cannot close without a diagnosis; closing consumes the part and restarts the machine
        with self.assertRaises(UserError):
            technician.action_done()
        technician.write({'root_cause': 'wear', 'corrective_action': 'Bearing replaced'})
        technician.action_done()
        self.assertEqual((order.state, bearing.qty_available), ('done', stock - 1))
        self.assertTrue(order.downtime_log_id.date_end)
        self.assertEqual(machine.operational_state, 'running', "the interrupted production resumes")
        resumed = Log.search([('workcenter_id', '=', workcenter.id), ('date_end', '=', False)])
        self.assertEqual((len(resumed), resumed.workorder_id, resumed.date_start), (1, running.workorder_id, order.downtime_log_id.date_end))
        self.assertFalse(self.env['oee.alert'].search_count([('rule_key', '=', f'breakdown:{machine.id}'), ('state', '!=', 'done')]))
        # 9. OEE recalculated with the stop; 10. visible to management
        records = self.env['oee.record'].search([('workcenter_id', '=', workcenter.id), ('date', '=', self.today)])
        self.assertTrue(records)
        data = as_role(self.env['industrial.control.center'], 'viewer').get_data('overview', 30, False)
        self.assertTrue(data)
