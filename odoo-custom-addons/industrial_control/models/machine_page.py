from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

TIMELINE_HOURS = 24


class IndustrialControlCenter(models.AbstractModel):
    _inherit = 'industrial.control.center'

    @api.model
    def _get_timelines(self, workcenters, hours=TIMELINE_HOURS):
        """States of each machine over the last hours, read from its time logs. An open log counts up to now."""
        now = fields.Datetime.now()
        start = now - timedelta(hours=hours)
        result = {workcenter.id: [] for workcenter in workcenters}
        logs = self.env['mrp.workcenter.productivity'].search([
            ('workcenter_id', 'in', workcenters.ids), ('date_start', '<', now),
            '|', ('date_end', '=', False), ('date_end', '>', start)], order='workcenter_id, date_start')
        for log in logs:
            begin, end = max(log.date_start, start), min(log.date_end or now, now)
            if end <= begin:
                continue
            kind = ('down' if log.loss_id.is_breakdown else 'planned' if log.loss_id.is_planned_stop
                    else 'running' if log.loss_type in ('productive', 'performance') else 'stop')
            segments = result[log.workcenter_id.id]
            last = segments[-1] if segments else None
            if last and last['kind'] == kind and last['label'] == log.loss_id.name and begin - last['end'] < timedelta(minutes=1):
                last['end'] = max(last['end'], end)
            else:
                segments.append({'kind': kind, 'label': log.loss_id.name, 'begin': begin, 'end': end})

        def clock(moment):
            return fields.Datetime.context_timestamp(self, moment).strftime('%H:%M')
        total = hours * 60.0
        return {key: [{
            'kind': item['kind'], 'label': item['label'], 'from': clock(item['begin']), 'to': clock(item['end']),
            'left': (item['begin'] - start).total_seconds() / 0.6 / total, 'width': (item['end'] - item['begin']).total_seconds() / 0.6 / total,
        } for item in segments] for key, segments in result.items()}

    @api.model
    def _get_overview(self, scope):
        data = super()._get_overview(scope)
        timelines = self._get_timelines(scope['workcenters'])
        for row in data['machines']:
            row['timeline'] = timelines.get(row['workcenter_id'], [])
        return data

    @api.model
    def get_machine(self, equipment_id, days=30):
        """Everything about one machine on one page. Same access rule as the control center."""
        if not self.env.user.has_group('industrial_oee.group_industrial_viewer'):
            raise AccessError(_("The control center needs an SBR213 role."))
        service = self.sudo().with_context(allowed_company_ids=self.env.company.ids)
        machine = service.env['maintenance.equipment'].search([
            ('id', '=', int(equipment_id)), ('company_id', 'in', (False, self.env.company.id)), ('workcenter_id', '!=', False)])
        if not machine:
            raise UserError(_("This machine does not exist, or it is not linked to a work center."))
        days = min(max(int(days), 7), 365)
        today = fields.Date.context_today(self)
        scope = {'days': days, 'date_to': today, 'date_from': today - timedelta(days=days - 1), 'line_id': False,
                 'start': fields.Datetime.to_datetime(today - timedelta(days=days - 1)), 'workcenters': machine.workcenter_id}
        row = next((item for item in service._machines(scope) if item['id'] == machine.id), None)
        if not row:
            raise UserError(_("This equipment is a component or is decommissioned."))
        user = self.env.user
        return {
            'machine': row, 'days': days, 'trend': service._trend(scope), 'timeline': service._get_timelines(machine.workcenter_id)[machine.workcenter_id.id],
            'losses': service.env['oee.record'].with_context(tz=self.env.user.tz).get_dashboard_data(
                days=days, workcenter_id=machine.workcenter_id.id)['losses'],
            'production': service._get_running_order(machine.workcenter_id), 'points': service._get_point_series(machine, today),
            'orders': service._get_machine_orders(machine), 'parts': [{
                'id': part.id, 'name': part.product_id.display_name, 'position': part.position or '', 'free': part.spare_free_qty,
                'min': part.spare_min_qty, 'state': part.spare_state} for part in machine.part_ids],
            'plans': [{'id': plan.id, 'name': plan.name, 'trigger': plan.trigger, 'next': fields.Date.to_string(plan.next_date) or '',
                       'hours': plan.run_hours, 'interval': plan.interval_hours, 'point': plan.point_id.name or ''} for plan in machine.plan_ids],
            'alerts': [{'id': alert.id, 'title': alert.title, 'severity': alert.severity, 'date': fields.Date.to_string(alert.date)}
                       for alert in service.env['oee.alert'].search([('equipment_id', '=', machine.id), ('state', '!=', 'done')])],
            'identity': {'manufacturer': machine.manufacturer or '', 'model': machine.model or '', 'serial': machine.serial_no or '',
                         'installed': fields.Date.to_string(machine.installation_date) or '', 'age': machine.age_years},
            'currency': self.env.company.currency_id.symbol,
            'demo': bool(service.env['ir.config_parameter'].get_param('industrial.demonstration_data')),
            'can_report': user.has_group('industrial_eam.group_technician') or user.has_group('industrial_oee.group_oee_user'),
            'updated': fields.Datetime.to_string(fields.Datetime.context_timestamp(self, fields.Datetime.now()))[:16]}

    @api.model
    def _get_running_order(self, workcenter):
        workorder = self.env['mrp.workorder'].search([('workcenter_id', '=', workcenter.id), ('state', '=', 'progress')], limit=1)
        return {'id': workorder.production_id.id, 'name': workorder.production_id.name, 'product': workorder.product_id.display_name,
                'operation': workorder.name, 'quantity': workorder.qty_production} if workorder else False

    @api.model
    def _get_point_series(self, machine, today, days=30):
        rows = {}
        for point, day, mean, high in self.env['industrial.reading'].with_context(tz=self.env.user.tz)._read_group(
                [('point_id', 'in', machine.point_ids.ids), ('date', '>=', fields.Datetime.to_datetime(today - timedelta(days=days - 1)))],
                ['point_id', 'date:day'], ['value:avg', 'value:max'], order='date:day'):
            rows.setdefault(point.id, []).append({'date': fields.Date.to_string(day), 'mean': mean, 'high': high})
        return [{'id': point.id, 'name': point.name, 'unit': point.unit, 'value': point.last_value, 'state': point.state,
                 'warning': point.warning_limit, 'critical': point.critical_limit, 'simulated': point.last_source == 'simulation',
                 'measured': bool(point.last_date), 'series': rows.get(point.id, [])} for point in machine.point_ids]

    @api.model
    def _get_machine_orders(self, machine):
        Order = self.env['industrial.work.order']
        kinds, states = (dict(Order._fields[name]._description_selection(self.env)) for name in ('order_type', 'state'))
        orders = Order.search([('equipment_id', '=', machine.id), ('state', 'not in', ('done', 'cancel'))], order='planned_start') \
            | Order.search([('equipment_id', '=', machine.id), ('state', '=', 'done')], order='finished_at desc', limit=6)
        return [{
            'id': order.id, 'name': order.name, 'title': order.title, 'kind': kinds[order.order_type], 'state': order.state,
            'state_label': states[order.state], 'overdue': order.is_overdue, 'downtime': order.downtime_hours, 'cost': order.maintenance_cost,
            'date': fields.Date.to_string((order.finished_at or order.planned_start or order.occurred_at).date()),
            'technician': order.technician_id.name or ''} for order in orders]
