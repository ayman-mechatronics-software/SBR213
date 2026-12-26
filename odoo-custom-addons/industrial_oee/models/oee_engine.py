import logging
from bisect import bisect_right
from collections import defaultdict
from datetime import datetime, time, timedelta

import pytz

from odoo import _, api, fields, models

from ..tools import oee_math
from .oee_alert import OEE_TYPES

_logger = logging.getLogger(__name__)


class OeeEngine(models.AbstractModel):
    """Turns standard Odoo production data into OEE records and alerts.

    Sources: resource.calendar (opening time), mrp.workcenter.productivity
    (stops and run time), mrp.workorder (quantities), mrp.routing.workcenter
    (rated cycle time) and stock.scrap (rejects).
    """
    _name = 'oee.engine'
    _description = 'OEE Computation Engine'

    # -- step 1: daily records ---------------------------------------------
    @api.model
    def _compute_records(self, workcenters, date_from, date_to):
        """Create or refresh one record per work center, active day and shift."""
        records = self.env['oee.record']
        for workcenter in workcenters:
            existing = {(record.date, record.shift_id.id): record for record in records.search([
                ('workcenter_id', '=', workcenter.id), ('date', '>=', date_from), ('date', '<=', date_to)])}
            for (day, shift_id), values in self._collect_days(workcenter, date_from, date_to).items():
                record = existing.pop((day, shift_id), None)
                if record:
                    record.write(values)
                else:
                    record = records.create({'workcenter_id': workcenter.id, 'date': day, 'shift_id': shift_id, **values})
                records |= record
            # Days whose source logs were deleted no longer have a meaning.
            for stale in existing.values():
                stale.unlink()
        return records

    @api.model
    def _collect_days(self, workcenter, date_from, date_to):
        logs = self.env['mrp.workcenter.productivity'].search([
            ('workcenter_id', '=', workcenter.id),
            ('date_start', '<', workcenter._to_utc(date_to + timedelta(days=1))),
            '|', ('date_end', '>', workcenter._to_utc(date_from)),
            # A stop still running counts up to now; running production counts once logged.
            '&', '&', ('date_end', '=', False), ('loss_type', 'not in', ('productive', 'performance')),
            ('loss_id.is_planned_stop', '=', False),
        ])
        shifts = self.env['industrial.shift'].search([('calendar_id', '=', workcenter.resource_calendar_id.id)])
        now = fields.Datetime.now()
        output = self._get_workorder_output(logs.workorder_id)
        windows, day = [], date_from
        while day <= date_to:
            windows += [(day, shift.id, start, stop) for shift, start, stop in self._get_windows(workcenter, day, shifts)]
            day += timedelta(days=1)
        starts = [window[2] for window in windows]
        log_ids = defaultdict(list)
        for log in logs:
            index = max(bisect_right(starts, log.date_start) - 1, 0)
            while index < len(windows) and starts[index] < (log.date_end or now):
                if log.date_start < windows[index][3]:
                    log_ids[index].append(log.id)
                index += 1
        calendar = self._get_calendar_intervals(workcenter, starts[0], max(windows[-1][3], now))
        return {
            (day, shift_id): self._collect_day(workcenter, logs.browse(log_ids[index]), output, start, stop, calendar)
            for index, (day, shift_id, start, stop) in enumerate(windows) if log_ids[index]}

    @api.model
    def _get_calendar_intervals(self, workcenter, start, stop):
        """Opening intervals of the work center in UTC, leaves deducted, read once per computation."""
        resource = workcenter.resource_id
        intervals = workcenter.resource_calendar_id._work_intervals_batch(
            pytz.utc.localize(start), pytz.utc.localize(stop), resources=resource)[resource.id]
        return [(begin.astimezone(pytz.utc).replace(tzinfo=None), end.astimezone(pytz.utc).replace(tzinfo=None))
                for begin, end, _records in intervals]

    @api.model
    def _get_windows(self, workcenter, day, shifts):
        """Partition a day: [(shift, start, stop)] in UTC, one window without shift."""
        begin, end = workcenter._to_utc(day), workcenter._to_utc(day + timedelta(days=1))
        if not shifts:
            return [(shifts, begin, end)]
        bounds = [begin]
        for shift in shifts[1:]:
            minutes = round(shift.hour_from * 60)
            bounds.append(workcenter._to_utc(day, time(minutes // 60, minutes % 60)))
        return list(zip(shifts, bounds, bounds[1:] + [end]))

    @api.model
    def _collect_day(self, workcenter, logs, output, start, stop, calendar):
        """Time cascade of one window. Logs crossing its limits are clipped."""
        def calendar_minutes(begin, end):
            first = max(bisect_right(calendar, (begin, datetime.max)) - 1, 0)
            total = 0.0
            for opening, closing in calendar[first:]:
                if opening >= end:
                    break
                total += max((min(closing, end) - max(opening, begin)).total_seconds(), 0.0)
            return total / 60.0

        times = defaultdict(float)
        minutes_by_workorder = defaultdict(float)
        overtime = 0.0
        now = fields.Datetime.now()
        for log in logs:
            begin, end = max(log.date_start, start), min(log.date_end or now, stop)
            productive = log.loss_type in ('productive', 'performance')
            # Same rule as Odoo: a stop only counts during the opening hours.
            minutes = round((end - begin).total_seconds() / 60.0 if productive else calendar_minutes(begin, end), 2)
            if productive:
                times['logged_run_time'] += minutes
                overtime += max(minutes - calendar_minutes(begin, end), 0.0)
                minutes_by_workorder[log.workorder_id] += minutes
            elif log.loss_id.is_planned_stop:
                times['planned_stop_time'] += minutes
            elif log.loss_id.is_breakdown:
                times['breakdown_time'] += minutes
            else:
                times['other_stop_time'] += minutes

        totals = defaultdict(float)
        for workorder, minutes in minutes_by_workorder.items():
            if not workorder or not output[workorder]['run_minutes']:
                continue
            # A work order lasting several days is spread pro rata to its run time.
            share = minutes / output[workorder]['run_minutes']
            quantity = output[workorder]['quantity'] * share
            good = output[workorder]['good'] * share
            totals['produced_qty'] += quantity
            totals['good_qty'] += good
            totals['ideal_time'] += quantity * output[workorder]['cycle']
            totals['valuable_time'] += good * output[workorder]['cycle']
        keys = ('planned_stop_time', 'breakdown_time', 'other_stop_time', 'logged_run_time')
        return {
            **{key: times[key] for key in keys},
            # The current day is only open until now.
            'opening_time': calendar_minutes(start, max(start, min(stop, now))) + overtime,
            'produced_qty': totals['produced_qty'],
            'good_qty': totals['good_qty'],
            'scrap_qty': totals['produced_qty'] - totals['good_qty'],
            'ideal_time': totals['ideal_time'],
            'valuable_time': totals['valuable_time'],
            'workorder_ids': [fields.Command.set(logs.workorder_id.ids)],
        }

    @api.model
    def _get_workorder_output(self, workorders):
        """Quantities (in product unit), rated minutes per unit and run minutes."""
        output = {}
        for workorder in workorders:
            product = workorder.product_id
            uom = workorder.production_id.product_uom_id
            quantity = workorder.qty_produced or (
                workorder.qty_producing if workorder.state == 'progress' else 0.0)
            quantity = uom._compute_quantity(quantity, product.uom_id)
            rejected = sum(
                scrap.product_uom_id._compute_quantity(scrap.scrap_qty, product.uom_id)
                for scrap in workorder.scrap_ids
                if scrap.state == 'done' and scrap.product_id == product)
            rejected += uom._compute_quantity(workorder.oee_defect_qty, product.uom_id)
            output[workorder] = {
                'quantity': quantity,
                'good': max(quantity - rejected, 0.0),
                'cycle': self._get_minutes_per_unit(workorder),
                'run_minutes': sum(workorder.time_ids.filtered(
                    lambda l: l.date_end and l.loss_type in ('productive', 'performance')).mapped('duration')),
            }
        return output

    @api.model
    def _get_minutes_per_unit(self, workorder):
        operation, workcenter = workorder.operation_id, workorder.workcenter_id
        if operation:
            cycle = operation.ideal_cycle_time or operation.time_cycle_manual
            return cycle / (workcenter._get_capacity(workorder.product_id) or 1.0)
        # Manual work order without routing: rely on its planned duration.
        quantity = workorder.production_id.product_uom_id._compute_quantity(
            workorder.qty_production, workorder.product_id.uom_id)
        setup = workcenter._get_expected_duration(workorder.product_id)
        return max(workorder.duration_expected - setup, 0.0) / quantity if quantity else 0.0

    # -- step 2: decision rules --------------------------------------------
    @api.model
    def _evaluate(self, workcenters, date_to=None):
        """Raise or refresh alerts, then create the maintenance requests."""
        alerts = self.env['oee.alert']
        for workcenter in workcenters:
            today = date_to or workcenter._get_local_today()
            for values in (self._check_oee(workcenter, today), self._check_reliability(workcenter, today)):
                if values:
                    alerts |= self._raise_alert(workcenter, today, values)
        return alerts

    @api.model
    def _check_oee(self, workcenter, today):
        """Rolling OEE under the threshold: name the factor to work on."""
        date_from = today - timedelta(days=workcenter.oee_window_days - 1)
        last_resolved = self.env['oee.alert'].search([
            ('workcenter_id', '=', workcenter.id), ('state', '=', 'done'),
            ('alert_type', 'in', OEE_TYPES)], order='resolved_date desc', limit=1).resolved_date
        if last_resolved:
            # Days before the corrective action must not raise the same alert again.
            date_from = max(date_from, last_resolved + timedelta(days=1))
        totals = workcenter._get_oee_totals(date_from, today)
        threshold = workcenter.oee_alert_threshold
        if not totals['count'] or totals['oee'] >= threshold:
            return False
        factor = oee_math.dominant_loss(
            totals['loading'], totals['run'], totals['ideal'], totals['valuable'])
        actions = {
            'availability': _("Downtime is the main loss: inspect the equipment and treat the first causes of the loss Pareto."),
            'performance': _("Speed is the main loss: check feeds, tool wear and undeclared micro-stops."),
            'quality': _("Rejects are the main loss: check the process settings and the material batch."),
        }
        return {
            'alert_type': factor,
            'title': _("OEE of %(name)s at %(oee).1f %%", name=workcenter.name, oee=totals['oee']),
            'severity': '1_critical' if totals['oee'] < threshold - 10 else '2_warning',
            'value': totals['oee'], 'threshold': threshold, 'value_unit': '%',
            'recommendation': _(
                "OEE %(oee).1f %% from %(start)s to %(end)s (threshold %(threshold).0f %%). "
                "Availability %(a).1f %%, performance %(p).1f %%, quality %(q).1f %%. %(action)s",
                oee=totals['oee'], start=date_from, end=today, threshold=threshold,
                a=totals['availability'], p=totals['performance'], q=totals['quality'],
                action=actions[factor]),
        }

    @api.model
    def _check_reliability(self, workcenter, today):
        """Run hours beyond the interval that keeps the target reliability."""
        figures = workcenter._get_reliability(today)
        interval, hours = figures['interval'], figures['hours_since']
        if not interval or hours < interval:
            return False
        return {
            'alert_type': 'reliability',
            'title': _("Preventive maintenance due on %s", workcenter.name),
            'severity': '1_critical' if hours >= 1.5 * interval else '2_warning',
            'value': hours, 'threshold': interval, 'value_unit': 'h',
            'recommendation': _(
                "%(hours).1f h run since the last service for a preventive interval of %(interval).1f h. "
                "MTBF %(mtbf).1f h over %(count)d failures, MTTR %(mttr).2f h. "
                "Estimated reliability now %(now).0f %%, target %(target).0f %%.",
                hours=hours, interval=interval, mtbf=figures['mtbf'], count=figures['failures'],
                mttr=figures['mttr'], now=figures['reliability_now'], target=workcenter.reliability_target),
        }

    @api.model
    def _raise_alert(self, workcenter, today, values):
        """Keep a single active alert per work center and per decision rule."""
        rule = 'reliability' if values['alert_type'] == 'reliability' else 'oee'
        alert = self.env['oee.alert']._raise_event(f'{rule}:{workcenter.id}', {
            **values, 'workcenter_id': workcenter.id,
            'equipment_id': workcenter.equipment_ids[:1].id,
        })
        # A quality drift is handled by the process team, not by maintenance.
        if (workcenter.auto_maintenance_request and workcenter.equipment_ids
                and alert.alert_type != 'quality'):
            alert._create_maintenance_request()
        return alert

    # -- scheduled job -----------------------------------------------------
    @api.model
    def _cron_run(self, days=7):
        for company in self.env['res.company'].search([]):
            engine = self.with_company(company)
            workcenters = engine.env['mrp.workcenter'].search([('company_id', 'in', (False, company.id))])
            for workcenter in workcenters:
                try:
                    with self.env.cr.savepoint():
                        today = workcenter._get_local_today()
                        engine._compute_records(workcenter, today - timedelta(days=days), today)
                        engine._evaluate(workcenter, today)
                except Exception:
                    # One wrongly configured machine must not stop the others.
                    _logger.exception("OEE analysis failed on work center %s", workcenter.name)
