from datetime import timedelta
from math import sqrt

from odoo import _, api, fields, models

# One-sided test at 1 %: about one false alert per hundred stable checks.
Z_LIMIT = 2.33
MIN_PARTS = 50


def rejection_z(bad_recent, total_recent, bad_before, total_before):
    """z statistic of the two-proportion test (recent rate above earlier rate)."""
    if not total_recent or not total_before:
        return 0.0
    pooled = (bad_recent + bad_before) / (total_recent + total_before)
    variance = pooled * (1 - pooled) * (1 / total_recent + 1 / total_before)
    return (bad_recent / total_recent - bad_before / total_before) / sqrt(variance) if variance > 0 else 0.0


class OeeAlert(models.Model):
    _inherit = 'oee.alert'

    alert_type = fields.Selection(selection_add=[
        ('quality_drift', 'Quality Deterioration'), ('quality_action', 'Overdue Corrective Action'),
    ], ondelete={'quality_drift': 'cascade', 'quality_action': 'cascade'})

    @api.model
    def _get_categories(self):
        return {**super()._get_categories(), 'quality_drift': 'quality', 'quality_action': 'quality'}


class IndustrialAlertService(models.AbstractModel):
    _inherit = 'industrial.alert.service'

    @api.model
    def _get_rules(self):
        return super()._get_rules() + ['_rule_quality_drift', '_rule_overdue_actions']

    @api.model
    def _rule_quality_drift(self):
        """Rejection rate of the last 7 days significantly above the 28 days before."""
        Alert, Record = self.env['oee.alert'], self.env['oee.record']
        today, alerts, keys = fields.Date.context_today(self), Alert, set()
        split = today - timedelta(days=6)
        domain = [('company_id', '=', self.env.company.id), ('date', '<=', today)]
        aggregates = ['scrap_qty:sum', 'produced_qty:sum']
        recent = {row[0]: row[1:] for row in Record._read_group(
            domain + [('date', '>=', split)], ['workcenter_id'], aggregates)}
        before = {row[0]: row[1:] for row in Record._read_group(
            domain + [('date', '>=', split - timedelta(days=28)), ('date', '<', split)], ['workcenter_id'], aggregates)}
        for workcenter, (bad, total) in recent.items():
            bad_before, total_before = before.get(workcenter, (0, 0))
            resolved = Alert.search([('rule_key', '=', f'quality_drift:{workcenter.id}'), ('state', '=', 'done')],
                                    order='resolved_at desc', limit=1).resolved_date
            if resolved and resolved >= split:
                # Only the parts made after the correction can prove a new problem.
                [(bad, total)] = Record._read_group(
                    domain + [('date', '>', resolved), ('workcenter_id', '=', workcenter.id)], [], aggregates)
            if min(total or 0, total_before or 0) < MIN_PARTS or rejection_z(bad, total, bad_before, total_before) < Z_LIMIT:
                continue
            key = f'quality_drift:{workcenter.id}'
            keys.add(key)
            rate, rate_before = 100 * bad / total, 100 * bad_before / total_before
            defects = self.env['stock.scrap']._read_group([
                ('workorder_id.workcenter_id', '=', workcenter.id), ('state', '=', 'done'), ('defect_type_id', '!=', False),
                ('date_done', '>=', split)], ['defect_type_id'], ['scrap_qty:sum'], order='scrap_qty:sum desc', limit=1)
            main = _(" Main defect: %s.", defects[0][0].name) if defects else ''
            alerts |= Alert._raise_event(key, {
                'alert_type': 'quality_drift', 'workcenter_id': workcenter.id, 'equipment_id': workcenter.equipment_ids[:1].id,
                'severity': '1_critical' if rate >= 2 * rate_before else '2_warning',
                'value': rate, 'threshold': rate_before, 'value_unit': '%',
                'title': _("Rejection rate rising on %s", workcenter.name),
                'recommendation': _("%(rate).1f %% rejected over 7 days against %(before).1f %% over the 28 days before "
                                    "(%(bad)d of %(total)d parts).%(main)s Check the tool, the settings and the material batch.",
                                    rate=rate, before=rate_before, bad=bad, total=total, main=main)})
        self._clear_others('quality_drift', keys, _("The rejection rate is back to its usual level."))
        return alerts

    @api.model
    def _rule_overdue_actions(self):
        Alert = self.env['oee.alert']
        alerts, keys = Alert, set()
        today = fields.Date.context_today(self)
        for action in self.env['industrial.corrective.action'].search([
                ('state', '=', 'todo'), ('date_deadline', '<', today), ('company_id', '=', self.env.company.id)]):
            key = f'quality_action:{action.id}'
            keys.add(key)
            record = action.nonconformity_id
            alerts |= Alert._raise_event(key, {
                'alert_type': 'quality_action', 'workcenter_id': record.workcenter_id.id, 'user_id': action.user_id.id,
                'product_id': record.product_id.id, 'severity': '2_warning', 'value': (today - action.date_deadline).days,
                'value_unit': _("days"), 'title': _("Corrective action overdue on %s", record.name),
                'recommendation': _("%(action)s was due on %(date)s.", action=action.name, date=action.date_deadline)})
        self._clear_others('quality_action', keys, _("The corrective action is completed."))
        return alerts
