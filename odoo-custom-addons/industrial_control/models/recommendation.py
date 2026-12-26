from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from ..tools import stats


class IndustrialRecommendation(models.Model):
    """A decision proposed to a person, with the evidence that supports it."""
    _name = 'industrial.recommendation'
    _description = 'Recommendation'
    _inherit = ['mail.thread']
    _order = 'state desc, gain desc, id desc'

    name = fields.Char('Detected', required=True, readonly=True)
    company_id = fields.Many2one('res.company', required=True, readonly=True)
    kind = fields.Selection([
        ('prevent', 'Failure Risk'), ('interval', 'Service Interval'), ('root_cause', 'Recurring Failure'),
        ('loss', 'Production Loss'), ('stock', 'Spare Part Stock'), ('quality', 'Quality'),
    ], required=True, readonly=True)
    rule_key = fields.Char(readonly=True, index=True)
    date = fields.Date(readonly=True, required=True, default=fields.Date.context_today)
    workcenter_id = fields.Many2one('mrp.workcenter', 'Work Center', readonly=True, ondelete='cascade')
    equipment_id = fields.Many2one('maintenance.equipment', 'Equipment', readonly=True, ondelete='cascade')
    product_id = fields.Many2one('product.product', 'Product', readonly=True)
    evidence = fields.Text('Data Used', readonly=True)
    reason = fields.Text('Why It Matters', readonly=True)
    action = fields.Text('Recommended Action', readonly=True)
    impact = fields.Text('Expected Impact', readonly=True)
    basis = fields.Selection([('statistic', 'Statistical Calculation'), ('trained', 'Trained Model'), ('rule', 'Expert Rule')],
                             readonly=True, required=True)
    gain = fields.Monetary('Estimated Gain per Month', readonly=True)
    currency_id = fields.Many2one(related='company_id.currency_id')
    state = fields.Selection([('new', 'New'), ('accepted', 'Accepted'), ('dismissed', 'Dismissed'), ('expired', 'No Longer Valid')],
                             default='new', readonly=True, required=True, tracking=True)
    decision_note = fields.Char('Reason of the Decision')
    decided_by_id = fields.Many2one('res.users', readonly=True)
    decided_on = fields.Date(readonly=True)
    work_order_id = fields.Many2one('industrial.work.order', readonly=True)

    def init(self):
        self._cr.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS industrial_recommendation_new_uniq
                ON industrial_recommendation (company_id, rule_key) WHERE state = 'new'""")

    # -- decisions ---------------------------------------------------------
    def _decide(self, state):
        self.check_access_rights('write')
        self.check_access_rule('write')
        if self.filtered(lambda r: r.state != 'new'):
            raise UserError(_("This recommendation is already decided."))
        self.sudo().write({'state': state, 'decided_by_id': self.env.uid, 'decided_on': fields.Date.context_today(self)})

    def action_accept(self):
        self.ensure_one()
        self._decide('accepted')
        if self.kind not in ('prevent', 'root_cause') or not self.equipment_id:
            return True
        order = self.env['industrial.work.order'].create({
            'title': self.name, 'equipment_id': self.equipment_id.id, 'order_type': 'condition' if self.kind == 'prevent' else 'preventive',
            'technician_id': self.equipment_id.technician_user_id.id, 'planned_start': fields.Datetime.now() + timedelta(hours=4),
            'planned_hours': 2.0, 'description': f"{self.action}\n\n{self.evidence}"})
        self.sudo().work_order_id = order
        return {'type': 'ir.actions.act_window', 'name': _("Work Order"), 'res_model': 'industrial.work.order', 'view_mode': 'form', 'res_id': order.id}

    def action_dismiss(self):
        for record in self:
            if not record.decision_note:
                raise UserError(_("Write the reason of the decision first: it helps to improve the rules."))
            record._decide('dismissed')

    # -- generation --------------------------------------------------------
    @api.model
    def _generate(self, histories=None):
        """Refresh the open recommendations; the ones no longer justified expire."""
        company = self.env.company
        histories = histories or self.env['industrial.machine.history']._load()
        found = {}
        for rule in (self._propose_prevention, self._propose_interval, self._propose_root_cause, self._propose_losses,
                     self._propose_stock, self._propose_quality):
            for values in rule(histories):
                found[values['rule_key']] = values
        recent = fields.Date.context_today(self) - timedelta(days=30)
        records = self.sudo().search([('company_id', '=', company.id), '|', ('state', '=', 'new'), ('decided_on', '>=', recent)])
        for record in records.filtered(lambda r: r.state == 'new'):
            if record.rule_key in found:
                record.write(found.pop(record.rule_key))
            else:
                record.state = 'expired'
        decided = set(records.filtered(lambda r: r.state in ('accepted', 'dismissed')).mapped('rule_key'))
        return self.sudo().create([{**values, 'company_id': company.id} for key, values in found.items() if key not in decided])

    @api.model
    def _propose_prevention(self, histories):
        for snapshot in self.env['industrial.health.snapshot'].sudo()._get_latest():
            machine = snapshot.equipment_id
            if snapshot.risk_level != 'high' or machine.open_order_count:
                continue
            cost = snapshot.mttr * snapshot.workcenter_id.costs_hour
            if snapshot.risk_basis == 'condition':
                yield {
                    'kind': 'prevent', 'rule_key': f'prevent:{machine.id}', 'equipment_id': machine.id,
                    'workcenter_id': snapshot.workcenter_id.id, 'basis': 'rule',
                    'name': _("Measured degradation of %s", machine.name),
                    'evidence': _("%(driver)s. The measured condition is at %(share).0f %% of its critical limit%(days)s.",
                                  driver=snapshot.main_driver, share=snapshot.condition_share,
                                  days=_(", reached in about %s day(s) at the present speed", snapshot.days_to_limit) if snapshot.days_to_limit else ''),
                    'reason': _("The measurement shows a degradation that the statistics of past failures cannot see."),
                    'action': _("Inspect the machine at the next change of shift and repair what is found."),
                    'impact': _("A breakdown costs about %.0f of machine time (mean repair time x hourly cost).", cost), 'gain': 0.0}
                continue
            yield {
                'kind': 'prevent', 'rule_key': f'prevent:{machine.id}', 'equipment_id': machine.id, 'workcenter_id': snapshot.workcenter_id.id,
                'basis': 'trained' if snapshot.probability_method == 'trained' else 'statistic',
                'name': _("High breakdown risk on %s", machine.name),
                'evidence': _("Probability of a breakdown on the next production day: %(p).0f %% (%(method)s). %(driver)s "
                              "%(failures)d failures in 90 days, MTTR %(mttr).1f h.", p=snapshot.probability,
                              method=dict(snapshot._fields['probability_method']._description_selection(self.env))[snapshot.probability_method],
                              driver=_("Main factor: %s.", snapshot.main_driver) if snapshot.main_driver else '',
                              failures=snapshot.failures, mttr=snapshot.mttr),
                'reason': _("The machine is in criticality class %s: a breakdown stops the line.", (machine.criticality or '').upper()),
                'action': _("Inspect the machine at the next change of shift and repair what is found."),
                'impact': _("A breakdown costs about %(cost).0f of machine time. Expected loss avoided tomorrow: %(loss).0f, "
                            "if the inspection prevents the failure.", cost=cost, loss=cost * snapshot.probability / 100),
                'gain': 0.0}

    @api.model
    def _propose_interval(self, histories):
        History = self.env['industrial.machine.history']
        for workcenter, history in histories.items():
            life, machine = History._get_life(history), History._get_equipment(workcenter)
            if sum(history['events']) < 6:
                continue
            Order = self.env['industrial.work.order'].sudo()
            [(corrective, repair)] = Order._read_group([('equipment_id', '=', machine.id), ('order_type', '=', 'corrective'), ('state', '=', 'done')],
                                                       [], ['maintenance_cost:avg', 'downtime_cost:avg'])
            [(preventive, planned)] = Order._read_group([('equipment_id', '=', machine.id), ('order_type', '=', 'preventive'), ('state', '=', 'done')],
                                                        [], ['maintenance_cost:avg', 'labor_hours:avg'])
            failure_cost = (corrective or 0.0) + (repair or 0.0)
            service_cost = (preventive or 0.0) + (planned or 0.0) * workcenter.costs_hour
            plan = machine.plan_ids.filtered(lambda p: p.trigger == 'run_hours')[:1]
            best = stats.optimal_interval(life['beta'], life['eta'], service_cost, failure_cost) if life['model'] == 'weibull' else None
            monthly = 30.0 * history['uptime'] / max(len(history['days']), 1)
            if best and best[2] > 1.05 * best[1] and (not plan or not 0.8 <= plan.interval_hours / best[0] <= 1.25):
                yield {
                    'kind': 'interval', 'rule_key': f'interval:{machine.id}', 'equipment_id': machine.id, 'workcenter_id': workcenter.id, 'basis': 'statistic',
                    'name': _("Service interval to adjust on %s", machine.name),
                    'evidence': _("Weibull shape %(beta).2f and scale %(eta).0f h from %(count)d failures. Mean cost: failure %(cf).0f, service %(cp).0f. Current interval: %(now)s.",
                                  beta=life['beta'], eta=life['eta'], count=sum(history['events']), cf=failure_cost, cp=service_cost,
                                  now=_("%.0f h", plan.interval_hours) if plan else _("none")),
                    'reason': _("The failure rate rises with the hours run: a service at the right time costs less than the failures it avoids."),
                    'action': _("Service the machine every %.0f running hours.", best[0]),
                    'impact': _("Long-run cost %(best).2f per hour instead of %(without).2f without prevention (age replacement model, service assumed to restore the machine).",
                                best=best[1], without=best[2]),
                    'gain': (best[2] - best[1]) * monthly}
            elif plan and life['model'] == 'exponential' and life.get('scores'):
                yield {
                    'kind': 'interval', 'rule_key': f'interval:{machine.id}', 'equipment_id': machine.id, 'workcenter_id': workcenter.id, 'basis': 'statistic',
                    'name': _("Periodic replacement not justified on %s", machine.name),
                    'evidence': _("%(count)d failures: a constant failure rate predicts them at least as well as wear-out.", count=sum(history['events'])),
                    'reason': _("When failures do not depend on age, replacing parts by the hour does not reduce them."),
                    'action': _("Keep lubrication and inspection, move the replacements to condition monitoring."),
                    'impact': _("Lower preventive cost at the same failure rate. To be confirmed on the next failures."), 'gain': 0.0}

    @api.model
    def _propose_root_cause(self, histories):
        since = fields.Datetime.now() - timedelta(days=60)
        for machine, mode, count, hours, cost, down in self.env['industrial.work.order'].sudo()._read_group([
                ('company_id', '=', self.env.company.id), ('order_type', '=', 'corrective'), ('state', '=', 'done'),
                ('failure_mode_id', '!=', False), ('finished_at', '>=', since)], ['equipment_id', 'failure_mode_id'],
                ['__count', 'downtime_hours:sum', 'maintenance_cost:sum', 'downtime_cost:sum'], having=[('__count', '>=', 3)]):
            yield {
                'kind': 'root_cause', 'rule_key': f'root_cause:{machine.id}:{mode.id}', 'equipment_id': machine.id, 'workcenter_id': machine.workcenter_id.id, 'basis': 'rule',
                'name': _("%(mode)s keeps coming back on %(machine)s", mode=mode.name, machine=machine.name),
                'evidence': _("%(count)d repairs of the same failure in 60 days: %(hours).1f h of downtime, %(cost).0f of repair cost.", count=count, hours=hours, cost=cost),
                'reason': _("The repairs restart the machine without removing the cause."),
                'action': _("Run a 5 Why analysis with the operator and the technician, then change the plan or the part."),
                'impact': _("Up to %(cost).0f per month if the failure disappears.", cost=(cost + down) / 2), 'gain': (cost + down) / 2}

    @api.model
    def _propose_losses(self, histories):
        today = fields.Date.context_today(self)
        actions = {
            'availability': _("Treat the first stop reasons of the loss Pareto."),
            'performance': _("Measure the real cycle time and log the micro-stops."),
            'quality': _("Work on the first defect of the quality Pareto.")}
        for workcenter in histories:
            totals = workcenter._get_oee_totals(today - timedelta(days=29), today)
            if not totals['count'] or totals['oee'] >= workcenter.oee_target:
                continue
            losses = {'availability': totals['loading'] - totals['run'], 'performance': totals['run'] - totals['ideal'], 'quality': totals['ideal'] - totals['valuable']}
            factor = max(losses, key=losses.get)
            gain = losses[factor] / 60 / 2 * workcenter.costs_hour
            labels = {'availability': _("stops"), 'performance': _("reduced speed"), 'quality': _("rejected parts")}
            yield {
                'kind': 'loss', 'rule_key': f'loss:{workcenter.id}:{factor}', 'workcenter_id': workcenter.id, 'basis': 'statistic',
                'equipment_id': self.env['industrial.machine.history']._get_equipment(workcenter).id,
                'name': _("Main loss of %(name)s: %(loss)s", name=workcenter.name, loss=labels[factor]),
                'evidence': _("OEE %(oee).1f %% over 30 days for a target of %(target).0f %%. %(hours).1f h lost to %(loss)s out of %(total).1f h lost.",
                              oee=totals['oee'], target=workcenter.oee_target, hours=losses[factor] / 60, loss=labels[factor], total=sum(losses.values()) / 60),
                'reason': _("It is the largest of the three OEE losses of this machine."), 'action': actions[factor],
                'impact': _("Recovering half of this loss gives %.1f h of machine time per month (assumption: 50 %%).", losses[factor] / 120), 'gain': gain}

    @api.model
    def _propose_stock(self, histories):
        parts = self.env['product.product'].sudo().search([('is_spare_part', '=', True)])
        for part in parts.filtered('is_critical_part'):
            delay = part.seller_ids[:1].delay or 7
            demand = part.spare_consumed_12m / 365.0 * delay
            history = self.env['industrial.work.part'].sudo().search([('product_id', '=', part.id), ('consumed', '=', True)], order='id', limit=1)
            if history:
                observed = max((fields.Datetime.now() - (history.order_id.finished_at or fields.Datetime.now())).days, 30)
                demand = part.spare_consumed_12m / min(observed, 365) * delay
            needed = max(stats.poisson_stock(demand, 0.95), 1)
            if part.spare_min_qty >= needed:
                continue
            yield {
                'kind': 'stock', 'rule_key': f'stock:{part.id}', 'product_id': part.id, 'equipment_id': part.equipment_part_ids.equipment_id[:1].id, 'basis': 'statistic',
                'name': _("Minimum stock too low: %s", part.display_name),
                'evidence': _("%(used)g used in 12 months, delivery time %(delay)d days, expected use during the delivery %(demand).1f. Current minimum: %(min)g.",
                              used=part.spare_consumed_12m, delay=delay, demand=demand, min=part.spare_min_qty),
                'reason': _("A critical part missing during a breakdown stops the machine for the whole delivery time."),
                'action': _("Set the minimum stock to %d.", needed),
                'impact': _("95 %% of the deliveries covered without shortage (Poisson demand)."), 'gain': 0.0}

    @api.model
    def _propose_quality(self, histories):
        since = fields.Date.context_today(self) - timedelta(days=60)
        defects = self.env['industrial.nonconformity']._get_defects(since)
        by_machine = {}
        for (workcenter, _defect), item in defects.items():
            by_machine[workcenter] = by_machine.get(workcenter, 0.0) + item['quantity']
        total = sum(by_machine.values())
        # The largest groups of the plant, when one defect makes most of the rejects of its machine.
        rows = sorted(((workcenter, defect, item) for (workcenter, defect), item in defects.items()
                       if workcenter and defect and item['count'] >= 3 and item['quantity'] >= 0.25 * total
                       and item['quantity'] > 0.5 * by_machine[workcenter]), key=lambda row: -row[2]['quantity'])[:2]
        for workcenter, defect, item in rows:
            count, quantity, cost = item['count'], item['quantity'], item['cost']
            yield {
                'kind': 'quality', 'rule_key': f'quality:{workcenter.id}:{defect.id}', 'workcenter_id': workcenter.id, 'basis': 'rule',
                'equipment_id': workcenter.equipment_ids[:1].id, 'name': _("%(defect)s dominates on %(name)s", defect=defect.name, name=workcenter.name or '-'),
                'evidence': _("%(qty)g parts rejected in %(count)d records over 60 days, %(share).0f %% of all rejected parts of the plant.", count=count, qty=quantity, share=100 * quantity / total),
                'reason': _("One defect on one machine points to one cause: tool, setting or fixture."),
                'action': _("Check the capability of the control point and set a tool change frequency."),
                'impact': _("%(cost).0f of scrap cost in 60 days concerned.", cost=cost), 'gain': cost / 2}
