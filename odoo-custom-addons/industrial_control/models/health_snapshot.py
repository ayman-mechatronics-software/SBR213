import json
import logging
from datetime import timedelta

from odoo import _, api, fields, models

from ..tools import stats
from .machine_history import FEATURES

_logger = logging.getLogger(__name__)
METHODS = [('trained', 'Trained Model'), ('weibull', 'Weibull Life Model'),
           ('exponential', 'Constant Failure Rate'), ('none', 'Not Enough Data')]


class IndustrialHealthSnapshot(models.Model):
    """Daily figures of each machine. Pages read them instead of analysing the logs again."""
    _name = 'industrial.health.snapshot'
    _description = 'Machine Health'
    _order = 'date desc, risk_score desc'

    date = fields.Date(required=True, index=True)
    workcenter_id = fields.Many2one('mrp.workcenter', required=True, ondelete='cascade', index=True)
    equipment_id = fields.Many2one('maintenance.equipment', ondelete='cascade')
    line_id = fields.Many2one(related='workcenter_id.line_id', store=True)
    company_id = fields.Many2one('res.company', required=True)
    failures = fields.Integer('Failures (90 days)')
    mtbf = fields.Float('MTBF (h)', digits=(16, 1))
    mttr = fields.Float('MTTR (h)', digits=(16, 2))
    age_hours = fields.Float('Run Hours Since Renewal', digits=(16, 1), help="Hours run since the last failure or preventive service.")
    life_model = fields.Selection(METHODS[1:], 'Life Model')
    beta = fields.Float('Weibull Shape', digits=(16, 2), help="Below 1: early failures. About 1: random. Above 1: wear-out.")
    eta = fields.Float('Weibull Scale (h)', digits=(16, 1))
    trend_z = fields.Float('Failure Trend (Laplace)', digits=(16, 2), help="Above 1.96 failures become more frequent, below -1.96 less frequent.")
    probability = fields.Float('Failure Probability (%)', digits=(16, 1), help="Probability of a breakdown on the next production day.")
    probability_method = fields.Selection(METHODS, 'Method')
    main_driver = fields.Char()
    condition_share = fields.Float('Condition (% of limit)', digits=(16, 0))
    anomaly = fields.Char('Abnormal Trend')
    days_to_limit = fields.Integer('Days to Critical Limit', help="Straight-line extrapolation, at the speed of the last five days, of a drift confirmed by the control chart or by the trend test over fourteen days. Zero when there is none.")
    oee = fields.Float('OEE 7 Days (%)', digits=(16, 1))
    oee_slope = fields.Float('OEE Slope (points/week)', digits=(16, 2), help="Shown when the trend of 28 days is significant.")
    risk_score = fields.Float('Risk', digits=(16, 0), help="Heuristic from 0 to 100: failure probability x criticality of the machine. It ranks the machines.")
    risk_level = fields.Selection(
        [('low', 'Low'), ('medium', 'Medium'), ('high', 'High')],
        help="The higher of two levels. Risk score: medium from 12, high from 30. Measured condition: medium when a value "
             "is beyond its warning limit or drifts abnormally, high beyond the critical limit, or beyond the warning limit "
             "with less than four days left before the critical one.")
    risk_basis = fields.Selection([('probability', 'Failure Probability'), ('condition', 'Measured Condition')], 'Level Set By')

    _sql_constraints = [('workcenter_date_unique', 'UNIQUE(workcenter_id, date)', 'One health record per machine and day.')]

    @api.depends('workcenter_id', 'date')
    def _compute_display_name(self):
        for snapshot in self:
            snapshot.display_name = f"{snapshot.workcenter_id.name} - {snapshot.date}"

    @api.model
    def _get_latest(self, workcenters=None):
        """Latest snapshot of each machine."""
        domain = [('company_id', '=', self.env.company.id), ('date', '>=', fields.Date.context_today(self) - timedelta(days=30))]
        if workcenters is not None:
            domain.append(('workcenter_id', 'in', workcenters.ids))
        latest = {}
        for snapshot in self.search(domain, order='date desc'):
            latest.setdefault(snapshot.workcenter_id, snapshot)
        return self.concat(*latest.values())

    @api.model
    def _refresh(self, histories=None, date=None):
        date = date or fields.Date.context_today(self)
        histories = histories or self.env['industrial.machine.history']._load(date_to=date)
        model = self.env['industrial.prediction.model'].search(
            [('company_id', '=', self.env.company.id), ('active_model', '=', True)], limit=1)
        parameters = json.loads(model.parameters) if model else None
        existing = {s.workcenter_id: s for s in self.search([('date', '=', date), ('company_id', '=', self.env.company.id)])}
        snapshots = self
        for workcenter, history in histories.items():
            values = self._analyse(workcenter, history, date, parameters)
            if workcenter in existing:
                existing[workcenter].write(values)
                snapshots |= existing[workcenter]
            else:
                snapshots |= self.create({**values, 'date': date, 'workcenter_id': workcenter.id, 'company_id': self.env.company.id})
        return snapshots

    @api.model
    def _analyse(self, workcenter, history, date, parameters):
        History = self.env['industrial.machine.history']
        equipment = History._get_equipment(workcenter)
        life = History._get_life(history)
        figures = workcenter._get_reliability(date)
        start = date - timedelta(days=89)
        runs = [item['run'] for day, item in sorted(history['days'].items()) if item['run']][-14:]
        horizon = sum(runs) / len(runs) if runs else 0.0
        method, driver, probability = life['model'], False, 0.0
        if parameters and history['days']:
            features = History._get_features(history, date)
            probability, method = stats.logistic_predict(parameters, features), 'trained'
            contributions = stats.logistic_contributions(parameters, features)
            strongest = max(range(len(FEATURES)), key=lambda k: contributions[k])
            if contributions[strongest] > 0.2:
                driver = self.env['industrial.prediction.model']._feature_labels()[FEATURES[strongest]]
        elif life['model'] != 'none' and horizon:
            probability = stats.failure_probability(history['age'], horizon, life['beta'], life['eta'])
            driver = _("%(age).0f h run for a mean life of %(mean).0f h", age=history['age'],
                       mean=stats.weibull_mean(life['beta'], life['eta']))
        recent = [f for f in history['failures'] if f[2].date() >= start]
        # Operating hours are the time scale of the trend test, from the start of the window.
        origin = history['uptime'] - sum(item['run'] for day, item in history['days'].items() if day >= start)
        condition = self._analyse_condition(equipment, date)
        totals = workcenter._get_oee_totals(date - timedelta(days=6), date)
        daily = [100.0 * (valuable or 0.0) / loading for _day, loading, valuable in self.env['oee.record'].sudo()._read_group([
            ('workcenter_id', '=', workcenter.id), ('date', '>', date - timedelta(days=28)), ('date', '<=', date)],
            ['date:day'], ['loading_time:sum', 'valuable_time:sum'], order='date:day') if loading]
        z, slope = stats.mann_kendall(daily)
        score = 100.0 * probability * equipment.criticality_score / 5.0
        # The life models know the hours run, not the state of the machine: a measured
        # degradation must raise the level even when the machine is statistically young.
        states = set(equipment.point_ids.mapped('state'))
        by_score = 2 if score >= 30 else 1 if score >= 12 else 0
        by_condition = 2 if 'critical' in states or ('warning' in states and 0 < condition['days_to_limit'] < 4) \
            else 1 if 'warning' in states or condition['anomaly'] else 0
        if by_condition > by_score:
            driver = condition['anomaly'] or _("measured value beyond its limit")
        return {
            'equipment_id': equipment.id, 'failures': figures['failures'], 'mtbf': figures['mtbf'], 'mttr': figures['mttr'],
            'age_hours': history['age'], 'life_model': life['model'], 'beta': life['beta'], 'eta': life['eta'],
            'trend_z': stats.laplace_trend([f[0] - origin for f in recent], history['uptime'] - origin),
            'probability': 100.0 * probability, 'probability_method': method, 'main_driver': driver,
            **condition, 'oee': totals['oee'], 'oee_slope': 7 * slope if abs(z) > 1.96 else 0.0,
            'risk_score': score, 'risk_level': ('low', 'medium', 'high')[max(by_score, by_condition)],
            'risk_basis': 'condition' if by_condition > by_score else 'probability'}

    @api.model
    def _analyse_condition(self, equipment, date):
        """EWMA control chart and significant trend of each measurement point."""
        result = {'condition_share': 0.0, 'anomaly': False, 'days_to_limit': 0}
        Reading = self.env['industrial.reading'].sudo().with_context(tz='UTC')
        for point in equipment.point_ids:
            daily = [value for _day, value in Reading._read_group([
                ('point_id', '=', point.id), ('date', '>', date - timedelta(days=90)), ('date', '<', date + timedelta(days=1))],
                ['date:day'], ['value:avg'], order='date:day')]
            if not daily or not point.critical_limit:
                continue
            last = sum(daily[-2:]) / len(daily[-2:])
            sign = 1 if point.direction == 'max' else -1
            share = 100.0 * (last / point.critical_limit if sign > 0 else point.critical_limit / last if last else 0.0)
            result['condition_share'] = max(result['condition_share'], share)
            chart = stats.ewma_anomaly(daily)
            drifting = bool(chart and chart['signal'] and sign * chart['z'] > 0)
            if drifting:
                result['anomaly'] = _("%(point)s: %(level).2f %(unit)s against %(mean).2f normally", point=point.name,
                                      level=chart['level'], unit=point.unit, mean=chart['mean'])
            z, _slope = stats.mann_kendall(daily[-14:])
            # The trend test needs about a week of drift; the control chart sees a fast one earlier.
            if (sign * z > 1.96 or drifting) and sign * (point.critical_limit - daily[-1]) > 0:
                # The healthy days before the drift would hide its present speed.
                slope = stats.theil_sen(daily[-5:])
                days = max(int((point.critical_limit - daily[-1]) / slope), 1) if sign * slope > 0 else 0
                if 0 < days <= 60:
                    result['days_to_limit'] = min(days, result['days_to_limit'] or days)
        return result

    @api.model
    def _cron_refresh(self):
        for company in self.env['res.company'].search([]):
            service = self.with_company(company).with_context(allowed_company_ids=company.ids)
            try:
                with self.env.cr.savepoint():
                    histories = service.env['industrial.machine.history']._load()
                    service._refresh(histories)
                    service.env['industrial.recommendation']._generate(histories)
            except Exception:
                _logger.exception("Machine health of %s could not be refreshed", company.name)


class OeeAlert(models.Model):
    _inherit = 'oee.alert'

    alert_type = fields.Selection(selection_add=[('trend', 'Abnormal Trend')], ondelete={'trend': 'cascade'})


class IndustrialAlertService(models.AbstractModel):
    _inherit = 'industrial.alert.service'

    @api.model
    def _get_rules(self):
        return super()._get_rules() + ['_rule_abnormal_trend']

    @api.model
    def _rule_abnormal_trend(self):
        """Drift of a measured condition or falling OEE, before any limit is crossed."""
        Alert = self.env['oee.alert']
        alerts, keys = Alert, set()
        for snapshot in self.env['industrial.health.snapshot']._get_latest():
            falling = snapshot.oee_slope <= -2.0
            if not snapshot.anomaly and not falling:
                continue
            key = f'trend:{snapshot.workcenter_id.id}'
            keys.add(key)
            facts = [snapshot.anomaly] if snapshot.anomaly else []
            if falling:
                facts.append(_("OEE falling by %.1f points per week", -snapshot.oee_slope))
            resolved = Alert.search([('rule_key', '=', key), ('state', '=', 'done')], order='resolved_at desc', limit=1)
            if resolved.resolved_date and (snapshot.date - resolved.resolved_date).days < 7:
                continue  # the smoothed figures need a week to show the effect of a correction
            alerts |= Alert._raise_event(key, {
                'alert_type': 'trend', 'severity': '2_warning', 'workcenter_id': snapshot.workcenter_id.id,
                'equipment_id': snapshot.equipment_id.id, 'title': _("Abnormal trend on %s", snapshot.workcenter_id.name),
                'recommendation': ". ".join(facts) + ". " + _("Inspect the machine while it still runs.")})
        self._clear_others('trend', keys, _("The trend is no longer abnormal."))
        return alerts
