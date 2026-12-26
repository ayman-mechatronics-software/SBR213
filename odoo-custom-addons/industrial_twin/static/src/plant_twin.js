/** @odoo-module **/

import { Component, onWillStart, onWillUnmount, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { _t } from "@web/core/l10n/translation";

const REFRESH_SECONDS = 10;

export class PlantTwin extends Component {
    static template = "industrial_twin.PlantTwin";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.icons = { running: "fa-play-circle", idle: "fa-pause-circle", down: "fa-exclamation-circle", maintenance: "fa-wrench", out: "fa-ban" };
        this.legend = [["running", _t("Running")], ["idle", _t("Idle")], ["maintenance", _t("Under Maintenance")], ["down", _t("Breakdown")]];
        this.state = useState({ data: null, selected: 0, error: "", availability: 0, speed: 0, quality: 0 });
        onWillStart(() => this.load());
        this.timer = setInterval(() => !document.hidden && this.load(), REFRESH_SECONDS * 1000);
        onWillUnmount(() => clearInterval(this.timer));
    }

    async load() {
        try {
            const data = await this.orm.silent.call("industrial.twin", "get_state", []);
            const machines = data.lines.flatMap((line) => line.machines);
            if (!machines.some((m) => m.id === this.state.selected)) {
                const urgent = machines.find((m) => m.state === "down") || [...machines].sort((a, b) => b.risk - a.risk)[0];
                this.state.selected = urgent ? urgent.id : 0;
            }
            Object.assign(this.state, { data, error: "" });
        } catch (error) {
            this.state.error = (error.data && error.data.message) || _t("The server does not answer. The page tries again every 10 seconds.");
        }
    }

    get machine() {
        return this.state.data.lines.flatMap((line) => line.machines).find((m) => m.id === this.state.selected);
    }

    select(id) {
        Object.assign(this.state, { selected: id, availability: 0, speed: 0, quality: 0 });
    }

    /** OEE if a share of each loss were removed, the two other factors staying the same. */
    get estimate() {
        const m = this.machine;
        const better = (factor, share) => factor + ((100 - factor) * share) / 100;
        const a = better(m.availability, this.state.availability);
        const p = m.performance >= 100 ? m.performance : better(m.performance, this.state.speed);
        const q = better(m.quality, this.state.quality);
        const oee = (a * p * q) / 10000;
        return { oee, gain: oee - m.oee, parts: m.oee ? Math.round(m.good * (oee / m.oee - 1)) : 0 };
    }

    setShare(name, ev) {
        this.state[name] = Number(ev.target.value);
    }

    /** Parts move on the conveyor only when the machine that feeds it is recorded as running. */
    flows(machines, index) {
        return index > 0 && machines[index - 1].state === "running";
    }

    openMachine(id) {
        return this.action.doAction("industrial_control.action_machine", { additionalContext: { active_id: id } });
    }

    openRecord(model, id) {
        return this.action.doAction({ type: "ir.actions.act_window", res_model: model, res_id: id, views: [[false, "form"]], target: "current" });
    }
}

registry.category("actions").add("industrial_twin.plant", PlantTwin);
