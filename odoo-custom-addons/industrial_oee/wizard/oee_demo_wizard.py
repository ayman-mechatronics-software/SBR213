from odoo import SUPERUSER_ID, models


class OeeDemoWizard(models.TransientModel):
    _name = 'oee.demo.wizard'
    _description = 'Load the OEE Demonstration Scenario'

    def action_load(self):
        self.ensure_one()
        # Only OEE administrators can open this wizard. The loader runs as the system
        # user because it creates sales, stock and settings, on which an OEE
        # administrator needs no permanent right.
        self.env['oee.demo.loader'].with_company(self.env.company).with_context(
            tz=self.env.user.tz).with_user(SUPERUSER_ID)._load()
        return {'type': 'ir.actions.client', 'tag': 'reload'}
