from datetime import date, datetime, timedelta

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged

MONDAY = date(2024, 3, 4)


@tagged('post_install', '-at_install', 'industrial_oee')
class TestOeeEngine(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.engine = cls.env['oee.engine']
        cls.calendar = cls.env['resource.calendar'].create({'name': 'Test shift', 'tz': 'UTC'})
        cls.workcenter = cls.env['mrp.workcenter'].create({
            'name': 'Test Lathe', 'resource_calendar_id': cls.calendar.id,
            'oee_target': 85, 'oee_alert_threshold': 65, 'oee_window_days': 7})
        cls.equipment = cls.env['maintenance.equipment'].create(
            {'name': 'Lathe', 'workcenter_id': cls.workcenter.id})
        cls.component, cls.product = cls.env['product.product'].create([
            {'name': 'Bar', 'detailed_type': 'product'}, {'name': 'Shaft', 'detailed_type': 'product'}])
        cls.bom = cls.env['mrp.bom'].create({
            'product_tmpl_id': cls.product.product_tmpl_id.id,
            'bom_line_ids': [(0, 0, {'product_id': cls.component.id, 'product_qty': 1})],
            'operation_ids': [(0, 0, {'name': 'Turning', 'workcenter_id': cls.workcenter.id,
                                      'time_cycle_manual': 1.5, 'ideal_cycle_time': 1.0})]})
        cls.productive = cls.env.ref('mrp.block_reason7')
        cls.breakdown = cls.env.ref('mrp.block_reason1')
        cls.setup_loss = cls.env.ref('mrp.block_reason2')
        cls.planned = cls.env.ref('industrial_oee.loss_planned_stop')
        cls.user = new_test_user(cls.env, 'oee_user', groups='industrial_oee.group_oee_user',
                                context={'no_reset_password': True})

    def _at(self, day, hour, minute=0):
        return datetime(day.year, day.month, day.day, hour, minute)

    def _log(self, begin, end, loss, workorder=None):
        return self.env['mrp.workcenter.productivity'].create({
            'workcenter_id': self.workcenter.id, 'loss_id': loss.id, 'date_start': begin, 'date_end': end,
            'workorder_id': workorder.id if workorder else False})

    def _workorder(self, quantity, rejects=0):
        self.env['stock.quant']._update_available_quantity(
            self.component, self.env.ref('stock.stock_location_stock'), quantity)
        production = self.env['mrp.production'].create({
            'product_id': self.product.id, 'product_qty': quantity, 'bom_id': self.bom.id})
        production.action_confirm()
        production.qty_producing = quantity
        production._set_qty_producing()
        production.button_mark_done()
        self.assertEqual(production.state, 'done')
        workorder = production.workorder_ids
        workorder.time_ids.unlink()
        if rejects:
            self.env['stock.scrap'].create({
                'product_id': self.product.id, 'scrap_qty': rejects, 'production_id': production.id,
                'workorder_id': workorder.id, 'location_id': production.location_dest_id.id}).do_scrap()
        return workorder

    def _standard_day(self, day=MONDAY, quantity=350, rejects=7):
        workorder = self._workorder(quantity, rejects)
        self._log(self._at(day, 8), self._at(day, 9), self.breakdown, workorder)
        self._log(self._at(day, 9), self._at(day, 12), self.productive, workorder)
        self._log(self._at(day, 13), self._at(day, 17), self.productive, workorder)
        return workorder

    def test_day_matches_hand_calculation(self):
        self._standard_day()
        record = self.engine._compute_records(self.workcenter, MONDAY, MONDAY)
        self.assertEqual(len(record), 1)
        self.assertAlmostEqual(record.opening_time, 480)
        self.assertAlmostEqual(record.breakdown_time, 60)
        self.assertAlmostEqual(record.run_time, 420)
        self.assertAlmostEqual(record.ideal_time, 350)
        self.assertAlmostEqual(record.scrap_qty, 7)
        self.assertAlmostEqual(record.availability, 87.5)
        self.assertAlmostEqual(record.performance, 83.33, 1)
        self.assertAlmostEqual(record.quality, 98.0)
        self.assertAlmostEqual(record.oee, 71.46, 1)
        self.assertFalse(record.data_issue)

    def test_planned_stop_does_not_degrade_oee(self):
        self._log(self._at(MONDAY, 8), self._at(MONDAY, 10), self.planned)
        workorder = self._workorder(360)
        self._log(self._at(MONDAY, 10), self._at(MONDAY, 12), self.productive, workorder)
        self._log(self._at(MONDAY, 13), self._at(MONDAY, 17), self.productive, workorder)
        record = self.engine._compute_records(self.workcenter, MONDAY, MONDAY)
        self.assertAlmostEqual(record.loading_time, 360)
        self.assertAlmostEqual(record.oee, 100)

    def test_order_over_two_days_is_prorated(self):
        workorder = self._workorder(300)
        tuesday = MONDAY + timedelta(days=1)
        self._log(self._at(MONDAY, 8), self._at(MONDAY, 12), self.productive, workorder)
        self._log(self._at(tuesday, 8), self._at(tuesday, 10), self.productive, workorder)
        records = self.engine._compute_records(self.workcenter, MONDAY, tuesday).sorted('date')
        self.assertEqual(records.mapped('produced_qty'), [200, 100])

    def test_overtime_extends_opening_time(self):
        saturday = MONDAY + timedelta(days=5)
        workorder = self._workorder(100)
        self._log(self._at(saturday, 8), self._at(saturday, 10), self.productive, workorder)
        record = self.engine._compute_records(self.workcenter, saturday, saturday)
        self.assertAlmostEqual(record.opening_time, 120)
        self.assertAlmostEqual(record.oee, 83.33, 1)

    def test_night_log_is_split_at_midnight(self):
        workorder = self._workorder(100)
        self._log(self._at(MONDAY, 22), self._at(MONDAY + timedelta(days=1), 2), self.productive, workorder)
        records = self.engine._compute_records(self.workcenter, MONDAY, MONDAY + timedelta(days=1)).sorted('date')
        self.assertEqual(records.mapped('logged_run_time'), [120, 120])

    def test_wrong_cycle_time_is_flagged(self):
        self._standard_day(quantity=900, rejects=0)
        record = self.engine._compute_records(self.workcenter, MONDAY, MONDAY)
        self.assertGreater(record.performance, 100)
        self.assertTrue(record.data_issue)

    def test_recompute_is_idempotent_and_cleans_stale_days(self):
        self._standard_day()
        first = self.engine._compute_records(self.workcenter, MONDAY, MONDAY)
        second = self.engine._compute_records(self.workcenter, MONDAY, MONDAY)
        self.assertEqual(first, second)
        self.workcenter.time_ids.unlink()
        self.engine._compute_records(self.workcenter, MONDAY, MONDAY)
        self.assertFalse(first.exists())

    def test_group_oee_is_weighted(self):
        """The OEE of a group is not the average of the daily OEE values."""
        Record = self.env['oee.record']
        Record.create([
            {'workcenter_id': self.workcenter.id, 'date': MONDAY, 'opening_time': 100,
             'logged_run_time': 100, 'ideal_time': 100, 'valuable_time': 100},
            {'workcenter_id': self.workcenter.id, 'date': MONDAY + timedelta(days=1), 'opening_time': 300,
             'logged_run_time': 300, 'ideal_time': 60, 'valuable_time': 60}])
        [(oee,)] = Record._read_group([('workcenter_id', '=', self.workcenter.id)], [], ['oee:avg'])
        self.assertAlmostEqual(oee, 40.0)   # 160 / 400, whereas the plain mean is 60

    def _create_failures(self):
        """Three failures separated by 10, 20 and 30 run hours; repairs of 1 h."""
        cursor = self._at(MONDAY, 0)
        for hours in (10, 20, 30):
            self._log(cursor, cursor + timedelta(hours=hours), self.productive)
            cursor += timedelta(hours=hours)
            log = self._log(cursor, cursor + timedelta(hours=1), self.breakdown)
            log.duration = 60
            cursor += timedelta(hours=1)
        return cursor

    def test_mtbf_mttr(self):
        self._create_failures()
        figures = self.workcenter._get_reliability(MONDAY + timedelta(days=5))
        self.assertEqual(figures['failures'], 3)
        self.assertAlmostEqual(figures['mtbf'], 20.0)
        self.assertAlmostEqual(figures['mttr'], 1.0)
        self.assertAlmostEqual(figures['interval'], 7.13, 2)
        self.assertAlmostEqual(figures['hours_since'], 0.0)

    def test_preventive_alert_lifecycle(self):
        cursor = self._create_failures()
        self._log(cursor, cursor + timedelta(hours=9), self.productive)
        today = MONDAY + timedelta(days=4)
        alert = self.engine._evaluate(self.workcenter, today)
        self.assertEqual(alert.alert_type, 'reliability')
        request = alert.maintenance_request_id
        self.assertEqual(request.maintenance_type, 'preventive')
        self.assertEqual(request.equipment_id, self.equipment)
        self.assertEqual(self.engine._evaluate(self.workcenter, today), alert, "no duplicate")
        self.assertEqual(len(self.equipment.maintenance_ids), 1)
        request.stage_id = self.env['maintenance.stage'].search([('done', '=', True)], limit=1)
        self.assertEqual(alert.state, 'done')
        request.close_date = today
        self.assertFalse(self.engine._evaluate(self.workcenter, today), "the service restarts the clock")

    def test_service_completed_today_silences_the_alert_in_any_timezone(self):
        cursor = self._create_failures()
        self._log(cursor, cursor + timedelta(hours=9), self.productive)
        today = MONDAY + timedelta(days=4)
        done = self.env['maintenance.stage'].search([('done', '=', True)], limit=1)
        for tz in ('Europe/Paris', 'UTC', 'America/New_York'):
            with self.subTest(tz=tz):
                self.calendar.tz = tz
                self.equipment.maintenance_ids.unlink()
                alert = self.engine._evaluate(self.workcenter, today)
                self.assertEqual(alert.alert_type, 'reliability')
                alert.maintenance_request_id.stage_id = done
                alert.maintenance_request_id.close_date = today
                self.assertFalse(self.engine._evaluate(self.workcenter, today))

    def test_low_oee_alert_names_the_cause(self):
        workorder = self._workorder(200)
        self._log(self._at(MONDAY, 8), self._at(MONDAY, 12), self.breakdown, workorder)
        self._log(self._at(MONDAY, 13), self._at(MONDAY, 17), self.productive, workorder)
        self.engine._compute_records(self.workcenter, MONDAY, MONDAY)
        alert = self.engine._evaluate(self.workcenter, MONDAY)
        self.assertEqual((alert.alert_type, alert.severity), ('availability', '1_critical'))
        self.assertAlmostEqual(alert.value, 41.67, 1)
        self.assertEqual(alert.maintenance_request_id.maintenance_type, 'corrective')

    def test_quality_alert_is_not_sent_to_maintenance(self):
        workorder = self._workorder(470, 300)
        self._log(self._at(MONDAY, 8), self._at(MONDAY, 12), self.productive, workorder)
        self._log(self._at(MONDAY, 13), self._at(MONDAY, 17), self.productive, workorder)
        self.engine._compute_records(self.workcenter, MONDAY, MONDAY)
        alert = self.engine._evaluate(self.workcenter, MONDAY)
        self.assertEqual(alert.alert_type, 'quality')
        self.assertFalse(alert.maintenance_request_id)

    def test_no_alert_on_target(self):
        self._standard_day(quantity=410, rejects=0)
        self.engine._compute_records(self.workcenter, MONDAY, MONDAY)
        self.assertFalse(self.engine._evaluate(self.workcenter, MONDAY))

    def test_request_without_equipment(self):
        self.equipment.workcenter_id = False
        alert = self.env['oee.alert'].create({
            'workcenter_id': self.workcenter.id, 'alert_type': 'availability', 'title': 'Test'})
        with self.assertRaises(UserError):
            alert.action_create_maintenance_request()

    def test_settings_validation(self):
        with self.assertRaises(ValidationError):
            self.workcenter.oee_alert_threshold = 95
        with self.assertRaises(ValidationError):
            self.workcenter.reliability_target = 100
        with self.assertRaises(ValidationError):
            self.breakdown.is_planned_stop = True

    def test_user_rights(self):
        self._standard_day()
        wizard = self.env['oee.compute.wizard'].with_user(self.user).create(
            {'date_from': MONDAY, 'date_to': MONDAY, 'workcenter_ids': [(6, 0, self.workcenter.ids)],
             'evaluate_alerts': False})
        action = wizard.action_compute()
        record = self.env['oee.record'].with_user(self.user).search(action['domain'])
        self.assertEqual(len(record), 1)
        with self.assertRaises(AccessError):
            record.valuable_time = 480
        outsider = new_test_user(self.env, 'outsider', groups='base.group_user', context={'no_reset_password': True})
        with self.assertRaises(AccessError):
            self.env['oee.record'].with_user(outsider).get_dashboard_data()

    def test_every_user_sees_the_same_figures(self):
        """Maintenance requests are hidden from non-followers; KPIs must not depend on it."""
        cursor = self._create_failures()
        self._log(cursor, cursor + timedelta(hours=9), self.productive)
        request = self.env['maintenance.request'].create({'name': 'Service', 'equipment_id': self.equipment.id})
        request.stage_id = self.env['maintenance.stage'].search([('done', '=', True)], limit=1)
        request.close_date = MONDAY + timedelta(days=4)
        today = MONDAY + timedelta(days=5)
        expected = self.workcenter._get_reliability(today)
        self.assertEqual(expected['hours_since'], 0)
        self.assertEqual(self.workcenter.with_user(self.user)._get_reliability(today), expected)
        self.env['oee.alert'].create({
            'workcenter_id': self.workcenter.id, 'alert_type': 'availability', 'title': 'Test',
            'maintenance_request_id': request.id})
        data = self.env['oee.record'].with_user(self.user).get_dashboard_data(30, self.workcenter.id)
        self.assertEqual(data['open_alerts'], 1)

    def test_compute_wizard_errors(self):
        Wizard = self.env['oee.compute.wizard']
        with self.assertRaises(ValidationError):
            Wizard.create({'date_from': MONDAY, 'date_to': MONDAY - timedelta(days=1)})
        with self.assertRaises(UserError):
            Wizard.create({'date_from': MONDAY, 'date_to': MONDAY,
                           'workcenter_ids': [(6, 0, self.workcenter.ids)]}).action_compute()

    def test_administrator_gets_no_other_application(self):
        manager = new_test_user(self.env, 'oee_admin', groups='industrial_oee.group_oee_manager',
                                context={'no_reset_password': True})
        self.assertFalse(manager.has_group('sales_team.group_sale_manager'))
        self.assertFalse(manager.has_group('stock.group_stock_manager'))

    def test_stop_wizard(self):
        Wizard = self.env['oee.stop.wizard'].with_user(self.user)
        values = {'workcenter_id': self.workcenter.id, 'loss_id': self.breakdown.id}
        Wizard.create({**values, 'date_start': self._at(MONDAY, 9), 'minutes': 45}).action_declare()
        self.assertAlmostEqual(self.workcenter.time_ids.duration, 45)
        record = self.env['oee.record'].search([('workcenter_id', '=', self.workcenter.id), ('date', '=', MONDAY)])
        self.assertAlmostEqual(record.breakdown_time, 45, msg="an old stop refreshes its own day")
        with self.assertRaises(ValidationError):   # overlap
            Wizard.create({**values, 'date_start': self._at(MONDAY, 9, 30), 'minutes': 45}).action_declare()
        with self.assertRaises(ValidationError):   # closed on Sunday
            Wizard.create({**values, 'date_start': self._at(date(2024, 3, 3), 9), 'minutes': 45}).action_declare()
        with self.assertRaises(ValidationError):   # future
            Wizard.create({**values, 'date_start': datetime.now(), 'minutes': 45})
