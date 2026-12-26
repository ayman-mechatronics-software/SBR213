/** @odoo-module **/

import { onWillStart, onWillUnmount, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { _t } from "@web/core/l10n/translation";
import { RingGauge } from "@industrial_oee/design/components";
import { IndustrialChart } from "./chart";
import { IndustrialPage } from "./page";
import { StatusStrip } from "./status_strip";

const REFRESH_SECONDS = 60;

/** Everything about one machine: state, performance, reliability, condition, maintenance and parts. */
export class MachinePage extends IndustrialPage {
    static template = "industrial_control.MachinePage";
    static components = { IndustrialChart, RingGauge, StatusStrip };

    setup() {
        super.setup();
        this.periods = [30, 90, 180];
        this.triggers = { calendar: _t("Calendar"), run_hours: _t("Running hours"), condition: _t("Measured condition") };
        this.machineId = Number(this.props.action.context.active_id) || 0;
        this.state = useState({ days: 30, data: null, error: "" });
        onWillStart(() => this.load());
        this.timer = setInterval(() => !document.hidden && this.load(), REFRESH_SECONDS * 1000);
        onWillUnmount(() => clearInterval(this.timer));
    }

    async load() {
        if (!this.machineId) {
            this.state.error = _t("No machine is selected. Choose one in the control center.");
            return;
        }
        const request = (this.request = (this.request || 0) + 1);
        try {
            const data = await this.orm.silent.call("industrial.control.center", "get_machine", [this.machineId], { days: this.state.days });
            if (request === this.request) {
                Object.assign(this.state, { data, error: "" });
            }
        } catch (error) {
            if (request === this.request) {
                this.state.error = (error.data && error.data.message) || _t("The server does not answer. The page tries again every minute.");
            }
        }
    }

    setPeriod(days) {
        this.state.days = days;
        return this.load();
    }

    get tiles() {
        const m = this.state.data.machine;
        return [
            { label: _t("Failure risk"), value: { low: _t("Low"), medium: _t("Medium"), high: _t("High") }[m.risk_level] || "-", note: m.driver || _t("no dominant factor"), bad: m.risk_level === "high" },
            { label: _t("Failure probability"), value: m.method === "none" ? "-" : this.pct(m.probability, 0), note: _t("next production day, %s", this.methods[m.method]) },
            { label: _t("Condition"), value: m.condition ? this.pct(m.condition, 0) : "-", note: m.condition ? _t("of the critical limit") : _t("not measured"), bad: m.condition >= 100 },
            { label: _t("MTBF"), value: `${this.num(m.mtbf, 1)} h`, note: _t("%s failures in the reliability window", m.failures) },
            { label: _t("MTTR"), value: `${this.num(m.mttr, 1)} h`, note: _t("mean time to repair") },
            { label: _t("Maintenance cost"), value: this.money(m.cost), note: _t("last 12 months") },
        ];
    }

    /** Daily mean of a measurement with its two limits. */
    pointChart(point) {
        return (css) => {
            const flat = (label, value, color) => ({ label, data: point.series.map(() => value), borderColor: css(color), backgroundColor: css(color), borderWidth: 1.5, borderDash: [6, 4], pointRadius: 0 });
            return {
                type: "line",
                data: { labels: point.series.map((d) => d.date.slice(5)), datasets: [
                    { label: _t("Daily mean"), data: point.series.map((d) => d.mean), borderColor: css("s1"), backgroundColor: css("s1"), borderWidth: 2, pointRadius: 0, pointHoverRadius: 5, tension: 0.2 },
                    flat(_t("Warning limit"), point.warning, "warning"), flat(_t("Critical limit"), point.critical, "critical")] },
                options: { interaction: { mode: "index", intersect: false }, plugins: { legend: { position: "bottom", labels: { usePointStyle: true, boxHeight: 6 } }, tooltip: { callbacks: { label: (c) => `${c.dataset.label}: ${this.num(c.parsed.y, 1)} ${point.unit}` } } }, scales: { x: { grid: { display: false }, ticks: { maxTicksLimit: 8, maxRotation: 0 } }, y: { grid: { color: css("grid") }, ticks: { callback: (v) => `${v} ${point.unit}` } } } },
            };
        };
    }

    openRecords(date) {
        const stop = this.state.data.days <= 31 ? date : luxon.DateTime.fromISO(date).plus({ days: 6 }).toISODate();
        return this.openList("oee.record", _t("OEE Records"), [["workcenter_id", "=", this.state.data.machine.workcenter_id], ["date", ">=", date], ["date", "<=", stop]]);
    }
    openBar() {}

    report() {
        return this.action.doAction("industrial_eam.action_breakdown_wizard", { additionalContext: { default_equipment_id: this.machineId }, onClose: () => this.load() });
    }
}

registry.category("actions").add("industrial_control.machine", MachinePage);
