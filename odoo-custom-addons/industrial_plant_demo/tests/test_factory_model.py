from odoo.tests import BaseCase, tagged

from ..tools.factory_model import DAY, LIVE_MACHINE, MACHINES, RISK_MACHINE, simulate


@tagged('post_install', '-at_install')
class TestFactoryModel(BaseCase):

    def test_same_seed_same_factory(self):
        self.assertEqual(simulate(30, seed=5), simulate(30, seed=5))
        self.assertNotEqual(simulate(30, seed=5), simulate(30, seed=6))

    def test_events_fill_the_day_without_overlap(self):
        for day in simulate(120):
            for code in MACHINES:
                cursor = 0
                for start, stop, _kind in day[code]['events']:
                    self.assertEqual(start, cursor)
                    self.assertGreater(stop, start)
                    cursor = stop
                self.assertEqual(cursor, DAY)

    def test_starting_situation(self):
        """For any seed: the live machine is healthy, the machine at risk is degrading."""
        for seed in range(20):
            last = simulate(40, seed=seed)[-1]
            self.assertEqual(last[LIVE_MACHINE]['stage'], 0)
            self.assertEqual(last[RISK_MACHINE]['stage'], 4)
