import csv
from datetime import datetime, time, timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import file_open

DAYS = 20
SHIFTS = [(time(8, 0), time(12, 0)), (time(13, 0), time(17, 0))]
REASONS = {
    'breakdown': 'mrp.block_reason1',
    'setup': 'mrp.block_reason2',
    'material': 'mrp.block_reason0',
    'planned': 'industrial_oee.loss_planned_stop',
}


class OeeDemoLoader(models.AbstractModel):
    """Replays a 20-working-day history through the standard Odoo workflow.

    The history (demo/orders.csv and demo/stops.csv) only contains raw events:
    orders, rejects and stops. No KPI is stored in it.
    """
    _name = 'oee.demo.loader'
    _description = 'OEE Demonstration Data Loader'

    @api.model
    def _load(self):
        if self.env['mrp.workcenter'].with_context(active_test=False).search_count([('code', '=', 'WC-CNC')]):
            raise UserError(_("The demonstration scenario is already loaded in this database."))
        self = self.with_context(tracking_disable=True, mail_create_nosubscribe=True, mail_notrack=True)
        self._enable_workorders()
        plant = self._create_plant()
        days = self._get_working_days()
        stops = self._read_csv('stops.csv')
        for row in self._read_csv('orders.csv'):
            self._replay_order(row, plant, days, stops)
        self._create_service_history(plant, days)
        workcenters = plant['cnc'] | plant['press']
        engine = self.env['oee.engine']
        engine._compute_records(workcenters, days[0], fields.Date.today())
        engine._evaluate(workcenters)
        return workcenters

    # -- master data -------------------------------------------------------
    @api.model
    def _enable_workorders(self):
        self.env['res.config.settings'].create({'group_mrp_routings': True}).execute()

    @api.model
    def _create_plant(self):
        env, company = self.env, self.env.company
        calendar = env['resource.calendar'].create({
            'name': 'Plant - 1 shift 08:00-17:00',
            'tz': env.context.get('tz') or env.user.tz or company.resource_calendar_id.tz or 'UTC',
            'company_id': company.id,
        })
        cnc, press = env['mrp.workcenter'].create([
            {'name': 'CNC Milling Center', 'code': 'WC-CNC', 'resource_calendar_id': calendar.id,
             'costs_hour': 45.0, 'oee_target': 85.0, 'oee_alert_threshold': 70.0},
            # The press is paced by the CNC bottleneck: its realistic targets are lower.
            {'name': 'Hydraulic Press 160T', 'code': 'WC-PRS', 'resource_calendar_id': calendar.id,
             'costs_hour': 30.0, 'oee_target': 75.0, 'oee_alert_threshold': 55.0},
        ])
        category = env['maintenance.equipment.category'].create({'name': 'Production Machines'})
        env['maintenance.equipment'].create([
            {'name': '5-axis Milling Machine', 'serial_no': 'CNC-2019-014',
             'category_id': category.id, 'workcenter_id': cnc.id, 'location': 'Workshop A'},
            {'name': 'Hydraulic Press 160T', 'serial_no': 'PRS-2016-003',
             'category_id': category.id, 'workcenter_id': press.id, 'location': 'Workshop A'},
        ])
        atlas, meca = env['res.partner'].create([
            {'name': 'Atlas Pumps Industries', 'is_company': True, 'customer_rank': 1, 'city': 'Lyon'},
            {'name': 'MecaDrive Systems', 'is_company': True, 'customer_rank': 1, 'city': 'Toulouse'},
        ])
        mto = env.ref('stock.route_warehouse0_mto')
        mto.active = True
        routes = mto | env.ref('mrp.route_warehouse0_manufacture')
        Product = env['product.product']
        billet = Product.create({'name': 'Aluminium Billet AW-6082', 'default_code': 'RM-6082',
                                 'detailed_type': 'product', 'standard_price': 4.2, 'sale_ok': False})
        flange, bracket = Product.create([
            {'name': 'Machined Flange FL-80', 'default_code': 'FG-FL80', 'detailed_type': 'product',
             'list_price': 24.0, 'standard_price': 11.5, 'purchase_ok': False, 'route_ids': [(6, 0, routes.ids)]},
            {'name': 'Motor Bracket BR-45', 'default_code': 'FG-BR45', 'detailed_type': 'product',
             'list_price': 17.5, 'standard_price': 8.9, 'purchase_ok': False, 'route_ids': [(6, 0, routes.ids)]},
        ])
        for product, press_cycle, cnc_cycle in ((flange, 3.2, 3.4), (bracket, 2.5, 2.4)):
            env['mrp.bom'].create({
                'product_tmpl_id': product.product_tmpl_id.id, 'product_qty': 1.0,
                'bom_line_ids': [(0, 0, {'product_id': billet.id, 'product_qty': 1.0})],
                'operation_ids': [
                    (0, 0, {'name': 'Forming', 'workcenter_id': press.id, 'sequence': 10,
                            'time_cycle_manual': press_cycle * 1.15, 'ideal_cycle_time': press_cycle}),
                    (0, 0, {'name': 'CNC Machining', 'workcenter_id': cnc.id, 'sequence': 20,
                            'time_cycle_manual': cnc_cycle * 1.15, 'ideal_cycle_time': cnc_cycle}),
                ],
            })
        warehouse = env['stock.warehouse'].search([('company_id', '=', company.id)], limit=1)
        env['stock.quant'].with_context(inventory_mode=True).create({
            'product_id': billet.id, 'location_id': warehouse.lot_stock_id.id, 'inventory_quantity': 5000,
        }).action_apply_inventory()
        return {'cnc': cnc, 'press': press, 'atlas': atlas, 'meca': meca, 'flange': flange, 'bracket': bracket}

    @api.model
    def _get_working_days(self):
        """The last 20 weekdays before today, oldest first."""
        days, day = [], fields.Date.context_today(self)
        while len(days) < DAYS:
            day -= timedelta(days=1)
            if day.weekday() < 5:
                days.insert(0, day)
        return days

    @api.model
    def _read_csv(self, name):
        with file_open(f'industrial_oee/demo/{name}', 'r') as stream:
            return list(csv.DictReader(stream))

    # -- history -----------------------------------------------------------
    @api.model
    def _replay_order(self, row, plant, days, stops):
        first = int(row['start_day'])
        order_days = {first: days[first], first + 1: days[first + 1]}
        ordered = float(row['ordered_qty'])
        press_rejects, cnc_rejects = float(row['press_rejects']), float(row['cnc_rejects'])
        launched = ordered + press_rejects + cnc_rejects
        cnc, press = plant['cnc'], plant['press']
        begin = cnc._to_utc(days[first], time(8, 0))
        finish = cnc._to_utc(days[first + 1], time(17, 0))

        # Sale -> manufacturing order, generated by the MTO route
        sale = self.env['sale.order'].create({
            'partner_id': plant[row['customer']].id,
            'date_order': begin - timedelta(days=2),
            'order_line': [(0, 0, {'product_id': plant[row['product']].id, 'product_uom_qty': ordered})],
        })
        sale.action_confirm()
        sale.write({'date_order': begin - timedelta(days=2)})
        production = sale.mrp_production_ids
        if len(production) != 1:
            raise UserError(_("Sale order %s did not generate exactly one manufacturing order.", sale.name))

        # Production is launched with an allowance that covers the rejects
        self.env['change.production.qty'].create(
            {'mo_id': production.id, 'product_qty': launched}).change_prod_qty()
        production.action_assign()
        production.qty_producing = launched
        production._set_qty_producing()
        for workorder in production.workorder_ids:
            machine = 'cnc' if workorder.workcenter_id == cnc else 'press'
            self._log_times(workorder, machine, order_days, stops)
            workorder.qty_produced = launched - (press_rejects if machine == 'cnc' else 0.0)
        production.with_context(skip_backorder=True).button_mark_done()
        if production.state != 'done':
            raise UserError(_("Manufacturing order %s could not be completed.", production.name))

        for workorder in production.workorder_ids:
            quantity = cnc_rejects if workorder.workcenter_id == cnc else press_rejects
            scrap = self.env['stock.scrap'].create({
                'product_id': production.product_id.id, 'product_uom_id': production.product_uom_id.id,
                'scrap_qty': quantity, 'production_id': production.id, 'workorder_id': workorder.id,
                'location_id': production.location_dest_id.id, 'origin': production.name,
            })
            scrap.do_scrap()
            scrap.date_done = finish

        picking = sale.picking_ids
        picking.action_assign()
        for move in picking.move_ids:
            move.quantity = move.product_uom_qty
            move.picked = True
        picking._action_done()

        # Everything above happened "now": restore the historical dates
        picking.date_done = finish
        (production.move_raw_ids | production.move_finished_ids | picking.move_ids).write({'date': finish})
        production.workorder_ids.with_context(bypass_duration_calculation=True).write(
            {'date_start': begin, 'date_finished': finish})
        production.with_context(force_date=True).write({'date_start': begin, 'date_finished': finish})

    @api.model
    def _log_times(self, workorder, machine, order_days, stops):
        """Stops come from the CSV; the rest of each shift is logged as run time."""
        workcenter = workorder.workcenter_id
        productive = self.env.ref('mrp.block_reason7')
        values = []

        def add(begin, end, loss, description=False):
            values.append({
                'workorder_id': workorder.id, 'workcenter_id': workcenter.id, 'loss_id': loss.id,
                'date_start': begin, 'date_end': end, 'description': description,
            })

        for index, day in order_days.items():
            day_stops = sorted(
                (row for row in stops if int(row['day']) == index and row['workcenter'] == machine),
                key=lambda row: row['start'])
            for opening, closing in SHIFTS:
                cursor, shift_end = workcenter._to_utc(day, opening), workcenter._to_utc(day, closing)
                for row in day_stops:
                    begin = workcenter._to_utc(day, datetime.strptime(row['start'], '%H:%M').time())
                    if not cursor <= begin < shift_end:
                        continue
                    end = begin + timedelta(minutes=int(row['minutes']))
                    if begin > cursor:
                        add(cursor, begin, productive)
                    add(begin, end, self.env.ref(REASONS[row['reason']]), row['comment'])
                    cursor = end
                if cursor < shift_end:
                    add(cursor, shift_end, productive)
        self.env['mrp.workcenter.productivity'].create(values)

    @api.model
    def _create_service_history(self, plant, days):
        """One completed preventive service on the press, on the evening of day 18."""
        request = self.env['maintenance.request'].create({
            'name': 'Preventive service - hydraulic circuit',
            'equipment_id': plant['press'].equipment_ids.id,
            'maintenance_type': 'preventive', 'request_date': days[17],
            'schedule_date': plant['press']._to_utc(days[18], time(17, 0)), 'duration': 1.5,
        })
        request.stage_id = self.env['maintenance.stage'].search([('done', '=', True)], limit=1)
        request.close_date = days[18]
