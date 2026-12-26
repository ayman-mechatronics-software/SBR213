from odoo.addons.auth_signup.models.res_partner import SignupError
from odoo.tests import HttpCase, tagged


@tagged('post_install', '-at_install')
class TestAccess(HttpCase):

    def test_visitor_cannot_create_an_account(self):
        users = self.env['res.users'].with_context(active_test=False)
        count = users.search_count([])
        self.assertEqual(self.url_open('/web/signup').status_code, 404)
        self.assertNotIn('/web/signup', self.url_open('/web/login').text)
        with self.assertRaises(SignupError):
            users.sudo().signup({'login': 'visitor@example.com', 'name': 'Visitor', 'password': 'visitor-password'})
        self.assertEqual(users.search_count([]), count)
