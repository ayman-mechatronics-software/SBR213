from odoo.tests import BaseCase, tagged

from ..tools import oee_math


@tagged('post_install', '-at_install', 'industrial_oee')
class TestOeeMath(BaseCase):

    def test_textbook_case(self):
        """480 min loaded, 60 min down, 1 min/part, 350 parts of which 343 good."""
        values = oee_math.ratios(480, 420, 350, 343)
        self.assertAlmostEqual(values['availability'], 87.5)
        self.assertAlmostEqual(values['performance'], 83.3333, 3)
        self.assertAlmostEqual(values['quality'], 98.0)
        self.assertAlmostEqual(values['oee'], 100 * 343 / 480)

    def test_zero_denominators(self):
        self.assertEqual(oee_math.ratios(0, 0, 0, 0)['oee'], 0.0)
        self.assertEqual(oee_math.mean_time(100, 0), 0.0)
        self.assertEqual(oee_math.reliability(10, 0), 0.0)
        self.assertEqual(oee_math.preventive_interval(0, 70), 0.0)
        self.assertEqual(oee_math.preventive_interval(20, 100), 0.0)

    def test_reliability_law(self):
        """Running for the preventive interval leaves exactly the target reliability."""
        interval = oee_math.preventive_interval(20.0, 70.0)
        self.assertAlmostEqual(interval, 7.1335, 3)
        self.assertAlmostEqual(oee_math.reliability(interval, 20.0), 0.70)

    def test_dominant_loss(self):
        self.assertEqual(oee_math.dominant_loss(480, 300, 280, 275), 'availability')
        self.assertEqual(oee_math.dominant_loss(480, 470, 300, 295), 'performance')
        self.assertEqual(oee_math.dominant_loss(480, 470, 460, 300), 'quality')
