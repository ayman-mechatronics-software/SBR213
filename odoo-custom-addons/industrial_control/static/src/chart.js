/** @odoo-module **/

import { Component, onMounted, onPatched, onWillStart, onWillUnmount, useRef } from "@odoo/owl";
import { loadBundle } from "@web/core/assets";

/** Draws one Chart.js configuration. build(css) returns it with the theme colours. */
export class IndustrialChart extends Component {
    static template = "industrial_control.Chart";
    static props = { build: Function, label: String, data: { optional: true } };

    setup() {
        this.canvas = useRef("canvas");
        onWillStart(() => loadBundle("web.chartjs_lib"));
        onMounted(() => this.draw());
        onPatched(() => this.draw());
        onWillUnmount(() => this.chart && this.chart.destroy());
    }

    draw() {
        if (this.chart) {
            this.chart.destroy();
        }
        const style = getComputedStyle(this.canvas.el);
        const css = (name) => style.getPropertyValue(`--ind-${name}`).trim();
        Chart.defaults.color = css("muted");
        const config = this.props.build(css);
        config.options = { responsive: true, maintainAspectRatio: false, animation: false, ...config.options };
        this.chart = new Chart(this.canvas.el, config);
    }
}
