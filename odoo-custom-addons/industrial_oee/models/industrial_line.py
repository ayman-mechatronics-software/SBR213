from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class IndustrialLine(models.Model):
    _name = 'industrial.line'
    _description = 'Production Line'
    _order = 'sequence, name'
    _check_company_auto = True

    name = fields.Char(required=True)
    code = fields.Char(required=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company)
    manager_id = fields.Many2one('res.users', 'Production Manager')
    workcenter_ids = fields.One2many('mrp.workcenter', 'line_id', 'Work Centers')
    workcenter_count = fields.Integer(compute='_compute_workcenter_count')

    _sql_constraints = [('code_company_unique', 'UNIQUE(code, company_id)', 'The code of a line must be unique.')]

    @api.depends('workcenter_ids')
    def _compute_workcenter_count(self):
        for line in self:
            line.workcenter_count = len(line.workcenter_ids)


class IndustrialShift(models.Model):
    """Splits the working day of a calendar for OEE analysis.

    Shifts partition the whole day: time between two shifts belongs to the first
    one, so overtime is never lost. A night shift is declared as two shifts, one
    before and one after midnight, because an OEE record covers a calendar day.
    """
    _name = 'industrial.shift'
    _description = 'Production Shift'
    _order = 'calendar_id, hour_from'

    name = fields.Char(required=True)
    calendar_id = fields.Many2one('resource.calendar', 'Working Hours', required=True, ondelete='cascade', index=True)
    hour_from = fields.Float('From', required=True)
    hour_to = fields.Float('To', required=True)

    @api.constrains('calendar_id', 'hour_from', 'hour_to')
    def _check_hours(self):
        for shift in self:
            if not 0 <= shift.hour_from < shift.hour_to <= 24:
                raise ValidationError(_("A shift must start before it ends, between 0:00 and 24:00."))
            if self.search_count([('calendar_id', '=', shift.calendar_id.id), ('id', '!=', shift.id),
                                  ('hour_from', '<', shift.hour_to), ('hour_to', '>', shift.hour_from)]):
                raise ValidationError(_("Shift %s overlaps another shift of the same calendar.", shift.name))
