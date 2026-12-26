/** @odoo-module **/

import { Component } from "@odoo/owl";

const COLOURS = ["s2", "s3", "s4"] // the same colours as in the trend charts, where s1 is the OEE;

/** The product mark as an instrument: availability, performance and quality around the OEE. */
export class RingGauge extends Component {
    static template = "industrial_oee.RingGauge";
    static props = { oee: Number, target: { type: Number, optional: true }, factors: Array, size: { type: Number, optional: true } };

    get rings() {
        return this.props.factors.map((value, index) => {
            const radius = 88 - index * 15;
            const length = 2 * Math.PI * radius;
            return { radius, length, filled: (Math.min(Math.max(value, 0), 100) / 100) * length, colour: `var(--ind-${COLOURS[index]})` };
        });
    }
}

/** Small trend without axis. It is drawn only when there are enough points to mean something. */
export class Sparkline extends Component {
    static template = "industrial_oee.Sparkline";
    static props = { values: Array };

    get points() {
        const { values } = this.props;
        const low = Math.min(...values);
        const span = Math.max(...values) - low || 1;
        return values.map((value, index) => `${((index / (values.length - 1)) * 100).toFixed(1)},${(22 - ((value - low) / span) * 20).toFixed(1)}`).join(" ");
    }
}
