from odoo import SUPERUSER_ID, api

from odoo.addons.industrial_plant_demo.models.plant_demo import DRAWINGS


def migrate(cr, version):
    """Gives the machines of an existing demonstration plant their drawing."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    for code, drawing in DRAWINGS.items():
        env['maintenance.equipment'].search([('asset_code', '=', code), ('serial_no', '=like', f'DEMO-{code}-%')]).drawing = drawing
