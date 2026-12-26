/** @odoo-module **/

import { registry } from "@web/core/registry";

/** Puts the product theme on the page while the user is in this application, and nowhere else. */
registry.category("services").add("sbr213_theme", {
    dependencies: ["menu"],
    start(env, { menu }) {
        const apply = () => {
            const app = menu.getCurrentApp();
            document.body.classList.toggle("o_sbr213", Boolean(app && app.xmlid === "industrial_oee.menu_oee_root"));
        };
        env.bus.addEventListener("MENUS:APP-CHANGED", apply);
        apply();
    },
});
