/** @odoo-module **/

import { Component } from "@odoo/owl";

/** Past states of a machine as a band. Every segment comes from a time log. */
export class StatusStrip extends Component {
    static template = "industrial_control.StatusStrip";
    static props = { segments: Array };
}
