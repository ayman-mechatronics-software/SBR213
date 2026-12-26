/** @odoo-module **/

import { loadBundle } from "@web/core/assets";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { Component, onWillStart, onWillUnmount, useEffect, useRef, useState } from "@odoo/owl";

const PERIODS = [7, 14, 30, 90];
const STATUS = {
    good: { label: _t("On target"), icon: "fa-check-circle" },
    warning: { label: _t("Below target"), icon: "fa-exclamation-circle" },
    critical: { label: _t("Critical"), icon: "fa-times-circle" },
};

export class OeeDashboard extends Component {
    static template = "industrial_oee.Dashboard";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.periods = PERIODS;
        this.status = STATUS;
        this.state = useState({ days: 30, workcenterId: 0, lineId: 0, shiftId: 0, from: "", to: "", data: null });
        this.root = useRef("root");
        this.trendCanvas = useRef("trend");
        this.paretoCanvas = useRef("pareto");
        this.charts = [];
        onWillStart(async () => {
            await Promise.all([loadBundle("web.chartjs_lib"), this.load()]);
        });
        useEffect(() => this.renderCharts(), () => [this.state.data]);
        onWillUnmount(() => this.destroyCharts());
    }

    async load() {
        const request = (this.request = (this.request || 0) + 1);
        const { days, workcenterId, lineId, shiftId, from, to } = this.state;
        const data = await this.orm.call("oee.record", "get_dashboard_data", [], {
            days, workcenter_id: workcenterId || false, line_id: lineId || false, shift_id: shiftId || false,
            date_from: days ? false : from, date_to: days ? false : to,
        });
        // Ignore an answer that no longer matches the selected filters.
        if (request === this.request) {
            this.state.data = data;
        }
    }

    setPeriod(days) {
        this.state.days = days;
        return this.load();
    }

    setFilter(name, ev) {
        this.state[name] = Number(ev.target.value);
        if (name === "lineId") {
            this.state.workcenterId = 0;
        }
        return this.load();
    }

    setDate(name, ev) {
        const { data } = this.state;
        const range = { from: data.date_from, to: data.date_to, [name]: ev.target.value };
        if (range.from && range.to && range.from <= range.to) {
            Object.assign(this.state, range, { days: 0 });
            return this.load();
        }
        ev.target.value = data[`date_${name}`];
    }

    // -- formatting --------------------------------------------------------
    pct(value) {
        return `${value.toFixed(1)} %`;
    }

    hours(minutes) {
        return `${(minutes / 60).toFixed(1)} h`;
    }

    int(value) {
        return Math.round(value).toLocaleString();
    }

    get kpis() {
        const k = this.state.data.kpis;
        const gap = k.oee - k.target;
        return [
            { label: _t("OEE"), value: this.pct(k.oee), main: true,
              note: _t("%s pts vs target %s", (gap >= 0 ? "+" : "") + gap.toFixed(1), this.pct(k.target)) },
            { label: _t("Previous period"), value: k.previous === false ? "-" : this.pct(k.previous),
              note: k.previous === false ? _t("no earlier record") : _t("%s pts since", (k.oee >= k.previous ? "+" : "") + (k.oee - k.previous).toFixed(1)) },
            { label: _t("Availability"), value: this.pct(k.availability), note: _t("run / loading time") },
            { label: _t("Performance"), value: this.pct(k.performance), note: _t("rated / run time") },
            { label: _t("Quality"), value: this.pct(k.quality), note: _t("%s rejects of %s", this.int(k.scrap), this.int(k.produced)) },
            { label: _t("Cost of losses"), value: `${this.int(k.lost_cost)} ${this.state.data.currency}`, note: _t("machine hours lost x rate") },
            { label: _t("Output"), value: this.int(k.good), note: _t("good parts, target %s", this.int(k.target_qty)) },
            { label: _t("Unplanned downtime"), value: this.hours(k.unplanned_downtime), note: _t("planned: %s", this.hours(k.planned_downtime)) },
        ];
    }

    get cascade() {
        const c = this.state.data.cascade;
        const steps = [
            [_t("Opening time"), c.opening, ""],
            [_t("Loading time"), c.loading, _t("- planned stops")],
            [_t("Run time"), c.run, _t("- downtime")],
            [_t("Net time"), c.ideal, _t("- speed losses")],
            [_t("Valuable time"), c.valuable, _t("- rejects")],
        ];
        return steps.map(([label, minutes, note]) => ({
            label, note, value: this.hours(minutes),
            width: c.opening ? Math.min((100 * minutes) / c.opening, 100) : 0,
        }));
    }

    pmText(row) {
        return row.interval ? `${row.since.toFixed(1)} / ${row.interval.toFixed(1)} h` : _t("Not enough failures");
    }

    // -- navigation --------------------------------------------------------
    open(xmlId) {
        return this.action.doAction(`industrial_oee.${xmlId}`, { onClose: () => this.load() });
    }

    openRecord(model, id) {
        return this.action.doAction({
            type: "ir.actions.act_window", res_model: model, res_id: id, views: [[false, "form"]],
        });
    }

    // -- charts ------------------------------------------------------------
    destroyCharts() {
        this.charts.forEach((chart) => chart.destroy());
        this.charts = [];
    }

    renderCharts() {
        this.destroyCharts();
        if (!this.state.data?.has_data) {
            return;
        }
        const css = getComputedStyle(this.root.el);
        const color = (name) => css.getPropertyValue(`--ind-${name}`).trim();
        const scales = (max, extra = {}) => ({
            x: { grid: { display: false }, ticks: { color: color("muted"), maxRotation: 0, autoSkip: true, ...extra } },
            y: {
                beginAtZero: true, max, suggestedMax: 100, border: { display: false },
                grid: { color: color("grid") },
                ticks: { color: color("muted"), callback: (value) => `${value} %` },
            },
        });
        const legend = { position: "top", align: "end", labels: { color: color("text"), usePointStyle: true, boxHeight: 7 } };
        const { trend, losses, kpis } = this.state.data;
        const line = (label, key, name, width) => ({
            label, data: trend.map((day) => day[key]), borderColor: color(name), backgroundColor: color(name),
            borderWidth: width, pointRadius: trend.length > 1 ? 0 : 4, pointHoverRadius: 5, tension: 0.25,
        });
        this.charts.push(new Chart(this.trendCanvas.el, {
            type: "line",
            data: {
                labels: trend.map((day) => luxon.DateTime.fromISO(day.date).toFormat("dd LLL")),
                datasets: [
                    line(_t("OEE"), "oee", "s1", 3),
                    line(_t("Availability"), "availability", "s2", 1.5),
                    line(_t("Performance"), "performance", "s3", 1.5),
                    line(_t("Quality"), "quality", "s4", 1.5),
                    { label: _t("OEE target"), data: trend.map(() => kpis.target), borderColor: color("muted"),
                      backgroundColor: color("muted"), borderWidth: 1.5, borderDash: [5, 4], pointRadius: 0 },
                ],
            },
            options: {
                maintainAspectRatio: false, animation: false, interaction: { mode: "index", intersect: false },
                scales: scales(undefined),
                plugins: { legend, tooltip: { callbacks: { label: (i) => `${i.dataset.label}: ${this.pct(i.parsed.y)}` } } },
            },
        }));
        this.charts.push(new Chart(this.paretoCanvas.el, {
            type: "bar",
            data: {
                labels: losses.map((loss) => loss.name),
                datasets: [
                    { type: "line", label: _t("Cumulated share"), data: losses.map((loss) => loss.cumulated),
                      borderColor: color("s2"), backgroundColor: color("s2"), borderWidth: 2, pointRadius: 4 },
                    { label: _t("Share of lost time"), data: losses.map((loss) => loss.share),
                      backgroundColor: color("s1"), borderRadius: 4, maxBarThickness: 44 },
                ],
            },
            options: {
                maintainAspectRatio: false, animation: false, interaction: { mode: "index", intersect: false },
                clip: false,
                scales: scales(100, { autoSkip: false, callback: (value, index) => losses[index].name.split(" ") }),
                plugins: { legend, tooltip: { callbacks: {
                    label: (i) => `${i.dataset.label}: ${this.pct(i.parsed.y)}`,
                    footer: (items) => _t("Time lost: %s", this.hours(losses[items[0].dataIndex].minutes)),
                } } },
            },
        }));
    }
}

registry.category("actions").add("industrial_oee.dashboard", OeeDashboard);
