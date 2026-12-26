from datetime import timedelta

from psycopg2 import IntegrityError

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form, tagged
from odoo.tools import mute_logger

from .common import IndustrialCase


@tagged('post_install', '-at_install')
class TestBreakdownWorkflow(IndustrialCase):

    def test_full_chain(self):
        """Report -> alert -> order -> parts -> restart -> OEE, each step by its own role."""
        order = self._report()
        log = order.sudo().downtime_log_id
        self.assertFalse(log.date_end)
        self.assertEqual(self.workcenter.working_state, 'blocked')
        self.assertEqual(self.machine.operational_state, 'down')
        alert = self.env['oee.alert'].search([('rule_key', '=', f'breakdown:{self.machine.id}')])
        self.assertEqual((alert.state, alert.severity, alert.category), ('in_progress', '1_critical', 'maintenance'))
        self.assertEqual(alert.work_order_id.id, order.id)

        mine = order.with_user(self.technician)
        mine.action_start()
        self.assertEqual(self.machine.operational_state, 'maintenance')
        mine.action_load_parts()
        mine.action_reserve_parts()
        self.assertEqual((mine.part_ids.reserved_qty, mine.parts_state), (1.0, 'reserved'))
        self.assertEqual(self.part.free_qty, 4.0)
        with self.assertRaisesRegex(UserError, 'failure mode, root cause'):
            mine.action_done()
        self._diagnose(mine)
        mine.action_done()

        self.assertEqual(order.state, 'done')
        self.assertTrue(log.date_end)
        self.assertEqual(self.workcenter.working_state, 'normal')
        self.assertEqual(self.part.qty_available, 4.0)
        self.assertEqual(order.parts_cost, 40.0)
        self.assertAlmostEqual(order.downtime_hours, 1.0, delta=0.05)
        self.assertAlmostEqual(order.downtime_cost, 60.0, delta=3)
        self.assertTrue(order.sudo().request_id.stage_id.done)
        self.assertEqual(alert.state, 'done')
        records = self.env['oee.record'].search([('workcenter_id', '=', self.workcenter.id)])
        self.assertAlmostEqual(sum(records.mapped('breakdown_time')), 60.0, delta=3)
        self.assertEqual(self.workcenter.failure_count, 1)

    def test_running_breakdown_counts_before_repair(self):
        self._report(start=self.now - timedelta(minutes=30))
        today = self.workcenter._get_local_today()
        records = self.env['oee.engine']._compute_records(self.workcenter, today - timedelta(days=1), today)
        self.assertAlmostEqual(sum(records.mapped('breakdown_time')), 30.0, delta=2)

    def test_duplicate_breakdown_refused(self):
        self._report()
        with self.assertRaisesRegex(UserError, 'already stopped'):
            self._report()

    def test_breakdown_interrupts_production(self):
        running = self.env['mrp.workcenter.productivity'].create({
            'workcenter_id': self.workcenter.id, 'loss_id': self.productive.id, 'company_id': self.env.company.id,
            'date_start': self.now - timedelta(hours=3)})
        self._report(start=self.now - timedelta(hours=1))
        self.assertEqual(running.date_end, self.now - timedelta(hours=1))

    def test_breakdown_over_logged_time_refused(self):
        self._log(self.productive, self.now - timedelta(hours=2), 1.5)
        with self.assertRaisesRegex(UserError, 'already logged'):
            self._report(start=self.now - timedelta(hours=1))

    def test_second_breakdown_raises_new_alert(self):
        first = self._report()
        first.action_start()
        self._diagnose(first)
        first.action_done()
        self.env['oee.alert'].flush_model()
        second = self._report(start=fields.Datetime.now() + timedelta(seconds=1))
        self.assertNotEqual(first, second)
        self.assertEqual(second.state, 'draft')

    def test_effectiveness(self):
        first = self._report(start=self.now - timedelta(hours=5))
        first._start(self.now - timedelta(hours=4))
        self._diagnose(first)
        first._finish(self.now - timedelta(hours=3))
        self.assertEqual(first.effectiveness, 'pending')
        second = self._report()
        second.action_start()
        self.env.invalidate_all()
        self.assertEqual(second.failure_mode_id, first.failure_mode_id)
        self.assertGreater(second.occurred_at, first.finished_at)
        self.assertEqual(first.effectiveness, 'recurrent')


@tagged('post_install', '-at_install')
class TestWorkOrder(IndustrialCase):

    def test_invalid_transitions(self):
        order = self._order()
        for method in ('action_done', 'action_hold'):
            with self.assertRaises(UserError):
                getattr(order, method)()
        with self.assertRaises(UserError):
            order.write({'state': 'done'})
        with self.assertRaises(UserError):
            order.action_plan()
        self.assertEqual(self.env['industrial.work.order'].create({
            'title': 'x', 'equipment_id': self.machine.id, 'state': 'done'}).state, 'draft')

    def test_closed_order_is_locked(self):
        order = self._order(task_ids=[fields.Command.create({'name': 'Check'})]).with_user(self.technician)
        order.technician_id = self.technician
        order.action_start()
        with self.assertRaisesRegex(UserError, 'Mandatory'):
            order.action_done()
        order.task_ids.is_done = True
        order.action_done()
        for change in (lambda: order.write({'title': 'y'}), lambda: order.task_ids.write({'is_done': False}),
                       lambda: order.action_start(), lambda: order.sudo().unlink()):
            with self.assertRaises(UserError):
                change()

    def test_insufficient_stock(self):
        order = self._order(part_ids=[fields.Command.create({'product_id': self.part.id, 'planned_qty': 8})])
        self.assertEqual(order.parts_state, 'missing')
        order.action_reserve_parts()
        self.assertEqual(order.part_ids.reserved_qty, 5)
        order.action_start()
        with self.assertRaisesRegex(UserError, 'only 5 available'):
            order.action_done()
        self.assertEqual(self.part.qty_available, 5)
        order.part_ids.consumed_qty = 3
        order.action_done()
        self.assertEqual(self.part.qty_available, 2)
        self.assertEqual(self.part.free_qty, 2)
        self.assertEqual(order.parts_cost, 120)

    def test_stock_reserved_elsewhere_is_not_available(self):
        first = self._order(part_ids=[fields.Command.create({'product_id': self.part.id, 'planned_qty': 4})])
        first.action_reserve_parts()
        second = self._order(part_ids=[fields.Command.create({'product_id': self.part.id, 'planned_qty': 2})])
        self.assertEqual((second.part_ids.available_qty, second.parts_state), (1, 'missing'))
        first.action_cancel()
        second.part_ids.invalidate_recordset()
        self.assertEqual(second.part_ids.available_qty, 5)

    def test_unused_part_returns_to_stock(self):
        order = self._order(part_ids=[fields.Command.create({'product_id': self.part.id, 'planned_qty': 2})])
        order.action_reserve_parts()
        order.action_start()
        order.part_ids.consumed_qty = 0
        order.action_done()
        self.assertEqual((self.part.qty_available, self.part.free_qty, order.parts_cost), (5, 5, 0))

    def test_hold_and_labour(self):
        order = self._order()
        start = self.now - timedelta(hours=4)
        order._start(start)
        order.labor_ids.date_end = start + timedelta(hours=1)
        with self.assertRaises(UserError):
            order.action_hold()
        order.hold_reason = 'Waiting for the part'
        order.action_hold()
        order._start(self.now - timedelta(hours=2))
        order._finish(self.now)
        self.assertAlmostEqual(order.labor_hours, 3.0, places=2)
        self.assertAlmostEqual(order.labor_cost, 90.0, places=1)

    def test_priority(self):
        """Criticality 3.7/5, no failure, preventive: 0.4 x 67.5 + 0.35 x 20 = 34."""
        self.assertAlmostEqual(self.machine.criticality_score, 3.7)
        self.assertEqual(self.machine.criticality, 'a')
        order = self._order()
        self.assertAlmostEqual(order.priority_score, 34.0, places=1)
        breakdown = self._report()
        # 27 + 0.25 x 20 (one failure) + 35 (machine down)
        self.assertAlmostEqual(breakdown.priority_score, 67.0, places=1)
        self.assertEqual(breakdown.priority_level, '1_urgent')

    def test_request_closed_directly(self):
        done = self.env['maintenance.stage'].search([('done', '=', True)], limit=1)
        untouched, running = self._order(), self._order()
        untouched.request_id.stage_id = done
        self.assertEqual(untouched.state, 'cancel')
        running.action_start()
        with self.assertRaises(UserError):
            running.request_id.stage_id = done

    def test_decommissioned(self):
        self.machine.lifecycle_state = 'decommissioned'
        with self.assertRaises(ValidationError):
            self._order()

    def test_hierarchy_loop(self):
        child = self.env['maintenance.equipment'].create({'name': 'Spindle', 'parent_id': self.machine.id})
        with self.assertRaises(UserError):
            self.machine.parent_id = child

    def test_form(self):
        with Form(self.env['industrial.work.order'].with_user(self.manager)) as form:
            form.title, form.equipment_id = 'From the screen', self.machine
        self.assertEqual(form.record.technician_id, self.technician)
        self.assertTrue(form.record.request_id)


@tagged('post_install', '-at_install')
class TestPlansAndAlerts(IndustrialCase):

    def _plan(self, **values):
        return self.env['industrial.maintenance.plan'].create({
            'name': 'Test plan', 'equipment_id': self.machine.id, 'interval_days': 30, 'lead_days': 2,
            'start_date': self.now.date() - timedelta(days=40),
            'task_ids': [fields.Command.create({'name': 'Grease', 'is_mandatory': False})],
            'part_ids': [fields.Command.create({'product_id': self.part.id})], **values})

    def test_calendar_plan(self):
        plan = self._plan()
        order = plan._generate_orders()
        self.assertEqual((len(order.task_ids), len(order.part_ids), order.order_type), (1, 1, 'preventive'))
        self.assertFalse(plan._generate_orders(), "only one open order per plan")
        with mute_logger('odoo.sql_db'), self.assertRaises(IntegrityError), self.cr.savepoint():
            self._order(plan_id=plan.id).flush_recordset()
        order.action_start()
        order.action_done()
        self.assertEqual(plan.next_date, fields.Date.today() + timedelta(days=30))
        self.assertFalse(plan._generate_orders())

    def test_run_hours_plan(self):
        plan = self._plan(trigger='run_hours', interval_hours=20)
        self._log(self.productive, self.now - timedelta(days=2), 15)
        self.assertFalse(plan._generate_orders())
        self._log(self.productive, self.now - timedelta(days=1), 6)
        plan.invalidate_recordset()
        self.assertAlmostEqual(plan.run_hours, 21)
        self.assertTrue(plan._generate_orders())

    def _point(self):
        return self.env['industrial.measurement.point'].create({
            'name': 'Vibration', 'code': 'T-VIB', 'equipment_id': self.machine.id, 'unit': 'mm/s',
            'warning_limit': 4.5, 'critical_limit': 7.1, 'range_max': 50})

    def _read(self, point, value, minutes_ago=0):
        return self.env['industrial.reading'].create({
            'point_id': point.id, 'value': value, 'date': fields.Datetime.now() - timedelta(minutes=minutes_ago)})

    def test_condition_alert_life(self):
        point = self._point()
        plan = self._plan(trigger='condition', point_id=point.id)
        self._read(point, 3.0, 50)
        Alert = self.env['oee.alert']
        domain = [('rule_key', '=', f'condition:{point.id}')]
        self.assertFalse(Alert.search(domain))
        self._read(point, 5.0, 40)
        self._read(point, 8.0, 30)
        alert = Alert.search(domain)
        self.assertEqual((len(alert), alert.severity, alert.value), (1, '1_critical', 8.0))
        self.assertEqual(plan.order_ids.order_type, 'condition')
        alert._resolve()
        self._read(point, 7.9, 20)
        self.assertEqual(len(Alert.search(domain)), 1, "a reading older than the resolution proves nothing new")
        point._evaluate()
        self.assertEqual(alert.state, 'done')
        self.env['industrial.reading'].create({
            'point_id': point.id, 'value': 9.0, 'date': fields.Datetime.now() + timedelta(minutes=1)})
        self.assertEqual(len(Alert.search(domain)), 2)

    def test_invalid_readings(self):
        point = self._point()
        for value, date in ((-5, self.now), (900, self.now), (2, self.now + timedelta(days=1))):
            with self.assertRaises(ValidationError):
                self.env['industrial.reading'].create({'point_id': point.id, 'value': value, 'date': date})
        self._read(point, 1.0, 5)
        with mute_logger('odoo.sql_db'), self.assertRaises(IntegrityError), self.cr.savepoint():
            date = self.env['industrial.reading'].search([('point_id', '=', point.id)]).date
            self.env['industrial.reading'].create({'point_id': point.id, 'value': 2, 'date': date})

    def test_overdue_rule(self):
        order = self._order(planned_start=self.now - timedelta(days=2), technician_id=self.technician.id)
        order.action_plan()
        self.assertTrue(order.is_overdue)
        self.assertIn(order, self.env['industrial.work.order'].search([('is_overdue', '=', True)]))
        service = self.env['industrial.alert.service']
        alert = service._rule_overdue_orders().filtered(lambda a: a.rule_key == f'overdue:{order.id}')
        self.assertEqual((alert.severity, alert.user_id), ('1_critical', self.technician))
        service._rule_overdue_orders()
        self.assertEqual(self.env['oee.alert'].search_count([('rule_key', '=', alert.rule_key)]), 1)
        order.action_start()
        service._rule_overdue_orders()
        self.assertEqual(alert.state, 'done')

    def test_spare_stock_rule(self):
        self.env['stock.warehouse.orderpoint'].create({
            'product_id': self.part.id, 'product_min_qty': 6, 'product_max_qty': 10})
        service = self.env['industrial.alert.service']
        key = f'spare_stock:{self.env.company.id}:{self.part.id}'
        alert = service._rule_spare_stock().filtered(lambda a: a.rule_key == key)
        self.assertEqual((alert.severity, alert.value, alert.category), ('2_warning', 5, 'inventory'))
        self._set_stock(0)
        self.part.invalidate_recordset()
        service._rule_spare_stock()
        self.assertEqual(alert.severity, '1_critical')
        self._set_stock(9)
        self.part.invalidate_recordset()
        service._rule_spare_stock()
        self.assertEqual(alert.state, 'done')

    def test_frequent_failures_rule(self):
        for days in (5, 3, 1):
            self._log(self.loss, self.now - timedelta(days=days), 1)
        service = self.env['industrial.alert.service']
        key = f'failure_rate:{self.workcenter.id}'
        alert = service._rule_frequent_failures().filtered(lambda a: a.rule_key == key)
        self.assertEqual(alert.value, 3)
        alert._resolve()
        self.assertFalse(service._rule_frequent_failures().filtered(lambda a: a.rule_key == key),
                         "the same failures must not raise the alert again")
        self.assertEqual(alert.state, 'done')

    def test_rule_isolation(self):
        service = self.env['industrial.alert.service']
        self.patch(type(service), '_rule_overdue_orders', lambda self: 1 / 0)
        self.env['stock.warehouse.orderpoint'].create({
            'product_id': self.part.id, 'product_min_qty': 6, 'product_max_qty': 10})
        with mute_logger('odoo.addons.industrial_oee.models.alert_service'):
            self.assertTrue(service._run_rules().filtered(lambda a: a.product_id == self.part))


@tagged('post_install', '-at_install')
class TestMaintenanceSecurity(IndustrialCase):

    def test_technician_scope(self):
        order = self._order(technician_id=self.technician.id)
        self.assertEqual(order.with_user(self.colleague).title, 'Test order')
        with self.assertRaises(AccessError):
            order.with_user(self.colleague).title = 'Taken'
        with self.assertRaises(AccessError):
            order.with_user(self.colleague).action_start()
        order.with_user(self.manager).technician_id = self.colleague
        order.with_user(self.colleague).action_start()
        self.assertEqual(order.state, 'in_progress')

    def test_viewer_changes_nothing(self):
        order = self._order().with_user(self.viewer)
        self.assertTrue(order.read(['title', 'maintenance_cost', 'parts_state']))
        for action in (lambda: order.write({'title': 'x'}), order.action_start, order.copy,
                       lambda: self.machine.with_user(self.viewer).write({'name': 'x'}),
                       lambda: self.env['industrial.breakdown.wizard'].with_user(self.viewer).create({})):
            with self.assertRaises(AccessError):
                action()

    def test_technician_cannot_forge_stock_figures(self):
        order = self._order(technician_id=self.technician.id,
                            part_ids=[fields.Command.create({'product_id': self.part.id})]).with_user(self.technician)
        with self.assertRaises(UserError):
            order.part_ids.write({'consumed': True})

    def test_roles_have_only_their_applications(self):
        self.assertFalse(self.technician.has_group('stock.group_stock_user'))
        self.assertFalse(self.manager.has_group('stock.group_stock_manager'))
        self.assertFalse(self.manager.has_group('mrp.group_mrp_manager'))
        self.assertFalse(self.storekeeper.has_group('maintenance.group_equipment_manager'))
        with self.assertRaises(AccessError):
            self.machine.with_user(self.storekeeper).write({'name': 'x'})

    def test_screens_open_for_each_role(self):
        order = self._report()
        for user in (self.viewer, self.operator, self.technician, self.manager, self.storekeeper):
            for record, view in ((order, 'industrial_eam.view_work_order_form'),
                                 (self.machine, 'maintenance.hr_equipment_view_form'),
                                 (self.part, 'industrial_eam.view_spare_part_form')):
                record = record.with_user(user)
                record.invalidate_recordset()
                arch = record.get_view(self.env.ref(view).id, 'form')
                names = [name for name in arch['models'][record._name]]
                record.read(names)
