import base64
import logging
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command

from ..tools.factory_model import DAY, MACHINES, SERVICE_HOURS, simulate

_logger = logging.getLogger(__name__)
DAYS = 120
BATCH_DAYS = 2  # one manufacturing order per line every two days
SCRAPPING = ('MIL-01', 'PRS-01', 'WLD-01')  # the defects of the other machines are reworked
STOPS = {'run': 'mrp.block_reason7', 'setup': 'mrp.block_reason2', 'material': 'mrp.block_reason0',
         'planned': 'industrial_oee.loss_planned_stop', 'service': 'industrial_oee.loss_planned_stop', 'breakdown': 'mrp.block_reason1'}
# name, operation, year, criticality (safety, production, quality, cost), hourly cost, measurement point, failures
PLANT = {
    'TRN-01': ('CNC Turning Center', 'Turning', 2019, '2453', 55, ('Spindle vibration', 'mm/s', 'max', 7.1), [('failure_bearing', 'BRG', 'wear'), ('failure_tool', None, 'setting')]),
    'MIL-01': ('CNC Milling Center', 'Milling', 2017, '3554', 65, ('Spindle vibration', 'mm/s', 'max', 7.1), [('failure_bearing', 'BRG', 'lubrication'), ('failure_bearing', 'BRG', 'wear'), ('failure_tool', None, 'wear')]),
    'WSH-01': ('Washing Station', 'Washing', 2015, '2322', 25, ('Pump motor temperature', '°C', 'max', 85.0), [('failure_drive', 'BLT', 'wear'), ('failure_leak', None, 'wear')]),
    'PRS-01': ('Hydraulic Press 160T', 'Forming', 2012, '5444', 60, ('Hydraulic pressure', 'bar', 'min', 120.0), [('failure_leak', 'SEA', 'wear'), ('failure_leak', 'SEA', 'wear'), ('failure_sensor', 'SEN', 'external')]),
    'WLD-01': ('Welding Robot', 'Welding', 2020, '4443', 50, ('Wire feeder current', 'A', 'max', 12.0), [('failure_motor', None, 'wear'), ('failure_setting', 'NOZ', 'setting')]),
    'ASM-01': ('Assembly Station', 'Assembly', 2018, '2322', 30, ('Conveyor motor temperature', '°C', 'max', 80.0), [('failure_sensor', 'SEN', 'external'), ('failure_drive', 'BLT', 'wear')]),
}
DRAWINGS = {'TRN-01': 'turning', 'MIL-01': 'milling', 'WSH-01': 'washing', 'PRS-01': 'press', 'WLD-01': 'robot', 'ASM-01': 'assembly'}
# name, cost, minimum, quantity left at the end of the history, supplier delay, machines, critical
PARTS = {
    'BRG': ('Spindle Bearing 7014', 185.0, 2, 4, 10, ('TRN-01', 'MIL-01'), True),
    'BLT': ('Drive Belt XPA 1250', 32.0, 3, 1, 5, ('WSH-01', 'ASM-01'), False),
    'SEA': ('Hydraulic Seal Kit 160T', 96.0, 2, 5, 14, ('PRS-01',), True),
    'SEN': ('Proximity Sensor M12', 41.0, 2, 6, 7, ('PRS-01', 'ASM-01'), True),
    'NOZ': ('Welding Nozzle Set', 18.0, 5, 12, 5, ('WLD-01',), False),
    'FLT': ('Coolant Filter', 14.0, 4, 9, 5, ('TRN-01', 'MIL-01'), False),
}
DEFECTS = {'TRN-01': 'defect_dimension', 'MIL-01': 'defect_dimension', 'WSH-01': 'defect_surface',
           'PRS-01': 'defect_burr', 'WLD-01': 'defect_crack', 'ASM-01': 'defect_surface'}


class IndustrialPlantDemo(models.AbstractModel):
    """Replays simulated raw events through the normal business workflows.

    Orders, stops, parts, inspections and repairs use the same methods as the
    screens; only the dates are then moved to the past.
    """
    _name = 'industrial.plant.demo'
    _description = 'Demonstration Plant Loader'

    @api.model
    def _load(self, days=DAYS, seed=2027):
        if self.env['industrial.line'].with_context(active_test=False).search_count([('code', 'in', ('L1', 'L2'))]):
            raise UserError(_("The demonstration plant is already loaded in this database."))
        # The replayed events are in the past: nobody may be notified by email about them.
        self = self.with_context(
            tracking_disable=True, mail_create_nosubscribe=True, mail_notrack=True, mail_activity_quick_update=True,
            mail_auto_subscribe_no_notify=True, skip_performance=True)
        self.env['res.config.settings'].create({'group_mrp_routings': True}).execute()
        self.env['ir.config_parameter'].set_param('industrial.demonstration_data', '1')
        history = simulate(days, seed)
        plant = self._create_plant(history)
        today = fields.Date.context_today(self)
        for index, events in enumerate(history):
            day = today - timedelta(days=days - index)
            if index % BATCH_DAYS == 0:
                for line, product in plant['products'].items():
                    self._replay_order(plant, day, history[index:index + BATCH_DAYS], line, product)
            self._replay_day(plant, day, events)
            if index % 15 == 14:
                self.env.flush_all()
                _logger.info("Demonstration plant: %s/%s days loaded", index + 1, days)
        _logger.info("Demonstration plant: history loaded, sales and analysis follow")
        self._create_sales(plant, today, days)
        self.env.flush_all()
        _logger.info("Demonstration plant: sales loaded")
        self._create_current_work(plant, today)
        workcenters = self.env['mrp.workcenter'].concat(*plant['workcenters'].values())
        self.env['oee.engine']._compute_records(workcenters, today - timedelta(days=days), today)
        self.env['oee.engine']._evaluate(workcenters)
        _logger.info("Demonstration plant: OEE calculated")
        histories = self.env['industrial.machine.history']._load()
        if days >= 60:
            self.env['industrial.prediction.model']._train(histories)
        # The past values were stored without evaluation: judge the present ones.
        self.env['industrial.measurement.point'].concat(*plant['points'].values())._evaluate()
        self.env['industrial.health.snapshot']._refresh(histories)
        self.env['industrial.recommendation']._generate(histories)
        self.env['industrial.alert.service']._run_rules()
        return workcenters

    # -- master data -------------------------------------------------------
    @api.model
    def _create_plant(self, history):
        env, company = self.env, self.env.company
        zone = env.context.get('tz') or env.user.tz or 'UTC'
        calendar = env['resource.calendar'].create({
            'name': 'Plant - 3 shifts, 7 days', 'tz': zone, 'company_id': company.id,
            'attendance_ids': [Command.clear()] + [Command.create({
                'name': name, 'dayofweek': str(day), 'hour_from': start, 'hour_to': start + 8, 'day_period': 'afternoon' if start == 16 else 'morning'})
                for day in range(7) for name, start in (('Night', 0), ('Morning', 8), ('Evening', 16))]})
        env['industrial.shift'].create([{'name': name, 'calendar_id': calendar.id, 'hour_from': start, 'hour_to': start + 8}
                                        for name, start in (('Night', 0), ('Morning', 8), ('Evening', 16))])
        plant = {'zone': zone, 'users': self._create_users(), 'counters': {}}
        users = plant['users']
        lines = env['industrial.line'].create([
            {'name': 'Machining Line', 'code': 'L1', 'sequence': 1}, {'name': 'Forming and Assembly Line', 'code': 'L2', 'sequence': 2}])
        plant['lines'] = dict(zip(('L1', 'L2'), lines))
        team = plant['team'] = env['maintenance.team'].create({
            'name': 'Plant Maintenance', 'hourly_cost': 38.0, 'member_ids': [Command.set([users['technician1'].id, users['technician2'].id])]})
        category = env['maintenance.equipment.category'].create({'name': 'Production Machines'})
        units = env['maintenance.equipment.category'].create({'name': 'Machine Units'})
        plant.update(workcenters={}, machines={}, points={}, plans={}, parts={})
        for key, (name, cost, minimum, left, delay, machines, critical) in PARTS.items():
            plant['parts'][key] = env['product.product'].create({
                'name': name, 'default_code': f'SP-{key}', 'detailed_type': 'product', 'standard_price': cost, 'is_spare_part': True,
                'sale_ok': False, 'seller_ids': [Command.create({'partner_id': self._supplier().id, 'price': cost, 'delay': delay})]})
            # Odoo's scheduler deletes the manual rules created by the system user.
            env['stock.warehouse.orderpoint'].with_user(env.ref('base.user_admin')).sudo().create({
                'product_id': plant['parts'][key].id, 'product_min_qty': minimum, 'product_max_qty': 3 * minimum, 'trigger': 'manual'})
        for sequence, (code, spec) in enumerate(MACHINES.items()):
            name, _operation, year, levels, cost, measure, _failures = PLANT[code]
            workcenter = plant['workcenters'][code] = env['mrp.workcenter'].create({
                'name': name, 'code': code, 'resource_calendar_id': calendar.id, 'line_id': plant['lines'][spec['line']].id,
                'costs_hour': cost, 'oee_target': 85.0, 'oee_alert_threshold': 70.0})
            technician = users['technician1' if spec['line'] == 'L1' else 'technician2']
            machine = plant['machines'][code] = env['maintenance.equipment'].create({
                'name': name, 'asset_code': code, 'serial_no': f'DEMO-{code}-{year}', 'workcenter_id': workcenter.id, 'category_id': category.id,
                'maintenance_team_id': team.id, 'technician_user_id': technician.id, 'flow_sequence': 10 * (sequence % 3 + 1), 'drawing': DRAWINGS[code],
                'manufacturer': 'Fictitious Machine Builder', 'model': f'{code[:3]}-{year % 100}00', 'location': plant['lines'][spec['line']].name,
                'installation_date': f'{year}-03-15', 'effective_date': f'{year}-02-01', 'expected_life_years': 15, 'cost': 1000.0 * cost * 3,
                'lifecycle_state': 'ageing' if year <= 2012 else 'operation',
                **dict(zip(('crit_safety', 'crit_production', 'crit_quality', 'crit_cost'), levels)),
                'spec_ids': [Command.create({'name': 'Rated cycle time', 'value': str(spec['cycle']), 'unit': 'min/part'}),
                             Command.create({'name': 'Power', 'value': str(cost // 3), 'unit': 'kW'})],
                'part_ids': [Command.create({'product_id': plant['parts'][key].id, 'is_critical': part[6]})
                             for key, part in PARTS.items() if code in part[5]]})
            label, unit, direction, critical = measure
            warning = critical * 0.8 if direction == 'max' else critical / 0.8
            plant['points'][code] = env['industrial.measurement.point'].create({
                'name': label, 'code': f'{code}-1', 'equipment_id': machine.id, 'unit': unit, 'direction': direction,
                'warning_limit': warning, 'critical_limit': critical, 'range_max': critical * 4})
            plant['plans'][code] = env['industrial.maintenance.plan'].create({
                'name': f'Periodic service {code}', 'equipment_id': machine.id, 'trigger': 'run_hours', 'interval_hours': SERVICE_HOURS,
                'team_id': team.id, 'technician_id': technician.id, 'planned_hours': 1.0,
                'instruction': '<p>Lock out and tag out the machine before opening the guards.</p>',
                'task_ids': [Command.create({'name': task}) for task in ('Lock out the machine', 'Clean and lubricate', 'Check fixings and leaks', 'Test run')],
                'part_ids': [Command.create({'product_id': plant['parts']['FLT'].id})] if code in PARTS['FLT'][5] else []})
        env['industrial.maintenance.plan'].create({
            'name': 'Inspection on abnormal vibration', 'equipment_id': plant['machines']['TRN-01'].id, 'trigger': 'condition',
            'point_id': plant['points']['TRN-01'].id, 'team_id': team.id, 'technician_id': users['technician1'].id,
            'task_ids': [Command.create({'name': task}) for task in ('Measure the vibration by hand', 'Check the spindle bearing')]})
        for parent, name in (('MIL-01', 'Spindle Unit'), ('MIL-01', 'Coolant Unit'), ('PRS-01', 'Hydraulic Power Unit')):
            env['maintenance.equipment'].create({
                'name': name, 'asset_code': f"{parent}-{name.split()[0][:3].upper()}", 'category_id': units.id,
                'parent_id': plant['machines'][parent].id, 'maintenance_team_id': team.id})
        plant['machines']['PRS-01'].document_ids = env['ir.attachment'].create({
            'name': 'PRS-01 lockout procedure (demonstration).txt', 'res_model': 'maintenance.equipment', 'res_id': plant['machines']['PRS-01'].id,
            'datas': base64.b64encode(b'DEMONSTRATION DOCUMENT\n1. Stop the press. 2. Open and lock the main switch. 3. Release the hydraulic pressure. 4. Check that the pressure is zero.\n')})
        self._create_products(plant, history)
        return plant

    @api.model
    def _create_users(self):
        """Role accounts without password: nobody can log in until an administrator sets one."""
        groups = {
            'technician1': ('Technician 1 (demo)', 'industrial_eam.group_technician'), 'technician2': ('Technician 2 (demo)', 'industrial_eam.group_technician'),
            'maintenance': ('Maintenance Manager (demo)', 'industrial_eam.group_maintenance_manager'),
            'production': ('Production Manager (demo)', 'industrial_oee.group_oee_manager'),
            'quality': ('Quality Manager (demo)', 'industrial_quality.group_quality_manager'),
            'inventory': ('Inventory Manager (demo)', 'industrial_eam.group_inventory_manager'),
            'viewer': ('Management Viewer (demo)', 'industrial_oee.group_industrial_viewer'), 'gateway': ('Machine Gateway (demo)', 'industrial_twin.group_gateway')}
        return {login: self.env['res.users'].with_context(no_reset_password=True).create({
            'name': name, 'login': f'demo.{login}', 'tz': self.env.context.get('tz') or self.env.user.tz,
            'notification_type': 'inbox',  # fictitious people have no mailbox
            'groups_id': [Command.set([self.env.ref('base.group_user').id, self.env.ref(group).id,
                                       self.env.ref('mail.group_mail_notification_type_inbox').id])]}) for login, (name, group) in groups.items()}

    @api.model
    def _supplier(self):
        supplier = self.env['res.partner'].search([('ref', '=', 'DEMO-SUPPLIER')], limit=1)
        return supplier or self.env['res.partner'].create({'name': 'Industrial Supplies (demo)', 'is_company': True, 'supplier_rank': 1, 'ref': 'DEMO-SUPPLIER'})

    @api.model
    def _create_products(self, plant, history):
        env, stock = self.env, self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)], limit=1).lot_stock_id
        blank = env['product.product'].create({
            'name': 'Steel Blank S355', 'default_code': 'RM-S355', 'detailed_type': 'product', 'standard_price': 6.5, 'sale_ok': False})
        manufacture = env.ref('mrp.route_warehouse0_manufacture')
        shaft, bracket = env['product.product'].create([
            {'name': 'Pump Shaft PS-40', 'default_code': 'FG-PS40', 'detailed_type': 'product', 'list_price': 62.0, 'standard_price': 31.0,
             'purchase_ok': False, 'route_ids': [Command.set(manufacture.ids)]},
            {'name': 'Mounting Bracket MB-25', 'default_code': 'FG-MB25', 'detailed_type': 'product', 'list_price': 38.0, 'standard_price': 19.0,
             'purchase_ok': False, 'route_ids': [Command.set(manufacture.ids)]}])
        plant.update(blank=blank, products={'L1': shaft, 'L2': bracket}, boms={}, stock=stock)
        for line, product in plant['products'].items():
            plant['boms'][line] = env['mrp.bom'].create({
                'product_tmpl_id': product.product_tmpl_id.id, 'product_qty': 1.0, 'bom_line_ids': [Command.create({'product_id': blank.id, 'product_qty': 1.0})],
                'operation_ids': [Command.create({'name': PLANT[code][1], 'workcenter_id': plant['workcenters'][code].id, 'sequence': 10 * i, 'time_mode': 'manual',
                                                  'time_cycle_manual': spec['cycle'] * 1.1, 'ideal_cycle_time': spec['cycle']})
                                  for i, (code, spec) in enumerate(MACHINES.items()) if spec['line'] == line]})
        plant['quality'] = env['industrial.quality.point'].create([
            {'name': 'Shaft diameter', 'product_id': shaft.id, 'workcenter_id': plant['workcenters']['MIL-01'].id, 'unit': 'mm', 'target': 40.0,
             'tolerance_min': 39.95, 'tolerance_max': 40.05, 'sample_size': 5, 'instruction': 'Measure five shafts with the micrometer and enter the mean.'},
            {'name': 'Weld seam', 'product_id': bracket.id, 'workcenter_id': plant['workcenters']['WLD-01'].id, 'check_type': 'visual', 'sample_size': 8,
             'instruction': 'Look for cracks and porosity on eight brackets.'}])
        quantities = {blank: sum(sum(day['quantity'].values()) for day in history) + 5000}
        used = self._count_parts(history)
        quantities.update({plant['parts'][key]: used.get(key, 0) + part[3] for key, part in PARTS.items()})
        env['stock.quant'].with_context(inventory_mode=True).create([
            {'product_id': product.id, 'location_id': stock.id, 'inventory_quantity': quantity} for product, quantity in quantities.items()]).action_apply_inventory()

    @api.model
    def _failure(self, code, events):
        failures = PLANT[code][6]
        return failures[int(events['cause'] * len(failures))]

    @api.model
    def _count_parts(self, history):
        used = {}
        for day in history:
            for code in MACHINES:
                kinds = {kind for _start, _stop, kind in day[code]['events']}
                keys = ([self._failure(code, day[code])[1]] if 'breakdown' in kinds else []) + (['FLT'] if 'service' in kinds and code in PARTS['FLT'][5] else [])
                for key in filter(None, keys):
                    used[key] = used.get(key, 0) + 1
        return used

    # -- history -----------------------------------------------------------
    @api.model
    def _replay_day(self, plant, day, events):
        for code in MACHINES:
            midnight = plant['workcenters'][code]._to_utc(day)
            point = plant['points'][code]
            readings = []
            for index, level in enumerate(events[code]['levels']):
                value = point.critical_limit * level if point.direction == 'max' else point.critical_limit / level
                readings.append({'point_id': point.id, 'value': round(value, 2), 'source': 'simulation',
                                 'date': midnight + timedelta(minutes=240 + 480 * index)})
            self.env['industrial.reading'].with_context(skip_evaluation=True).create(readings)
            for start, stop, kind in events[code]['events']:
                begin, end = midnight + timedelta(minutes=start), midnight + timedelta(minutes=stop)
                if kind == 'service':
                    self._replay_service(plant, code, begin, end)
                elif kind == 'breakdown':
                    self._replay_breakdown(plant, code, begin, end, events[code])

    @api.model
    def _replay_order(self, plant, day, batch, line, product):
        codes = [code for code, spec in MACHINES.items() if spec['line'] == line]
        quantity = sum(events['quantity'][line] for events in batch)
        rejects = {code: sum(events[code]['rejects'] for events in batch) for code in codes}
        production = self.env['mrp.production'].create({
            'product_id': product.id, 'product_qty': quantity, 'bom_id': plant['boms'][line].id, 'origin': 'Demonstration'})
        production.action_confirm()
        production.action_assign()
        production.qty_producing = quantity
        production._set_qty_producing()
        begin = plant['workcenters'][codes[0]]._to_utc(day)
        finish = begin + timedelta(minutes=DAY * len(batch))
        good = quantity
        for workorder in production.workorder_ids:
            code = workorder.workcenter_id.code
            self.env['mrp.workcenter.productivity'].create([{
                'workorder_id': workorder.id, 'workcenter_id': workorder.workcenter_id.id, 'loss_id': self.env.ref(STOPS[kind]).id,
                'date_start': begin + timedelta(minutes=DAY * offset + start), 'date_end': begin + timedelta(minutes=DAY * offset + stop)}
                for offset, events in enumerate(batch) for start, stop, kind in events[code]['events']])
            workorder.qty_produced = good
            if code in SCRAPPING:
                good -= rejects[code]
            else:
                workorder.oee_defect_qty = rejects[code]
        self._replay_inspections(plant, production, batch[-1], finish)
        production.with_context(skip_backorder=True).button_mark_done()
        if production.state != 'done':
            raise UserError(_("Manufacturing order %s could not be completed.", production.name))
        for workorder in production.workorder_ids:
            code = workorder.workcenter_id.code
            if rejects[code] and code in SCRAPPING:
                scrap = self.env['stock.scrap'].create({
                    'product_id': product.id, 'product_uom_id': product.uom_id.id, 'scrap_qty': rejects[code],
                    'production_id': production.id, 'workorder_id': workorder.id, 'location_id': production.location_dest_id.id,
                    'origin': production.name, 'defect_type_id': self.env.ref(f'industrial_quality.{DEFECTS[code]}').id})
                scrap.do_scrap()
                scrap.date_done = finish
                scrap.move_ids.write({'date': finish})
        self._replay_dispositions(plant, production, day + timedelta(days=len(batch) - 1))
        (production.move_raw_ids | production.move_finished_ids).write({'date': finish})
        production.workorder_ids.with_context(bypass_duration_calculation=True).write({'date_start': begin, 'date_finished': finish})
        production.with_context(force_date=True).write({'date_start': begin, 'date_finished': finish})

    @api.model
    def _replay_inspections(self, plant, production, events, finish):
        for inspection in production.inspection_ids:
            if inspection.check_type == 'measure':
                deviation = events['MIL-01']['deviation']
                inspection.measure = 40.0 + 0.016 * deviation
                bad = not inspection.point_id.tolerance_min <= inspection.measure <= inspection.point_id.tolerance_max
            else:
                bad = events['WLD-01']['deviation'] + 40 * events['WLD-01']['reject_rate'] > 2.8
            if bad:
                defect = 'defect_dimension' if inspection.check_type == 'measure' else 'defect_crack'
                inspection.write({'rejected_qty': 2, 'defect_type_id': self.env.ref(f'industrial_quality.{defect}').id})
            inspection.with_user(plant['users']['production']).sudo()._record_result(finish - timedelta(minutes=30))

    @api.model
    def _replay_dispositions(self, plant, production, day):
        recent = day >= fields.Date.context_today(self) - timedelta(days=4)
        for record in production.inspection_ids.nonconformity_id:
            record.write({'user_id': plant['users']['quality'].id, 'disposition': 'rework' if record.workcenter_id.code == 'MIL-01' else 'scrap'})
            if recent:
                continue
            record.action_apply_disposition()
            record.write({'root_cause': 'Spindle vibration' if record.workcenter_id.code == 'MIL-01' else 'Worn welding nozzle',
                          'action_ids': [Command.create({
                              'name': 'Check the vibration trend before each batch' if record.workcenter_id.code == 'MIL-01' else 'Change the nozzle every week',
                              'user_id': plant['users']['quality'].id, 'date_deadline': day + timedelta(days=7)})]})
            record.action_ids.action_complete()
            record.action_ids.date_done = min(day + timedelta(days=5), fields.Date.context_today(self))
            record.action_close()

    @api.model
    def _replay_service(self, plant, code, begin, end):
        plan = plant['plans'][code]
        order = self.env['industrial.work.order'].create({**plan._prepare_order(), 'planned_start': begin})
        self._execute(order, begin, end, {'FLT': 1} if code in PARTS['FLT'][5] else {}, plant)

    @api.model
    def _replay_breakdown(self, plant, code, begin, end, events):
        machine, workcenter = plant['machines'][code], plant['workcenters'][code]
        mode, part, cause = self._failure(code, events)
        mode = self.env.ref(f'industrial_eam.{mode}')
        log = self.env['mrp.workcenter.productivity'].search([
            ('workcenter_id', '=', workcenter.id), ('date_start', '=', begin), ('loss_id.is_breakdown', '=', True)])
        log.description = mode.name
        title = f'{mode.name} on {machine.name}'
        order = self.env['industrial.work.order'].create({
            'title': title, 'equipment_id': machine.id, 'order_type': 'corrective', 'technician_id': machine.technician_user_id.id,
            'planned_start': begin, 'planned_hours': 2.0, 'occurred_at': begin, 'downtime_log_id': log.id, 'failure_mode_id': mode.id,
            'root_cause': cause, 'description': 'Simulated breakdown.', 'corrective_action': 'Part replaced and machine tested.' if part else 'Adjusted and tested.'})
        day = fields.Datetime.context_timestamp(self, begin).date()
        alert = self.env['oee.alert'].create({
            'title': title, 'alert_type': 'breakdown', 'severity': '1_critical' if machine.criticality in ('a', 'b') else '2_warning',
            'equipment_id': machine.id, 'workcenter_id': workcenter.id, 'date': day, 'rule_key': f'breakdown:{machine.id}',
            'maintenance_request_id': order.request_id.id, 'user_id': machine.technician_user_id.id, 'recommendation': 'Simulated breakdown.'})
        minutes = (end - begin).total_seconds() / 60
        self._execute(order, begin + timedelta(minutes=0.2 * minutes), end, {part: 1} if part else {}, plant)
        alert.write({'acknowledged_by_id': machine.technician_user_id.id, 'acknowledged_at': begin + timedelta(minutes=0.1 * minutes),
                     'resolved_date': day, 'resolved_at': end})

    @api.model
    def _execute(self, order, begin, end, parts, plant):
        known = order.part_ids.product_id
        order.part_ids = [Command.create({'product_id': plant['parts'][key].id, 'planned_qty': quantity})
                          for key, quantity in parts.items() if plant['parts'][key] not in known]
        order._start(begin)
        order.task_ids.is_done = True
        order._finish(end)
        if order.picking_id:
            order.picking_id.move_ids.write({'date': end})
            order.picking_id.date_done = end

    # -- sales and present situation -----------------------------------------
    @api.model
    def _create_sales(self, plant, today, days):
        """Ten framework orders delivered from the stock produced."""
        customers = self.env['res.partner'].create([
            {'name': 'Hydro Pumps Company (demo)', 'is_company': True, 'customer_rank': 1},
            {'name': 'Motor Drives Company (demo)', 'is_company': True, 'customer_rank': 1}])
        for index in range(10):
            product = plant['products']['L1' if index % 2 == 0 else 'L2']
            produced = product.with_context(location=plant['stock'].id).qty_available
            quantity = int(produced / (5 - index // 2) * 0.97) if index < 9 else int(produced * 0.95)
            date = fields.Datetime.now() - timedelta(days=days - (index + 1) * days / 10.5)
            sale = self.env['sale.order'].create({
                'partner_id': customers[index % 2].id, 'date_order': date - timedelta(days=5),
                'order_line': [Command.create({'product_id': product.id, 'product_uom_qty': quantity})]})
            sale.action_confirm()
            sale.write({'date_order': date - timedelta(days=5)})
            picking = sale.picking_ids
            picking.action_assign()
            for move in picking.move_ids:
                move.write({'quantity': move.product_uom_qty, 'picked': True})
            picking._action_done()
            picking.date_done = date
            picking.move_ids.write({'date': date})

    @api.model
    def _create_current_work(self, plant, today):
        """Production running now, and a few maintenance orders to plan."""
        now = fields.Datetime.now().replace(second=0)
        productive = self.env.ref(STOPS['run'])
        for line, product in plant['products'].items():
            codes = [code for code, spec in MACHINES.items() if spec['line'] == line]
            midnight = plant['workcenters'][codes[0]]._to_utc(today)
            minutes = max((now - midnight).total_seconds() / 60, 1)
            cycle = max(MACHINES[code]['cycle'] for code in codes)
            production = self.env['mrp.production'].create({
                'product_id': product.id, 'product_qty': int(0.85 * DAY / cycle), 'bom_id': plant['boms'][line].id, 'origin': 'Demonstration',
                'date_deadline': midnight + timedelta(days=1)})
            production.action_confirm()
            production.action_assign()
            for workorder in production.workorder_ids:
                base = {'workorder_id': workorder.id, 'workcenter_id': workorder.workcenter_id.id, 'loss_id': productive.id}
                self.env['mrp.workcenter.productivity'].create([
                    {**base, 'date_start': midnight, 'date_end': now}, {**base, 'date_start': now}])
            production.workorder_ids.write({'state': 'progress'})
            production.with_context(force_date=True).write({'date_start': midnight})
            production.qty_producing = max(int(0.9 * minutes / cycle), 1)
        Order, users = self.env['industrial.work.order'], plant['users']
        overdue, waiting, planned = Order.create([
            {'title': 'Check the guards and the emergency stop', 'equipment_id': plant['machines']['ASM-01'].id, 'order_type': 'preventive',
             'technician_id': users['technician2'].id, 'planned_start': now - timedelta(days=2), 'planned_hours': 1.0},
            {'title': 'Replace the worn drive belts', 'equipment_id': plant['machines']['WSH-01'].id, 'order_type': 'condition',
             'technician_id': users['technician1'].id, 'planned_start': now + timedelta(days=2), 'planned_hours': 1.5,
             'part_ids': [Command.create({'product_id': plant['parts']['BLT'].id, 'planned_qty': 2})]},
            {'title': 'Replace the hydraulic hoses', 'equipment_id': plant['machines']['PRS-01'].id, 'order_type': 'preventive',
             'technician_id': users['technician2'].id, 'planned_start': now + timedelta(days=3), 'planned_hours': 3.0}])
        (overdue | waiting | planned).action_plan()
