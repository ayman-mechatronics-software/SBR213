from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Close free sign-up once, as in a new installation. A later choice of the administrator is kept."""
    api.Environment(cr, SUPERUSER_ID, {})['ir.config_parameter'].set_param('auth_signup.invitation_scope', 'b2b')
