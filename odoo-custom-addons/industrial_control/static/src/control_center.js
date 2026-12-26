/** @odoo-module **/

import { onWillStart, onWillUnmount, useState } from "@odoo/owl";
import { useSetupAction } from "@web/webclient/actions/action_hook";
import { RingGauge, Sparkline } from "@industrial_oee/design/components";
import { registry } from "@web/core/registry";
import { _t } from "@web/core/l10n/translation";
import { IndustrialChart } from "./chart";
import { IndustrialPage } from "./page";
import { StatusStrip } from "./status_strip";

const REFRESH_SECONDS = 60;

export class ControlCenter extends IndustrialPage {
    static template = "industrial_control.ControlCenter";
    static components = { IndustrialChart, RingGauge, Sparkline, StatusStrip };
    static props = ["*"];

    setup() {
        super.setup();
        this.sections = [
            { id: "overview", icon: "fa-tachometer", label: _t("Overview") },
            { id: "machines", icon: "fa-cogs", label: _t("Machines") },
            { id: "maintenance", icon: "fa-wrench", label: _t("Maintenance") },
            { id: "production", icon: "fa-cubes", label: _t("Production & Quality") },
            { id: "intelligence", icon: "fa-lightbulb-o", label: _t("Intelligence") },
        ];
        this.periods = [7, 30, 90];
        // Section, period and line are kept when the user comes back from a detail page.
        const { section = "overview", days = 30, lineId = 0 } = this.props.state || {};
        this.state = useState({ section, days, lineId, data: null, error: "" });
        useSetupAction({ getLocalState: () => ({ section: this.state.section, days: this.state.days, lineId: this.state.lineId }) });
        onWillStart(() => this.load());
        this.timer = setInterval(() => !document.hidden && this.load(), REFRESH_SECONDS * 1000);
        onWillUnmount(() => clearInterval(this.timer));
    }

    async load() {
        const request = (this.request = (this.request || 0) + 1);
        const { section, days, lineId } = this.state;
        try {
            const data = await this.orm.silent.call("industrial.control.center", "get_data", [], { section, days, line_id: lineId || false });
            if (request === this.request) {
                Object.assign(this.state, { data, error: "" });
            }
        } catch (error) {
            if (request === this.request) {
                this.state.error = (error.data && error.data.message) || _t("The server does not answer. The page tries again every minute.");
            }
        }
    }

    set(values) {
        Object.assign(this.state, values);
        return this.load();
    }

    /** Complete periods only: the current day would look like a collapse. */
    series(key) {
        return this.state.data.trend.slice(0, -1).map((day) => day[key]);
    }
    get repaired() {
        const start = luxon.DateTime.now().startOf("day").minus({ days: this.state.data.days - 1 });
        const line = this.state.data.line_id ? [["line_id", "=", this.state.data.line_id]] : [];
        return [["order_type", "=", "corrective"], ["state", "=", "done"], ["finished_at", ">=", start.toFormat("yyyy-MM-dd")], ...line];
    }
    get oeeNote() {
        const k = this.state.data.kpis;
        return k.previous === false ? _t("no earlier period to compare") : _t("%s vs previous period", this.delta(k.oee, k.previous));
    }

    // -- indicators --------------------------------------------------------
    get tiles() {
        const { data } = this.state;
        const k = data.kpis;
        const orders = (extra = {}) => () => this.openAction("industrial_eam.action_work_order", extra);
        if (data.section === "overview") {
            const counts = data.alert_counts;
            const total = Object.values(counts).reduce((a, b) => a + b, 0);
            const running = data.machines.filter((m) => m.state === "running").length;
            const down = data.machines.filter((m) => m.state === "down" || m.state === "maintenance").length;
            return [
                { label: _t("Machines running"), value: `${running} / ${data.machines.length}`, note: down ? _t("%s stopped for repair", down) : _t("no machine down"), bad: down > 0, open: () => this.set({ section: "machines" }) },
                { label: _t("Active alerts"), value: total, note: _t("%s critical", counts["1_critical"] || 0), bad: counts["1_critical"] > 0, open: () => this.openAction("industrial_oee.action_oee_alert") },
                { label: _t("Open work orders"), value: k.open_orders, note: _t("%s overdue", k.overdue), bad: k.overdue > 0, open: orders() },
                { label: _t("Rejection rate"), spark: this.series("reject"), value: this.pct(k.reject, 2), note: k.reject_previous === false ? "" : _t("%s vs previous period", this.delta(k.reject, k.reject_previous)), open: () => this.openAction("industrial_quality.action_nonconformity") },
                { label: _t("Good parts"), spark: this.series("good"), value: this.num(k.good), note: _t("target %s", this.num(k.output_target)), open: () => this.set({ section: "production" }) },
                { label: _t("Cost of breakdowns"), value: this.money(k.cost_downtime), note: _t("machine time lost; maintenance: %s", this.money(k.cost_maintenance)), open: () => this.set({ section: "maintenance" }) },
            ];
        }
        if (data.section === "maintenance") {
            return [
                { main: true, label: _t("MTBF"), value: `${this.num(k.mtbf, 1)} h`, note: _t("run hours / %s repaired failures", k.failures), open: () => this.openList("industrial.work.order", _t("Repaired Failures"), this.repaired) },
                { label: _t("Mean downtime"), value: `${this.num(k.mttr, 1)} h`, note: _t("per breakdown, from stop to restart") },
                { label: _t("Preventive share"), value: this.pct(k.preventive_share, 0), note: _t("of completed work orders") },
                { label: _t("On-time services"), value: this.pct(k.compliance, 0), note: _t("finished within one day of the plan"), open: () => this.openAction("industrial_eam.action_plan") },
                { label: _t("Effective repairs"), value: this.pct(k.effectiveness, 0), note: k.judged ? _t("no return in 30 days, %s judged", k.judged) : _t("30 days are needed to judge") },
                { label: _t("Maintenance cost"), value: this.money(k.cost_maintenance), note: _t("planned backlog: %s h", this.num(k.backlog)), open: orders() },
            ];
        }
        return [
            { main: true, label: _t("Good parts"), spark: this.series("good"), value: this.num(k.good), note: _t("target %s", this.num(k.output_target)) },
            { label: _t("OEE"), spark: this.series("oee"), value: this.pct(k.oee), note: _t("open the detailed dashboard"), open: () => this.openAction("industrial_oee.action_oee_dashboard") },
            { label: _t("Rejection rate"), value: this.pct(k.reject, 2), note: _t("scrap and rework") },
            { label: _t("Inspections passed"), value: this.pct(k.first_pass, 0), note: _t("%s inspections", k.checked), open: () => this.openAction("industrial_quality.action_inspection") },
            { label: _t("Orders completed"), value: k.done, note: _t("%s in progress", k.in_progress), open: () => this.openAction("mrp.mrp_production_action") },
            { label: _t("Late orders"), value: k.late, note: _t("%s open non-conformities", k.open_nc), bad: k.late > 0, open: () => this.openList("mrp.production", _t("Late Manufacturing Orders"), [["id", "in", k.late_ids]]) },
        ];
    }

    // -- charts ------------------------------------------------------------
    outputChart(css) {
        const { trend } = this.state.data;
        const bar = (label, key, color) => ({ label, data: trend.map((d) => d[key]), backgroundColor: css(color), borderRadius: 4, maxBarThickness: 22 });
        return {
            type: "bar", data: { labels: trend.map((d) => d.date.slice(5)), datasets: [bar(_t("Good parts"), "good", "s1"), bar(_t("Target"), "target", "s0")] },
            options: { interaction: { mode: "index", intersect: false }, plugins: { legend: { position: "bottom", labels: { usePointStyle: true, boxHeight: 6 } } }, scales: { x: { grid: { display: false }, ticks: { maxTicksLimit: 10, maxRotation: 0 } }, y: { beginAtZero: true, grid: { color: css("grid") } } } },
        };
    }

    costChart(css) {
        const { periods } = this.state.data;
        const bar = (label, key, color) => ({ label, data: periods.map((p) => p[key]), backgroundColor: css(color), borderColor: css("surface"), borderWidth: 1, borderRadius: 4, maxBarThickness: 32 });
        return {
            type: "bar", data: { labels: periods.map((p) => p.date.slice(5)), datasets: [bar(_t("Preventive and condition-based"), "preventive", "s1"), bar(_t("Corrective"), "corrective", "s2")] },
            options: { interaction: { mode: "index", intersect: false }, plugins: { legend: { position: "bottom", labels: { usePointStyle: true, boxHeight: 6 } }, tooltip: { callbacks: { label: (c) => `${c.dataset.label}: ${this.money(c.parsed.y)}` } } }, scales: { x: { stacked: true, grid: { display: false } }, y: { stacked: true, beginAtZero: true, grid: { color: css("grid") }, ticks: { callback: (v) => this.money(v) } } } },
        };
    }

    // -- navigation --------------------------------------------------------
    /** OEE records behind one point of the trend: a day, or a week on long periods. */
    openRecords(date) {
        const { days, line_id } = this.state.data;
        const stop = days <= 31 ? date : luxon.DateTime.fromISO(date).plus({ days: 6 }).toISODate();
        return this.openList("oee.record", _t("OEE Records"), [["date", ">=", date], ["date", "<=", stop], ...(line_id ? [["line_id", "=", line_id]] : [])]);
    }
    openBar(key, name) {
        if (key === "failure_pareto") {
            return this.openList("industrial.work.order", name, [...this.repaired, ["failure_mode_id.name", "=", name]]);
        }
        if (key === "downtime_pareto") {
            const row = this.state.data.machines.find((machine) => machine.name === name);
            return row && this.openMachine(row.id);
        }
        return key === "defects" ? this.openAction("industrial_quality.action_nonconformity") : key === "losses" ? this.openAction("industrial_oee.action_oee_dashboard") : undefined;
    }

    async accept(row) {
        const next = await this.orm.call("industrial.recommendation", "action_accept", [[row.id]]);
        if (next && next.type) {
            return this.action.doAction(next);
        }
        this.notification.add(_t("Recommendation accepted."), { type: "success" });
        return this.load();
    }
}

registry.category("actions").add("industrial_control.center", ControlCenter);
