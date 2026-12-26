import logging

from odoo import api, models

_logger = logging.getLogger(__name__)


class IndustrialAlertService(models.AbstractModel):
    """Runs every operational alert rule. Each module adds its own rules."""
    _name = 'industrial.alert.service'
    _description = 'Alert Rule Service'

    @api.model
    def _get_rules(self):
        """Names of the methods to run. Each returns an oee.alert recordset."""
        return []

    @api.model
    def _run_rules(self):
        alerts = self.env['oee.alert']
        for rule in self._get_rules():
            try:
                with self.env.cr.savepoint():
                    alerts |= getattr(self, rule)()
            except Exception:
                # One faulty rule must not silence the others.
                _logger.exception("Alert rule %s failed for company %s", rule, self.env.company.name)
        return alerts

    @api.model
    def _cron_run(self):
        for company in self.env['res.company'].search([]):
            self.with_company(company).with_context(allowed_company_ids=company.ids)._run_rules()
