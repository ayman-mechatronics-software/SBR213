from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import new_test_user, tagged

from odoo.addons.industrial_eam.tests.common import IndustrialCase


@tagged('post_install', '-at_install')
class TestTwin(IndustrialCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.gateway = new_test_user(cls.env, 'test_gateway', groups='industrial_twin.group_gateway')
        cls.point = cls.env['industrial.measurement.point'].create({
            'name': 'Vibration', 'code': 'T-VIB', 'equipment_id': cls.machine.id, 'unit': 'mm/s',
            'warning_limit': 4.5, 'critical_limit': 7.1, 'range_max': 50})

    def _push(self, readings, user=None, **kwargs):
        return self.env['industrial.gateway'].with_user(user or self.gateway).push_readings(readings, **kwargs)

    def test_push(self):
        date = fields.Datetime.to_string(self.now)
        batch = [{'code': 'T-VIB', 'value': 8.0, 'date': date}, {'code': 'NOPE', 'value': 1}, {'code': 'T-VIB', 'value': 'abc'},
                 {'code': 'T-VIB', 'value': 9999}, {'code': 'T-VIB'}, 'text', {'code': 'T-VIB', 'value': 1, 'date': 'yesterday'},
                 {'code': 'T-VIB', 'value': 3, 'date': fields.Datetime.to_string(self.now + timedelta(days=2))}]
        result = self._push(batch, source='simulation')
        self.assertEqual((result['accepted'], result['duplicates'], len(result['rejected'])), (1, 0, 7))
        self.assertEqual(self._push(batch[:1])['duplicates'], 1, "a gateway may send the same reading twice")
        reading = self.env['industrial.reading'].search([('point_id', '=', self.point.id)])
        self.assertEqual((len(reading), reading.source, reading.value), (1, 'simulation', 8.0))
        alert = self.env['oee.alert'].search([('rule_key', '=', f'condition:{self.point.id}')])
        self.assertEqual(alert.severity, '1_critical')
        self.assertIn('simulated', alert.recommendation)

    def test_security(self):
        for user in (self.technician, self.viewer):
            with self.assertRaises(AccessError):
                self._push([], user=user)
        for model in ('industrial.reading', 'industrial.work.order', 'oee.record'):
            with self.assertRaises(AccessError):
                self.env[model].with_user(self.gateway).search([])
        with self.assertRaises(AccessError):
            self.env['industrial.twin'].with_user(self.gateway).get_state()
        with self.assertRaises(UserError):
            self._push([], source='manual')
        with self.assertRaises(UserError):
            self._push([{}] * 501)

    def _machine(self):
        state = self.env['industrial.twin'].with_user(self.viewer).get_state()
        return next(m for line in state['lines'] for m in line['machines'] if m['id'] == self.machine.id)

    def test_states(self):
        self.assertEqual(self._machine()['state'], 'idle')
        order = self._report(start=self.now - timedelta(minutes=20))
        row = self._machine()
        self.assertEqual((row['state'], row['order']['id'], row['line']), ('down', order.id, 'Test Line'))
        self.assertAlmostEqual(row['stop_minutes'], 20, delta=2)
        order.action_start()
        self.assertEqual(self._machine()['state'], 'maintenance')
