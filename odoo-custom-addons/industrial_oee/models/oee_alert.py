from psycopg2 import errors

from odoo import _, api, fields, models
from odoo.exceptions import UserError

OEE_TYPES = ('availability', 'performance', 'quality')
CATEGORIES = {
    'availability': 'production', 'performance': 'production', 'quality': 'quality', 'reliability': 'maintenance'}


class OeeAlert(models.Model):
    """Industrial event. One active alert per rule_key, guaranteed by the database."""
    _name = 'oee.alert'
    _description = 'Industrial Alert'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'state desc, severity, date desc, id desc'
    _check_company_auto = True

    name = fields.Char('Reference', readonly=True, copy=False, default='New')
    title = fields.Char(readonly=True)
    workcenter_id = fields.Many2one('mrp.workcenter', 'Work Center', index=True, ondelete='cascade', check_company=True)
    company_id = fields.Many2one('res.company', compute='_compute_company_id', store=True)
    equipment_id = fields.Many2one('maintenance.equipment', 'Equipment', check_company=True, index=True,
                                   domain="[('workcenter_id', '=', workcenter_id)]")
    product_id = fields.Many2one('product.product', 'Product', readonly=True)
    date = fields.Date('Raised On', required=True, default=fields.Date.context_today)
    alert_type = fields.Selection([
        ('availability', 'Availability Loss'),
        ('performance', 'Performance Loss'),
        ('quality', 'Quality Loss'),
        ('reliability', 'Preventive Maintenance Due'),
    ], required=True, readonly=True)
    category = fields.Selection([
        ('production', 'Production'), ('maintenance', 'Maintenance'),
        ('quality', 'Quality'), ('inventory', 'Spare Parts'),
    ], compute='_compute_category', store=True)
    severity = fields.Selection([('1_critical', 'Critical'), ('2_warning', 'Warning'), ('3_info', 'Information')],
                                required=True, default='2_warning', tracking=True)
    value = fields.Float('Measured Value', readonly=True, digits=(16, 1))
    threshold = fields.Float(readonly=True, digits=(16, 1))
    value_unit = fields.Char('Unit', readonly=True)
    recommendation = fields.Text(readonly=True)
    rule_key = fields.Char(readonly=True, copy=False, index=True, help="Identifies the rule and its subject.")
    evidence_date = fields.Datetime('Latest Evidence', readonly=True, copy=False)
    state = fields.Selection([('open', 'Open'), ('in_progress', 'In Progress'), ('done', 'Resolved')],
                             default='open', required=True, tracking=True, copy=False)
    user_id = fields.Many2one('res.users', 'Responsible', tracking=True, copy=False)
    acknowledged_by_id = fields.Many2one('res.users', 'Acknowledged By', readonly=True, copy=False)
    acknowledged_at = fields.Datetime('Acknowledged On', readonly=True, copy=False)
    resolved_date = fields.Date(readonly=True, copy=False)
    resolved_at = fields.Datetime('Resolved On', readonly=True, copy=False)
    maintenance_request_id = fields.Many2one('maintenance.request', 'Maintenance Request',
                                             readonly=True, copy=False)

    def init(self):
        self._cr.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS oee_alert_active_rule_uniq
                ON oee_alert (rule_key) WHERE state != 'done' AND rule_key IS NOT NULL""")

    @api.depends('workcenter_id.company_id', 'equipment_id.company_id')
    def _compute_company_id(self):
        for alert in self:
            alert.company_id = (alert.workcenter_id.company_id or alert.equipment_id.company_id
                                or alert.company_id or self.env.company)

    @api.model
    def _get_categories(self):
        return CATEGORIES

    @api.depends('alert_type')
    def _compute_category(self):
        categories = self._get_categories()
        for alert in self:
            alert.category = categories.get(alert.alert_type, 'maintenance')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('oee.alert') or 'New'
        return super().create(vals_list)

    # -- event engine ------------------------------------------------------
    @api.model
    def _raise_event(self, rule_key, values, evidence_date=None):
        """Create or refresh the active alert of a rule.

        evidence_date is the moment of the latest fact proving the condition. A
        resolved alert is only raised again by a fact newer than its resolution.
        """
        active = [('rule_key', '=', rule_key), ('state', '!=', 'done')]
        alert = self.search(active, limit=1)
        if evidence_date:
            values = {**values, 'evidence_date': evidence_date}
        if alert:
            alert.write(values)
            return alert
        if evidence_date:
            resolved = self.search([('rule_key', '=', rule_key), ('state', '=', 'done')],
                                   order='resolved_at desc', limit=1)
            if resolved.resolved_at and evidence_date <= resolved.resolved_at:
                return self.browse()
        try:
            with self.env.cr.savepoint():
                return self.create({**values, 'rule_key': rule_key})
        except errors.UniqueViolation:
            # Another transaction raised the same alert at the same moment.
            return self.search(active, limit=1)

    @api.model
    def _clear_event(self, rule_key, note):
        """The condition disappeared by itself: resolve the active alert."""
        self.search([('rule_key', '=', rule_key), ('state', '!=', 'done')])._resolve(note)

    def _resolve(self, note=None):
        for alert in self.filtered(lambda a: a.state != 'done'):
            alert.write({'state': 'done', 'resolved_date': fields.Date.context_today(alert),
                         'resolved_at': fields.Datetime.now()})
            if note:
                alert.message_post(body=note)

    def action_acknowledge(self):
        for alert in self:
            if alert.state != 'open':
                raise UserError(_("Only an open alert can be acknowledged."))
            alert.write({
                'state': 'in_progress', 'user_id': alert.user_id.id or self.env.uid,
                'acknowledged_by_id': self.env.uid, 'acknowledged_at': fields.Datetime.now()})

    def _create_maintenance_request(self):
        """Create one request per alert, on the equipment of the work center."""
        for alert in self.filtered(lambda a: not a.maintenance_request_id):
            equipment = alert.equipment_id or alert.workcenter_id.equipment_ids[:1]
            if not equipment:
                raise UserError(_(
                    "No equipment is linked to work center %s. Set the work center on its "
                    "maintenance equipment first.", alert.workcenter_id.name))
            values = alert._prepare_maintenance_request(equipment)
            alert.write({
                'equipment_id': equipment.id,
                'maintenance_request_id': self.env['maintenance.request'].create(values).id,
                'state': 'in_progress',
            })

    def _prepare_maintenance_request(self, equipment):
        self.ensure_one()
        values = {
            'name': f"[{self.name}] {self.title}",
            'equipment_id': equipment.id,
            'maintenance_type': 'preventive' if self.alert_type == 'reliability' else 'corrective',
            'priority': '3' if self.severity == '1_critical' else '2',
            'description': self.recommendation,
            'company_id': (self.company_id or self.env.company).id,
            'schedule_date': fields.Datetime.now(),
        }
        if equipment.maintenance_team_id:
            values['maintenance_team_id'] = equipment.maintenance_team_id.id
        return values

    def action_create_maintenance_request(self):
        self._create_maintenance_request()
        return self.action_view_maintenance_request() if len(self) == 1 else True

    def action_view_maintenance_request(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'res_model': 'maintenance.request',
            'res_id': self.maintenance_request_id.id, 'view_mode': 'form',
        }

    def action_resolve(self):
        self._resolve()
