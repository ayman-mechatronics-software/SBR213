from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError

from ..tools import stats
from odoo.addons.industrial_oee.tools import oee_math

SECTIONS = ('overview', 'machines', 'maintenance', 'production', 'intelligence')


class IndustrialControlCenter(models.AbstractModel):
    """Data of the control center. Every figure is read from stored business records."""
    _name = 'industrial.control.center'
    _description = 'Control Center'

    @api.model
    def get_data(self, section='overview', days=30, line_id=False):
        """One section of the control center, limited to the current company.

        sudo: management viewers have no right on manufacturing or stock. The role
        is checked first and only aggregated figures of the company are returned.
        """
        if not self.env.user.has_group('industrial_oee.group_industrial_viewer'):
            raise AccessError(_("The control center needs an SBR213 role."))
        if section not in SECTIONS:
            raise AccessError(_("Unknown section."))
        service = self.sudo().with_context(allowed_company_ids=self.env.company.ids)
        days = min(max(int(days), 7), 365)
        date_to = fields.Date.context_today(self)
        scope = {
            'days': days, 'date_to': date_to, 'date_from': date_to - timedelta(days=days - 1), 'line_id': line_id,
            'start': fields.Datetime.to_datetime(date_to - timedelta(days=days - 1)),
            'workcenters': service.env['mrp.workcenter'].search([
                ('company_id', 'in', (False, self.env.company.id))] + ([('line_id', '=', line_id)] if line_id else []))}
        lines = service.env['industrial.line'].search([('company_id', 'in', (False, self.env.company.id))])
        return {
            'section': section, 'days': days, 'line_id': line_id,
            'lines': [{'id': line.id, 'name': line.name} for line in lines],
            'currency': self.env.company.currency_id.symbol,
            'demo': bool(service.env['ir.config_parameter'].get_param('industrial.demonstration_data')),
            'can_decide': self.env.user.has_group('industrial_eam.group_maintenance_manager'),
            'updated': fields.Datetime.to_string(fields.Datetime.context_timestamp(self, fields.Datetime.now()))[:16],
            **getattr(service, f'_get_{section}')(scope),
        }

    # -- shared figures ----------------------------------------------------
    @api.model
    def _order_domain(self, scope, *extra):
        domain = [('company_id', '=', self.env.company.id), *extra]
        return domain + [('line_id', '=', scope['line_id'])] if scope['line_id'] else domain

    @api.model
    def _oee(self, scope, date_from=None, date_to=None, groupby=()):
        rows = self.env['oee.record']._read_group([
            ('workcenter_id', 'in', scope['workcenters'].ids), ('date', '>=', date_from or scope['date_from']),
            ('date', '<=', date_to or scope['date_to'])], list(groupby), [
            'loading_time:sum', 'run_time:sum', 'ideal_time:sum', 'valuable_time:sum', 'produced_qty:sum', 'good_qty:sum', 'target_qty:sum'])
        result = []
        for row in rows:
            keys, values = row[:len(groupby)], [value or 0.0 for value in row[len(groupby):]]
            result.append((keys, {**oee_math.ratios(*values[:4]), 'loading': values[0], 'produced': values[4], 'good': values[5],
                                  'target': values[6], 'reject': 100 * (values[4] - values[5]) / values[4] if values[4] else 0.0}))
        return result

    @api.model
    def _trend(self, scope):
        step = 'date:day' if scope['days'] <= 31 else 'date:week'
        return [{'date': fields.Date.to_string(day), **{key: round(value, 2) for key, value in values.items()}}
                for (day,), values in self._oee(scope, groupby=[step])]

    @api.model
    def _costs(self, scope):
        return dict(zip(('maintenance', 'downtime', 'hours'), (value or 0.0 for value in self.env['industrial.work.order']._read_group(
            self._order_domain(scope, ('state', '=', 'done'), ('finished_at', '>=', scope['start'])), [],
            ['maintenance_cost:sum', 'downtime_cost:sum', 'downtime_hours:sum'])[0])))

    @api.model
    def _compliance(self, scope):
        """Share of preventive orders due in the period that were finished by the end of the planned day."""
        orders = self.env['industrial.work.order'].search(self._order_domain(
            scope, ('order_type', '!=', 'corrective'), ('state', '!=', 'cancel'),
            ('planned_stop', '>=', scope['start']), ('planned_stop', '<=', fields.Datetime.now())))
        kept = orders.filtered(lambda o: o.state == 'done' and o.finished_at <= o.planned_stop + timedelta(days=1))
        return 100.0 * len(kept) / len(orders) if orders else False

    @api.model
    def _machines(self, scope):
        machines = scope['workcenters'].equipment_ids.filtered(lambda e: not e.parent_id and e.lifecycle_state != 'decommissioned')
        snapshots = {s.equipment_id: s for s in self.env['industrial.health.snapshot']._get_latest(scope['workcenters'])}
        oee = {keys[0]: values for keys, values in self._oee(scope, groupby=['workcenter_id'])}
        running = {w.workcenter_id: w for w in self.env['mrp.workorder'].search([
            ('workcenter_id', 'in', scope['workcenters'].ids), ('state', '=', 'progress')])}
        states = dict(self.env['maintenance.equipment']._fields['operational_state']._description_selection(self.env))
        rows = []
        for machine in machines.sorted(lambda m: (m.line_id.sequence, m.asset_code or m.name)):
            snapshot, values = snapshots.get(machine), oee.get(machine.workcenter_id, {})
            workorder = running.get(machine.workcenter_id)
            rows.append({
                'id': machine.id, 'name': machine.name, 'code': machine.asset_code or '', 'line': machine.line_id.name or '',
                'workcenter_id': machine.workcenter_id.id, 'state': machine.operational_state, 'state_label': states[machine.operational_state],
                'criticality': (machine.criticality or '').upper(), 'oee': values.get('oee', 0.0), 'target': machine.workcenter_id.oee_target,
                'availability': values.get('availability', 0.0), 'performance': values.get('performance', 0.0), 'quality': values.get('quality', 0.0),
                'has_oee': bool(values), 'alerts': machine.active_alert_count, 'orders': machine.open_order_count,
                'production': workorder.production_id.name if workorder else '', 'product': workorder.product_id.display_name if workorder else '',
                'risk': snapshot.risk_score if snapshot else 0.0, 'risk_level': snapshot.risk_level if snapshot else '',
                'probability': snapshot.probability if snapshot else 0.0, 'method': snapshot.probability_method if snapshot else 'none',
                'driver': snapshot.main_driver or '' if snapshot else '', 'mtbf': snapshot.mtbf if snapshot else 0.0,
                'mttr': snapshot.mttr if snapshot else 0.0, 'failures': snapshot.failures if snapshot else 0,
                'condition': snapshot.condition_share if snapshot else 0.0, 'anomaly': snapshot.anomaly or '' if snapshot else '',
                'days_to_limit': snapshot.days_to_limit if snapshot else 0, 'cost': machine.maintenance_cost_12m,
                'life_model': snapshot.life_model if snapshot else 'none', 'beta': snapshot.beta if snapshot else 0.0,
                'eta': snapshot.eta if snapshot else 0.0, 'trend_z': snapshot.trend_z if snapshot else 0.0})
        return rows

    @api.model
    def _alerts(self, scope, limit=6):
        # Alerts without machine (stock, quality) concern the whole plant.
        domain = [('company_id', '=', self.env.company.id), ('state', '!=', 'done')]
        if scope['line_id']:
            domain += [('workcenter_id.line_id', '=', scope['line_id'])]
        Alert = self.env['oee.alert']
        categories = dict(Alert._fields['category']._description_selection(self.env))
        return {
            'alerts': [{'id': a.id, 'title': a.title, 'severity': a.severity, 'category': categories[a.category], 'state': a.state,
                        'date': fields.Date.to_string(a.date), 'user': a.user_id.name or ''} for a in Alert.search(domain, limit=limit)],
            'alert_counts': {severity: count for severity, count in Alert._read_group(domain, ['severity'], ['__count'])}}

    @api.model
    def _recommendations(self, scope, limit=None):
        domain = [('company_id', '=', self.env.company.id), ('state', '=', 'new')]
        if scope['line_id']:
            domain += ['|', ('workcenter_id', '=', False), ('workcenter_id', 'in', scope['workcenters'].ids)]
        Model = self.env['industrial.recommendation']
        kinds = dict(Model._fields['kind']._description_selection(self.env))
        bases = dict(Model._fields['basis']._description_selection(self.env))
        order = {'prevent': 0, 'interval': 1, 'root_cause': 2, 'quality': 3, 'loss': 4, 'stock': 5}
        records = Model.search(domain).sorted(lambda r: (order[r.kind], -r.gain))[:limit]
        return [{'id': r.id, 'name': r.name, 'kind': kinds[r.kind], 'basis': bases[r.basis], 'evidence': r.evidence, 'reason': r.reason,
                 'action': r.action, 'impact': r.impact, 'gain': r.gain, 'order': r.kind in ('prevent', 'root_cause')} for r in records]

    # -- sections ----------------------------------------------------------
    @api.model
    def _get_overview(self, scope):
        current = self._oee(scope)[0][1]
        previous = self._oee(scope, scope['date_from'] - timedelta(days=scope['days']), scope['date_from'] - timedelta(days=1))[0][1]
        machines = self._machines(scope)
        weights = [(row['target'], row['oee']) for row in machines if row['has_oee']]
        Order = self.env['industrial.work.order']
        open_domain = self._order_domain(scope, ('state', 'not in', ('done', 'cancel')))
        return {
            'has_data': bool(current['loading']) or bool(machines),
            'kpis': {
                'oee': current['oee'], 'availability': current['availability'], 'performance': current['performance'], 'quality': current['quality'],
                'previous': previous['oee'] if previous['loading'] else False,
                'target': sum(target for target, _oee in weights) / len(weights) if weights else 0.0,
                'reject': current['reject'], 'reject_previous': previous['reject'] if previous['loading'] else False,
                'good': current['good'], 'output_target': current['target'],
                'open_orders': Order.search_count(open_domain), 'overdue': Order.search_count(open_domain + [('is_overdue', '=', True)]),
                'compliance': self._compliance(scope), **{f'cost_{key}': value for key, value in self._costs(scope).items()}},
            'machines': machines, 'trend': self._trend(scope), 'recommendations': self._recommendations(scope, 3), **self._alerts(scope)}

    @api.model
    def _get_machines(self, scope):
        return {'machines': self._machines(scope)}

    @api.model
    def _get_maintenance(self, scope):
        Order = self.env['industrial.work.order']
        done = self._order_domain(scope, ('state', '=', 'done'), ('finished_at', '>=', scope['start']))
        corrective = done + [('order_type', '=', 'corrective')]
        failures = {mode.name if mode else _("Not classified"): count for mode, count in Order._read_group(corrective, ['failure_mode_id'], ['__count'])}
        downtime = {machine.name: hours * 60 for machine, hours in Order._read_group(corrective, ['equipment_id'], ['downtime_hours:sum']) if hours}
        causes = dict(Order._fields['root_cause']._description_selection(self.env))
        step = 'finished_at:week' if scope['days'] <= 120 else 'finished_at:month'
        periods = {}
        for period, kind, cost, count in Order._read_group(done, [step, 'order_type'], ['maintenance_cost:sum', '__count'], order=step):
            row = periods.setdefault(fields.Date.to_string(period), {'corrective': 0.0, 'preventive': 0.0, 'n_corrective': 0, 'n_preventive': 0})
            key = 'corrective' if kind == 'corrective' else 'preventive'
            row[key] += cost or 0.0
            row[f'n_{key}'] += count
        parts = [{'id': product.id, 'name': product.display_name, 'quantity': quantity, 'cost': cost, 'free': product.spare_free_qty,
                  'min': product.spare_min_qty, 'state': product.spare_state}
                 for product, quantity, cost in self.env['industrial.work.part']._read_group(
                     [('order_id', 'any', done), ('consumed_qty', '>', 0), ('consumed', '=', True)], ['product_id'],
                     ['consumed_qty:sum', 'cost:sum'], order='cost:sum desc', limit=8)]
        repairs = Order.search(corrective)
        judged = [e for e in repairs.mapped('effectiveness') if e in ('effective', 'recurrent')]
        count_all = Order.search_count(done)
        [(labor, repair_hours)] = Order._read_group(corrective, [], ['labor_hours:sum', 'downtime_hours:avg'])
        machines = self._machines(scope)
        operating = self._operating_hours(scope)
        return {
            'kpis': {
                'failures': len(repairs), 'mtbf': operating / len(repairs) if repairs else 0.0, 'mttr': repair_hours or 0.0,
                'preventive_share': 100.0 * (count_all - len(repairs)) / count_all if count_all else 0.0,
                'compliance': self._compliance(scope), 'backlog': sum(Order.search(self._order_domain(
                    scope, ('state', 'in', ('draft', 'planned', 'on_hold')))).mapped('planned_hours')),
                'effectiveness': 100.0 * judged.count('effective') / len(judged) if judged else False, 'judged': len(judged),
                'labor': labor or 0.0, **{f'cost_{key}': value for key, value in self._costs(scope).items()}},
            'failure_pareto': oee_math.pareto(failures), 'downtime_pareto': oee_math.pareto(downtime),
            'cause_pareto': oee_math.pareto({causes.get(cause, _("Not analysed")): count for cause, count in Order._read_group(corrective, ['root_cause'], ['__count'])}),
            'periods': [{'date': date, **row} for date, row in periods.items()], 'parts': parts, 'machines': machines}

    @api.model
    def _operating_hours(self, scope):
        [(minutes,)] = self.env['mrp.workcenter.productivity']._read_group([
            ('workcenter_id', 'in', scope['workcenters'].ids), ('loss_type', 'in', ('productive', 'performance')),
            ('date_end', '!=', False), ('date_start', '>=', scope['start'])], [], ['duration:sum'])
        return (minutes or 0.0) / 60.0

    @api.model
    def _get_production(self, scope):
        current = self._oee(scope)[0][1]
        Production = self.env['mrp.production']
        products = scope['line_id'] and self.env['mrp.workorder'].search([('workcenter_id', 'in', scope['workcenters'].ids)]).production_id.ids
        domain = [('company_id', '=', self.env.company.id)] + ([('id', 'in', products)] if scope['line_id'] else [])
        late = domain + [('state', 'in', ('confirmed', 'progress', 'to_close')), ('date_deadline', '<', fields.Datetime.now())]
        NonConformity = self.env['industrial.nonconformity']
        nc_domain = [('company_id', '=', self.env.company.id), ('date', '>=', scope['date_from'])]
        if scope['line_id']:
            nc_domain.append(('workcenter_id', 'in', scope['workcenters'].ids))
        defects = {}
        for (_workcenter, defect), item in NonConformity._get_defects(scope['date_from'], scope['workcenters'] if scope['line_id'] else None).items():
            name = defect.name or _("Not classified")
            defects[name] = defects.get(name, 0.0) + item['quantity']
        inspections = self.env['industrial.quality.inspection']._read_group(
            [('company_id', '=', self.env.company.id), ('date', '>=', scope['start'])]
            + ([('workcenter_id', 'in', scope['workcenters'].ids)] if scope['line_id'] else []), ['state'], ['__count'])
        results = dict(inspections)
        checked = results.get('pass', 0) + results.get('fail', 0)
        shifts = [{'name': shift.name if shift else _("Whole day"), **{key: values[key] for key in ('availability', 'performance', 'quality', 'oee', 'good')}}
                  for (shift,), values in self._oee(scope, groupby=['shift_id'])]
        record = self.env['oee.record'].with_context(tz=self.env.user.tz)
        losses = record.get_dashboard_data(days=scope['days'], line_id=scope['line_id'])['losses']
        return {
            'kpis': {
                'good': current['good'], 'output_target': current['target'], 'reject': current['reject'], 'oee': current['oee'],
                'in_progress': Production.search_count(domain + [('state', 'in', ('progress', 'to_close'))]),
                'done': Production.search_count(domain + [('state', '=', 'done'), ('date_finished', '>=', scope['start'])]),
                'late': Production.search_count(late), 'late_ids': Production.search(late).ids, 'first_pass': 100.0 * results.get('pass', 0) / checked if checked else False, 'checked': checked,
                'open_nc': NonConformity.search_count([d for d in nc_domain if d[0] != 'date'] + [('state', '!=', 'done')])},
            'trend': self._trend(scope), 'defects': oee_math.pareto(defects), 'losses': losses, 'shifts': shifts, 'machines': self._machines(scope)}

    @api.model
    def _get_intelligence(self, scope):
        model = self.env['industrial.prediction.model'].search([('company_id', '=', self.env.company.id)], limit=1)
        machines = self._machines(scope)
        for row in machines:
            if row['life_model'] != 'none':
                horizon = 24.0
                row['mean_life'] = stats.weibull_mean(row['beta'], row['eta'])
                row['reliability_24'] = 100.0 * stats.weibull_reliability(horizon, row['beta'], row['eta'])
        return {
            'machines': sorted(machines, key=lambda row: -row['risk']), 'recommendations': self._recommendations(scope),
            'model': {
                'id': model.id, 'active': model.active_model, 'decision': model.decision, 'method': model.method, 'limits': model.limits,
                'train_rows': model.train_rows, 'train_failures': model.train_failures, 'test_rows': model.test_rows, 'test_failures': model.test_failures,
                'scores': [{'id': s.id, 'name': s.name, 'brier': s.brier, 'log_loss': s.log_loss, 'auc': s.auc, 'precision': s.precision_top} for s in model.score_ids],
                'weights': [{'id': w.id, 'name': w.name, 'weight': w.weight} for w in model.weight_ids]} if model else False}
