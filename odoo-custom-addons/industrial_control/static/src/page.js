/** @odoo-module **/

import { Component } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";
import { formatFloat, formatInteger } from "@web/views/fields/formatters";
import { _t } from "@web/core/l10n/translation";

/** What the control center and the machine page share: formats, charts and navigation. Both keep their answer in state.data. */
export class IndustrialPage extends Component {
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        this.icons = { running: "fa-play-circle", idle: "fa-pause-circle", down: "fa-exclamation-circle", maintenance: "fa-wrench", out: "fa-ban" };
        this.methods = {
            trained: _t("trained model"), weibull: _t("Weibull life model"),
            exponential: _t("constant failure rate"), none: _t("not enough data"),
        };
    }

    // -- formats -----------------------------------------------------------
    pct(value, digits = 1) {
        return value === false ? "-" : `${formatFloat(value, { digits: [16, digits] })} %`;
    }
    num(value, digits = 0) {
        return digits ? formatFloat(value, { digits: [16, digits] }) : formatInteger(Math.round(value));
    }
    money(value) {
        return `${this.num(value)} ${this.state.data.currency}`;
    }
    delta(value, reference, unit = _t("pts")) {
        const gap = value - reference;
        return `${gap >= 0 ? "+" : ""}${gap.toFixed(1)} ${unit}`;
    }
    level(row) {
        return !row.has_oee ? "none" : row.oee >= row.target ? "good" : row.oee >= row.target - 15 ? "warning" : "critical";
    }

    // -- charts ------------------------------------------------------------
    trendChart(css) {
        const { trend } = this.state.data;
        const line = (label, key, color, width) => ({ label, data: trend.map((d) => d[key]), borderColor: css(color), backgroundColor: css(color), borderWidth: width, pointRadius: 0, pointHoverRadius: 5, tension: 0.25 });
        return {
            type: "line",
            data: { labels: trend.map((d) => d.date.slice(5)), datasets: [line("OEE", "oee", "s1", 3), line(_t("Availability"), "availability", "s2", 1.5), line(_t("Performance"), "performance", "s3", 1.5), line(_t("Quality"), "quality", "s4", 1.5)] },
            options: { onClick: (_event, items) => items.length && this.openRecords(trend[items[0].index].date), interaction: { mode: "index", intersect: false }, plugins: { legend: { position: "bottom", labels: { usePointStyle: true, boxHeight: 6 } }, tooltip: { callbacks: { label: (c) => `${c.dataset.label}: ${this.pct(c.parsed.y)}` } } }, scales: { x: { grid: { display: false }, ticks: { maxTicksLimit: 10, maxRotation: 0 } }, y: { suggestedMin: 50, max: 100, grid: { color: css("grid") }, ticks: { callback: (v) => `${v} %` } } } },
        };
    }

    paretoChart(key, format) {
        return (css) => {
            const rows = this.state.data[key].slice(0, 8);
            const step = this.niceStep(Math.max(...rows.map((r) => r.minutes)), key);
            return {
                type: "bar", data: { labels: rows.map((r) => r.name), datasets: [{ data: rows.map((r) => r.minutes), backgroundColor: css("s1"), borderRadius: 4, maxBarThickness: 18 }] },
                options: { indexAxis: "y", onClick: (_event, items) => items.length && this.openBar(key, rows[items[0].index].name), plugins: { legend: { display: false }, tooltip: { callbacks: { label: (c) => `${format(c.parsed.x)}, ${this.pct(rows[c.dataIndex].share, 0)}`, afterLabel: (c) => _t("cumulated %s", this.pct(rows[c.dataIndex].cumulated, 0)) } } }, scales: { x: { beginAtZero: true, grid: { color: css("grid") }, ticks: { stepSize: step, callback: (v) => (key === "defects" ? this.num(v) : format(v)) } }, y: { grid: { display: false } } } },
            };
        };
    }

    /** About five round axis steps. Losses and downtime are stored in minutes and shown in hours. */
    niceStep(max, key) {
        const unit = ["losses", "downtime_pareto"].includes(key) ? 60 : 1;
        const raw = max / unit / 5 || 1;
        const power = 10 ** Math.floor(Math.log10(raw));
        const step = [1, 2, 5, 10].find((n) => n * power >= raw) * power;
        return unit * (unit === 1 ? Math.max(step, 1) : step);
    }

    get count() {
        return (value) => (Number.isInteger(value) ? _t("%s failures", value) : "");
    }
    get units() {
        return (value) => _t("%s parts", this.num(value));
    }
    get hours() {
        return (value) => `${(value / 60).toFixed(value >= 600 ? 0 : 1)} h`;
    }

    // -- navigation --------------------------------------------------------
    openAction(xmlid, options = {}) {
        return this.action.doAction(xmlid, options);
    }
    openRecord(model, id) {
        return this.action.doAction({ type: "ir.actions.act_window", res_model: model, res_id: id, views: [[false, "form"]], target: "current" });
    }

    openMachine(id) {
        return this.action.doAction("industrial_control.action_machine", { additionalContext: { active_id: id } });
    }
    openList(model, name, domain) {
        return this.action.doAction({ type: "ir.actions.act_window", name, res_model: model, domain, views: [[false, "list"], [false, "form"]], target: "current" });
    }
}
