from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

MAX_DAYS = 366


class OeeComputeWizard(models.TransientModel):
    _name = 'oee.compute.wizard'
    _description = 'Run the OEE Analysis'

    date_from = fields.Date(required=True, default=lambda self: fields.Date.context_today(self) - timedelta(days=30))
    date_to = fields.Date(required=True, default=fields.Date.context_today)
    workcenter_ids = fields.Many2many('mrp.workcenter', string='Work Centers',
                                      help="Leave empty to analyse every work center.")
    evaluate_alerts = fields.Boolean('Evaluate Alerts', default=True)

    @api.constrains('date_from', 'date_to')
    def _check_dates(self):
        for wizard in self:
            if wizard.date_from > wizard.date_to:
                raise ValidationError(_("The start date must be before the end date."))
            if (wizard.date_to - wizard.date_from).days >= MAX_DAYS:
                raise ValidationError(_("The analysis is limited to %s days.", MAX_DAYS))

    def action_compute(self):
        self.ensure_one()
        workcenters = self.workcenter_ids or self.env['mrp.workcenter'].search(
            [('company_id', 'in', [False] + self.env.companies.ids)])
        if not workcenters:
            raise UserError(_("Create a work center before running the analysis."))
        # Users trigger the engine but cannot edit its results: hence sudo here only.
        engine = self.env['oee.engine'].sudo()
        workcenters = workcenters.sudo()
        records = engine._compute_records(workcenters, self.date_from, self.date_to)
        if not records:
            raise UserError(_("No time log was found on these work centers for this period."))
        if self.evaluate_alerts:
            engine._evaluate(workcenters)
        action = self.env['ir.actions.act_window']._for_xml_id('industrial_oee.action_oee_record')
        return {**action, 'domain': [('id', 'in', records.ids)], 'context': {}, 'target': 'main'}
