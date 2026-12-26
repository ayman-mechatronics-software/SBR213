from collections import defaultdict
from datetime import timedelta

import pytz

from odoo import api, fields, models

from ..tools import stats

FEATURES = ('age', 'failures_14d', 'condition', 'condition_change', 'speed_loss')


class IndustrialMachineHistory(models.AbstractModel):
    """Reads the source records once and prepares the series used by every analysis."""
    _name = 'industrial.machine.history'
    _description = 'Machine History Reader'

    @api.model
    def _get_machines(self):
        """Work centers with an equipment, of the current company."""
        return self.env['mrp.workcenter'].sudo().search([
            ('equipment_ids', '!=', False), ('company_id', 'in', (False, self.env.company.id))])

    @api.model
    def _get_equipment(self, workcenter):
        machines = workcenter.equipment_ids.filtered(lambda e: e.lifecycle_state != 'decommissioned')
        return (machines.filtered(lambda e: not e.parent_id) or machines)[:1]

    @api.model
    def _load(self, days=365, date_to=None):
        """{workcenter: history} for the days up to date_to included.

        history = {'days': {date: {...}}, 'times', 'events': life intervals in run
        hours, 'age': hours since the last renewal, 'failures': [(position in run
        hours, repair hours, start, stop reason)], 'uptime'}
        """
        workcenters = self._get_machines()
        date_to = date_to or fields.Date.context_today(self)
        date_from = date_to - timedelta(days=days - 1)
        logs = self.env['mrp.workcenter.productivity'].sudo().search_read([
            ('workcenter_id', 'in', workcenters.ids), ('date_end', '!=', False),
            ('date_start', '>=', fields.Datetime.to_datetime(date_from) - timedelta(days=1)),
            ('date_start', '<', fields.Datetime.to_datetime(date_to) + timedelta(days=2)),
        ], ['workcenter_id', 'loss_id', 'loss_type', 'date_start', 'duration'], order='date_start, id', load=False)
        breakdown_reasons = set(self.env['mrp.workcenter.productivity.loss'].sudo().search([('is_breakdown', '=', True)]).ids)
        by_workcenter = defaultdict(list)
        for log in logs:
            by_workcenter[log['workcenter_id']].append(log)
        services = defaultdict(list)
        for order in self.env['industrial.work.order'].sudo().search([
                ('workcenter_id', 'in', workcenters.ids), ('state', '=', 'done'), ('order_type', '!=', 'corrective'),
                ('finished_at', '!=', False)], order='finished_at'):
            services[order.workcenter_id.id].append(order.finished_at)
        condition = self._load_condition(workcenters, date_from, date_to)
        speed = defaultdict(dict)
        for workcenter, day, ideal, run in self.env['oee.record'].sudo()._read_group([
                ('workcenter_id', 'in', workcenters.ids), ('date', '>=', date_from), ('date', '<=', date_to)],
                ['workcenter_id', 'date:day'], ['ideal_time:sum', 'run_time:sum']):
            speed[workcenter.id][day] = 1 - ideal / run if run else 0.0
        return {workcenter: self._build(
            by_workcenter[workcenter.id], services[workcenter.id], breakdown_reasons, workcenter._get_plant_tz(),
            date_from, date_to, condition[workcenter.id], speed[workcenter.id]) for workcenter in workcenters}

    @api.model
    def _load_condition(self, workcenters, date_from, date_to):
        """Daily mean of the worst measurement point, as a share of its critical limit."""
        result = defaultdict(dict)
        points = self.env['industrial.measurement.point'].sudo().search([
            ('equipment_id.workcenter_id', 'in', workcenters.ids)])
        for point, day, value in self.env['industrial.reading'].sudo().with_context(tz='UTC')._read_group([
                ('point_id', 'in', points.ids), ('date', '>=', date_from), ('date', '<', date_to + timedelta(days=1))],
                ['point_id', 'date:day'], ['value:avg']):
            limit = point.critical_limit
            share = (value / limit if point.direction == 'max' else limit / value) if limit and value else 0.0
            days = result[point.equipment_id.workcenter_id.id]
            days[day.date()] = max(days.get(day.date(), 0.0), share)
        return result

    @api.model
    def _build(self, logs, services, breakdown_reasons, timezone, date_from, date_to, condition, speed):
        days = defaultdict(lambda: {'run': 0.0, 'failures': 0, 'age': 0.0, 'since_service': 0.0})
        times, events, failures = [], [], []
        age = since_service = position = 0.0
        services = list(services)
        for log in logs:
            day = pytz.utc.localize(log['date_start']).astimezone(timezone).date()
            if not date_from <= day <= date_to:
                continue
            while services and services[0] <= log['date_start']:
                # A preventive action renews the machine: the interval is censored.
                if services.pop(0) and age > 0:
                    times.append(age)
                    events.append(False)
                age = since_service = 0.0
            item = days[day]
            if log['loss_type'] in ('productive', 'performance'):
                hours = log['duration'] / 60.0
                age, since_service, position = age + hours, since_service + hours, position + hours
                item['run'] += hours
            elif log['loss_id'] in breakdown_reasons:
                failures.append((position, log['duration'] / 60.0, log['date_start'], log['loss_id']))
                item['failures'] += 1
                if age > 0:
                    times.append(age)
                    events.append(True)
                age = 0.0
            item['age'], item['since_service'] = age, since_service
        if services and services[-1].date() <= date_to:
            if age > 0:
                times.append(age)
                events.append(False)
            age = since_service = 0.0
        return {'days': dict(days), 'times': times, 'events': events, 'age': age, 'since_service': since_service,
                'failures': failures, 'uptime': position, 'condition': condition, 'speed': speed}

    # -- prediction dataset ------------------------------------------------
    @api.model
    def _get_features(self, history, day):
        """Features known at the end of `day`. Nothing later is read (no leakage)."""
        days = history['days']
        window = [day - timedelta(days=offset) for offset in range(14)]
        condition = [history['condition'][d] for d in window if d in history['condition']]
        earlier = condition[1:8]
        speed = [history['speed'][d] for d in window[:3] if d in history['speed']]
        level = condition[0] if condition else 0.0
        last = next((days[d] for d in window if d in days), None)
        return [
            last['age'] if last else 0.0,
            float(sum(days[d]['failures'] for d in window if d in days)),
            level,
            level - sum(earlier) / len(earlier) if earlier else 0.0,
            sum(speed) / len(speed) if speed else 0.0,
        ]

    @api.model
    def _get_dataset(self, histories):
        """One row per machine and production day d: features at the end of d, label = failure on the next production day."""
        rows = []
        for workcenter, history in histories.items():
            active = sorted(day for day, item in history['days'].items() if item['run'] or item['failures'])
            for day, following in zip(active[14:], active[15:]):
                rows.append({
                    'date': following, 'known': day, 'workcenter': workcenter.id, 'age': history['days'][day]['age'],
                    'run': history['days'][day]['run'], 'features': self._get_features(history, day),
                    'label': history['days'][following]['failures'] > 0})
        rows.sort(key=lambda row: (row['date'], row['workcenter']))
        return rows

    @api.model
    def _get_life(self, history):
        """Life model of one machine: Weibull only when it predicts better than a constant rate."""
        # The interval still running is information too: the machine survived so far.
        running = [history['age']] if history['age'] > 0 else []
        times, events = history['times'] + running, history['events'] + [False] * len(running)
        failures = sum(events)
        mean = stats.exponential_fit(times, events)
        if failures < 2 or not mean:
            return {'model': 'none', 'beta': 0.0, 'eta': 0.0}
        fit = stats.weibull_fit(times, events) if failures >= 5 else None
        scores = stats.compare_life_models(history['times'], history['events'])
        if fit and scores and scores['weibull'] > scores['exponential']:
            return {'model': 'weibull', 'beta': fit[0], 'eta': fit[1], 'scores': scores}
        return {'model': 'exponential', 'beta': 1.0, 'eta': mean, 'scores': scores}
