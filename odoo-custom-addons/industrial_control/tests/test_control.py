import random
from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

from odoo.addons.industrial_eam.tests.common import IndustrialCase


@tagged('post_install', '-at_install')
class TestControlCenter(IndustrialCase):

    def _history(self, days=90, drift=True, seed=3, machine=None):
        """10 run hours a day. With drift, a degradation starts at random and shows in the condition before the failure."""
        machine = machine or self.machine
        workcenter = machine.workcenter_id
        generator = random.Random(seed)
        point = self.env['industrial.measurement.point'].create({
            'name': 'Vibration', 'code': f'T-VIB-{machine.id}', 'equipment_id': machine.id, 'unit': 'mm/s',
            'warning_limit': 6, 'critical_limit': 8, 'range_max': 50})
        midnight = self.now.replace(hour=0, minute=0)
        logs, readings, wear = [], [], 0
        for offset in range(days, 0, -1):
            start = midnight - timedelta(days=offset) + timedelta(hours=6)
            broken = generator.random() < (0.3 * wear if drift else 0.2)
            base = {'workcenter_id': workcenter.id, 'company_id': self.env.company.id}
            logs.append({**base, 'loss_id': self.productive.id, 'date_start': start, 'date_end': start + timedelta(hours=10)})
            if broken:
                logs.append({**base, 'loss_id': self.loss.id, 'date_start': start + timedelta(hours=10), 'date_end': start + timedelta(hours=12)})
            if broken:
                wear = 0
            elif drift and (wear or generator.random() < 0.15):
                wear += 1
            readings.append({'point_id': point.id, 'date': start + timedelta(hours=14),
                             'value': 2 + 1.2 * wear + generator.gauss(0, 0.2)})
        self.env['mrp.workcenter.productivity'].create(logs)
        self.env['industrial.reading'].with_context(skip_evaluation=True).create(readings)

    def _load(self, workcenters=None):
        histories = self.env['industrial.machine.history']._load()
        return {workcenter: histories[workcenter] for workcenter in workcenters or self.workcenter}

    def _fleet(self, drift, seed=3):
        """Four machines over 300 days: one machine alone fails too rarely to prove a gain."""
        machines = self.machine
        for index in range(3):
            workcenter = self.workcenter.copy({'name': f'Test Press {index}', 'code': f'T-PR{index}'})
            machines |= self.machine.copy({'asset_code': f'T-10{index}', 'workcenter_id': workcenter.id})
        for index, machine in enumerate(machines):
            self._history(days=300, drift=drift, seed=10 * seed + index, machine=machine)
        return self._load(machines.workcenter_id)

    def test_history_matches_records(self):
        self._log(self.productive, self.now - timedelta(days=5), 6)
        self._log(self.loss, self.now - timedelta(days=5) + timedelta(hours=6), 2)
        self._log(self.productive, self.now - timedelta(days=3), 4)
        order = self._order()
        order._start(self.now - timedelta(days=2))
        order._finish(self.now - timedelta(days=2) + timedelta(hours=1))
        self._log(self.productive, self.now - timedelta(days=1), 5)
        history = self._load()[self.workcenter]
        self.assertEqual((history['times'], history['events']), ([6.0, 4.0], [True, False]), "a service censors the interval")
        self.assertEqual((history['age'], history['uptime'], len(history['failures'])), (5.0, 15.0, 1))

    def test_no_leakage(self):
        """Changing the future must not change the features of a day."""
        self._history(days=40)
        History = self.env['industrial.machine.history']
        day = self.now.date() - timedelta(days=10)
        before = History._get_features(self._load()[self.workcenter], day)
        future = [('date_start', '>=', fields.Datetime.to_datetime(day + timedelta(days=1))), ('workcenter_id', '=', self.workcenter.id)]
        self.env['mrp.workcenter.productivity'].search(future).unlink()
        self.env['industrial.reading'].search([('date', '>=', day + timedelta(days=1)), ('equipment_id', '=', self.machine.id)]).unlink()
        self.assertEqual(before, History._get_features(self._load()[self.workcenter], day))

    def test_training_report(self):
        histories = self._fleet(drift=True)
        model = self.env['industrial.prediction.model']._train(histories)
        self.assertEqual(len(model.score_ids), 3)
        self.assertGreater(model.train_failures, 25)
        self.assertTrue(model.active_model, model.decision)
        scores = {score.name: score for score in model.score_ids}
        self.assertGreater(scores['Trained model (logistic regression)'].auc, 0.7)
        snapshots = self.env['industrial.health.snapshot']._refresh(histories)
        self.assertEqual(set(snapshots.mapped('probability_method')), {'trained'})

    def test_model_refused_on_random_failures(self):
        """Failures drawn at random hold no pattern: the trained model must not be used."""
        histories = self._fleet(drift=False)
        model = self.env['industrial.prediction.model']._train(histories)
        self.assertGreater(model.train_failures, 25, "the refusal must not come from a lack of data")
        self.assertFalse(model.active_model)
        self.assertIn('not used', model.decision)
        snapshots = self.env['industrial.health.snapshot']._refresh(histories)
        self.assertFalse(set(snapshots.mapped('probability_method')) - {'exponential', 'weibull'})

    def test_too_little_data(self):
        with self.assertRaises(UserError):
            self.env['industrial.prediction.model']._train(self._load())
        snapshot = self.env['industrial.health.snapshot']._refresh(self._load())
        self.assertEqual((snapshot.probability_method, snapshot.probability, snapshot.risk_score), ('none', 0, 0))

    def test_measured_degradation_raises_the_risk(self):
        """Without any failure on record, the condition alone must raise the level and the recommendation."""
        point = self.env['industrial.measurement.point'].create({
            'name': 'Vibration', 'code': 'T-VIB', 'equipment_id': self.machine.id, 'unit': 'mm/s',
            'warning_limit': 6, 'critical_limit': 8, 'range_max': 50})
        noise = random.Random(1)
        values = [3 + noise.gauss(0, 0.1) for _day in range(25)] + [3.9, 4.8, 5.6, 6.6]
        Reading = self.env['industrial.reading'].with_context(skip_evaluation=True)
        Reading.create([{'point_id': point.id, 'value': value, 'date': self.now - timedelta(days=len(values) - index)}
                        for index, value in enumerate(values[:25])])
        Snapshot = self.env['industrial.health.snapshot']
        snapshot = Snapshot._refresh(self._load())
        self.assertEqual((snapshot.risk_level, snapshot.days_to_limit), ('low', 0))
        Reading.create([{'point_id': point.id, 'value': value, 'date': self.now - timedelta(days=4 - index)}
                        for index, value in enumerate(values[25:])])
        snapshot = Snapshot._refresh(self._load())
        self.assertEqual((snapshot.risk_level, snapshot.risk_basis, snapshot.risk_score), ('high', 'condition', 0))
        self.assertIn(snapshot.days_to_limit, (1, 2))
        self.env['industrial.recommendation']._generate(self._load())
        advice = self.env['industrial.recommendation'].search([('equipment_id', '=', self.machine.id), ('kind', '=', 'prevent')])
        self.assertEqual((len(advice), advice.basis), (1, 'rule'))

    def test_snapshot_is_unique_per_day(self):
        Snapshot = self.env['industrial.health.snapshot']
        first = Snapshot._refresh(self._load())
        self.assertEqual(first, Snapshot._refresh(self._load()))

    def _recurring(self):
        for index in range(3):
            order = self._report(start=self.now - timedelta(hours=20 - 5 * index))
            order._start(self.now - timedelta(hours=19 - 5 * index))
            self._diagnose(order)
            order._finish(self.now - timedelta(hours=18 - 5 * index))

    def test_recommendation_life(self):
        self._recurring()
        Recommendation = self.env['industrial.recommendation']
        domain = [('rule_key', '=', f'root_cause:{self.machine.id}:{self.mode.id}')]
        Recommendation._generate(self._load())
        record = Recommendation.search(domain)
        self.assertEqual(record.kind, 'root_cause')
        # 3 stops of 2 h at 60 per hour, 3 repairs of 1 h at 30: (90 + 360) / 2 per month
        self.assertAlmostEqual(record.gain, 225, delta=2)
        for field in ('evidence', 'reason', 'action', 'impact'):
            self.assertTrue(record[field])
        Recommendation._generate(self._load())
        self.assertEqual(Recommendation.search_count(domain), 1)
        with self.assertRaises(AccessError):
            record.with_user(self.technician).action_accept()
        record = record.with_user(self.manager)
        record.action_accept()
        self.assertEqual((record.state, record.work_order_id.equipment_id), ('accepted', self.machine))
        Recommendation._generate(self._load())
        self.assertEqual(Recommendation.search_count(domain), 1, "a decided recommendation is not proposed again")
        with self.assertRaises(UserError):
            record.action_accept()

    def test_recommendation_dismiss_and_expire(self):
        self._recurring()
        Recommendation = self.env['industrial.recommendation']
        Recommendation._generate(self._load())
        record = Recommendation.search([('rule_key', '=', f'root_cause:{self.machine.id}:{self.mode.id}')]).with_user(self.manager)
        with self.assertRaises(UserError):
            record.action_dismiss()
        self.env['industrial.work.order'].search([('failure_mode_id', '=', self.mode.id)]).write({'failure_mode_id': False})
        Recommendation._generate(self._load())
        self.assertEqual(record.state, 'expired')

    def test_figures_match_source_records(self):
        self._recurring()
        data = self.env['industrial.control.center'].with_user(self.viewer).get_data('maintenance', 30, self.line.id)
        self.assertEqual(data['kpis']['failures'], 3)
        self.assertAlmostEqual(data['kpis']['mttr'], 2.0, delta=0.01)
        self.assertAlmostEqual(data['kpis']['cost_maintenance'], 90.0, delta=0.5)
        self.assertAlmostEqual(data['kpis']['cost_downtime'], 360.0, delta=1)
        self.assertEqual(data['failure_pareto'][0], {'name': 'Test bearing', 'minutes': 3, 'share': 100.0, 'cumulated': 100.0})

    def test_every_section_for_a_viewer(self):
        Center = self.env['industrial.control.center']
        for section in ('overview', 'machines', 'maintenance', 'production', 'intelligence'):
            for line in (False, self.line.id):
                self.assertEqual(Center.with_user(self.viewer).get_data(section, 30, line)['section'], section)
        outsider = self.env['res.users'].create({'name': 'Out', 'login': 'test_outsider', 'groups_id': [
            fields.Command.set(self.env.ref('base.group_user').ids)]})
        with self.assertRaises(AccessError):
            Center.with_user(outsider).get_data()
        with self.assertRaises(AccessError):
            Center.with_user(self.viewer).get_data('unlink')

    def test_only_managers_train(self):
        with self.assertRaises(UserError):
            self.env['industrial.prediction.model'].with_user(self.technician).action_train()

    def test_timeline_matches_time_logs(self):
        self._log(self.productive, self.now - timedelta(hours=10), 4)
        self._log(self.loss, self.now - timedelta(hours=6), 3)
        self._log(self.productive, self.now - timedelta(hours=30), 5)  # finished before the window
        data = self.env['industrial.control.center'].with_user(self.viewer).get_machine(self.machine.id)
        self.assertEqual([item['kind'] for item in data['timeline']], ['running', 'down'])
        self.assertAlmostEqual(data['timeline'][0]['width'], 100 * 4 / 24, delta=0.2)
        self.assertAlmostEqual(data['timeline'][1]['left'], 100 * 18 / 24, delta=0.2)

    def test_machine_page(self):
        self._recurring()
        Center = self.env['industrial.control.center']
        data = Center.with_user(self.viewer).get_machine(self.machine.id, 30)
        overview = Center.with_user(self.viewer).get_data('machines', 30, self.line.id)['machines']
        self.assertEqual(data['machine'], next(row for row in overview if row['id'] == self.machine.id))
        self.assertEqual(sum(order['state'] == 'done' for order in data['orders']), 3)
        self.assertFalse(data['can_report'], "a management viewer reads, and reports nothing")
        self.assertTrue(Center.with_user(self.technician).get_machine(self.machine.id)['can_report'])
        outsider = self.env['res.users'].create({'name': 'Out', 'login': 'test_outsider_2', 'groups_id': [
            fields.Command.set(self.env.ref('base.group_user').ids)]})
        with self.assertRaises(AccessError):
            Center.with_user(outsider).get_machine(self.machine.id)
        other = self.env['res.company'].create({'name': 'Other company'})
        hidden = self.env['maintenance.equipment'].create({'name': 'Hidden', 'company_id': other.id})
        for machine in (hidden.id, 0):
            with self.assertRaises(UserError):
                Center.with_user(self.viewer).get_machine(machine)
