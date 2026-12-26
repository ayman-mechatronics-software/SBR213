from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class OeeStopWizard(models.TransientModel):
    _name = 'oee.stop.wizard'
    _description = 'Declare a Machine Stop'

    workcenter_id = fields.Many2one('mrp.workcenter', 'Work Center', required=True)
    loss_id = fields.Many2one('mrp.workcenter.productivity.loss', 'Reason', required=True,
                              domain=[('manual', '=', True)])
    date_start = fields.Datetime('Start', required=True, default=lambda self: fields.Datetime.now() - timedelta(minutes=30))
    minutes = fields.Integer('Duration (minutes)', required=True, default=30)
    description = fields.Char('Comment')

    @api.constrains('minutes', 'date_start')
    def _check_period(self):
        for wizard in self:
            if wizard.minutes <= 0:
                raise ValidationError(_("The duration must be positive."))
            if wizard.date_start + timedelta(minutes=wizard.minutes) > fields.Datetime.now():
                raise ValidationError(_("A stop cannot end in the future."))

    def action_declare(self):
        self.ensure_one()
        Log = self.env['mrp.workcenter.productivity']
        date_end = self.date_start + timedelta(minutes=self.minutes)
        overlap = Log.search([
            ('workcenter_id', '=', self.workcenter_id.id), ('date_start', '<', date_end),
            '|', ('date_end', '=', False), ('date_end', '>', self.date_start)], limit=1)
        if overlap:
            raise ValidationError(_(
                "This period overlaps an existing log (%s). Correct that log first.", overlap.loss_id.name))
        log = Log.create({
            'workcenter_id': self.workcenter_id.id, 'loss_id': self.loss_id.id,
            'company_id': (self.workcenter_id.company_id or self.env.company).id,
            'date_start': self.date_start, 'date_end': date_end, 'description': self.description,
        })
        if not log.duration:
            raise ValidationError(_("This period is outside the working hours of %s.", self.workcenter_id.name))
        engine = self.env['oee.engine'].sudo()
        workcenter = self.workcenter_id.sudo()
        today = workcenter._get_local_today()
        # An older stop must also refresh its own day (one day of margin for time zones).
        date_from = min(self.date_start.date() - timedelta(days=1), today - timedelta(days=7))
        engine._compute_records(workcenter, date_from, today)
        alerts = engine._evaluate(workcenter)
        return {
            'type': 'ir.actions.client', 'tag': 'display_notification',
            'params': {
                'title': _("Stop recorded"), 'type': 'warning' if alerts else 'success',
                'message': _("%(minutes)d min logged on %(name)s. Active alerts: %(count)d.",
                             minutes=log.duration, name=self.workcenter_id.name, count=len(alerts)),
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }
