from datetime import timedelta

from odoo import _, fields, models
from odoo.exceptions import UserError


class IndustrialBreakdownWizard(models.TransientModel):
    """One declaration stops the machine, warns maintenance and opens the work order."""
    _name = 'industrial.breakdown.wizard'
    _description = 'Report a Breakdown'

    equipment_id = fields.Many2one('maintenance.equipment', required=True,
                                   domain=[('workcenter_id', '!=', False), ('lifecycle_state', '!=', 'decommissioned')])
    failure_mode_id = fields.Many2one('industrial.failure.mode', 'Observed Failure', required=True)
    date_start = fields.Datetime('Stopped Since', required=True, default=fields.Datetime.now)
    description = fields.Text('What Happened', required=True)
    is_safety = fields.Boolean('Safety Risk')

    def action_report(self):
        self.ensure_one()
        order = self._report()
        return {'type': 'ir.actions.act_window', 'name': _("Work Order"), 'res_model': 'industrial.work.order', 'view_mode': 'form', 'res_id': order.id}

    def _report(self):
        # sudo: an operator reports a breakdown without rights on maintenance or time logs.
        machine = self.sudo().equipment_id
        workcenter = machine.workcenter_id
        if not workcenter:
            raise UserError(_("%s is not linked to a work center.", machine.name))
        now = fields.Datetime.now()
        if self.date_start > now + timedelta(minutes=1):
            raise UserError(_("A breakdown cannot start in the future."))
        Log = workcenter.env['mrp.workcenter.productivity']
        running = Log.search([('workcenter_id', '=', workcenter.id), ('date_end', '=', False)])
        already = running.filtered('loss_id.is_breakdown')
        if already:
            order = workcenter.env['industrial.work.order'].search([('downtime_log_id', 'in', already.ids)], limit=1)
            raise UserError(_("%(name)s is already stopped by a breakdown (%(order)s).",
                              name=workcenter.name, order=order.name or already[0].loss_id.name))
        start = min(self.date_start, now)
        closed_after = Log.search([('workcenter_id', '=', workcenter.id), ('date_end', '>', start)], limit=1)
        if closed_after:
            raise UserError(_("Time is already logged on %(name)s until %(date)s. Choose a later stop time.",
                              name=workcenter.name, date=closed_after.date_end))
        # The production in progress is interrupted at the moment of the breakdown.
        for log in running:
            log.date_end = max(start, log.date_start)
        loss = self.failure_mode_id.sudo().loss_id or workcenter.env['mrp.workcenter.productivity.loss'].search(
            [('is_breakdown', '=', True)], limit=1)
        if not loss:
            raise UserError(_("No stop reason is marked as a breakdown. Configure one first."))
        company = workcenter.company_id or self.env.company
        log = Log.create({'workcenter_id': workcenter.id, 'loss_id': loss.id, 'date_start': start,
                          'company_id': company.id, 'description': self.description})
        severity = '1_critical' if self.is_safety or machine.criticality in ('a', 'b') else '2_warning'
        title = _("%(mode)s on %(machine)s", mode=self.failure_mode_id.name, machine=machine.name)
        alert = workcenter.env['oee.alert']._raise_event(f'breakdown:{machine.id}', {
            'alert_type': 'breakdown', 'title': title, 'severity': severity,
            'equipment_id': machine.id, 'workcenter_id': workcenter.id, 'user_id': machine.technician_user_id.id,
            'recommendation': (_("SAFETY RISK - lock out the machine first. ") if self.is_safety else '') + self.description,
        })  # no evidence date: a new breakdown is never filtered as already resolved
        alert._create_maintenance_request()
        order = alert.work_order_id
        order.write({'title': title, 'order_type': 'corrective', 'downtime_log_id': log.id, 'planned_hours': 2.0, 'occurred_at': start,
                     'failure_mode_id': self.failure_mode_id.id, 'description': alert.recommendation, 'planned_start': now})
        return order
