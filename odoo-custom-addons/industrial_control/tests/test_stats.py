import random
from math import exp

from odoo.tests import BaseCase, tagged

from ..tools import stats


@tagged('post_install', '-at_install')
class TestStats(BaseCase):
    """Reference values come from known distributions, published tables or simulation."""

    def setUp(self):
        super().setUp()
        self.random = random.Random(4)

    def test_weibull_recovers_parameters(self):
        for beta, eta in ((2.5, 100.0), (1.0, 50.0), (0.7, 80.0)):
            times = [self.random.weibullvariate(eta, beta) for _i in range(2000)]
            cut = [min(t, 1.2 * eta) for t in times]
            for fit in (stats.weibull_fit(times, [True] * 2000), stats.weibull_fit(cut, [t <= 1.2 * eta for t in times])):
                self.assertAlmostEqual(fit[0] / beta, 1, delta=0.08)
                self.assertAlmostEqual(fit[1] / eta, 1, delta=0.08)

    def test_weibull_refuses_poor_data(self):
        self.assertIsNone(stats.weibull_fit([10, 20], [True, True]))
        self.assertIsNone(stats.weibull_fit([10, 10, 10], [True] * 3))
        self.assertIsNone(stats.exponential_fit([5, 5], [False, False]))
        self.assertIsNone(stats.compare_life_models([1, 2, 3], [True] * 3))

    def test_model_choice(self):
        wear = [self.random.weibullvariate(100, 4) for _i in range(60)]
        scores = stats.compare_life_models(wear, [True] * 60)
        self.assertGreater(scores['weibull'], scores['exponential'])

    def test_failure_probability(self):
        # beta = 1: no memory, whatever the age.
        for age in (0, 50, 500):
            self.assertAlmostEqual(stats.failure_probability(age, 10, 1.0, 100.0), 1 - exp(-0.1))
        self.assertGreater(stats.failure_probability(90, 10, 3, 100), stats.failure_probability(10, 10, 3, 100))

    def test_optimal_interval_against_simulation(self):
        interval, rate, corrective = stats.optimal_interval(2.5, 100, 1, 10)

        def simulate(limit):
            cost = hours = 0.0
            for _i in range(20000):
                life = self.random.weibullvariate(100, 2.5)
                hours += min(life, limit)
                cost += 10 if life < limit else 1
            return cost / hours
        self.assertAlmostEqual(simulate(interval), rate, delta=0.003)
        self.assertAlmostEqual(simulate(1e9), corrective, delta=0.003)
        self.assertGreater(simulate(interval * 2), rate)
        self.assertIsNone(stats.optimal_interval(1.0, 100, 1, 10), "random failures: prevention by age cannot pay")
        self.assertIsNone(stats.optimal_interval(2.5, 100, 10, 1))

    def test_trends(self):
        z, slope = stats.mann_kendall(list(range(1, 11)))
        self.assertAlmostEqual(z, 3.935, places=2)  # S = 45, var = 125
        self.assertEqual(slope, 1)
        self.assertEqual(stats.mann_kendall([5] * 12)[0], 0)
        self.assertEqual(stats.mann_kendall([1, 2, 3]), (0.0, 0.0))
        self.assertGreater(stats.laplace_trend([70, 80, 90, 95, 99], 100), 1.96)
        self.assertLess(stats.laplace_trend([1, 5, 10, 20, 30], 100), -1.96)

    def test_ewma(self):
        normal = [self.random.gauss(10, 1) for _i in range(60)]
        self.assertFalse(stats.ewma_anomaly(normal)['signal'])
        self.assertTrue(stats.ewma_anomaly(normal + [12.5] * 8)['signal'])
        self.assertIsNone(stats.ewma_anomaly(normal[:10]))

    def test_logistic(self):
        rows = [[self.random.gauss(3, 2), self.random.gauss(0, 1)] for _i in range(3000)]
        labels = [self.random.random() < 1 / (1 + exp(1 - 0.8 * (a - 3) + 0.5 * b)) for a, b in rows]
        model = stats.logistic_fit(rows, labels)
        slopes = [w / s for w, s in zip(model['weights'][1:], model['scale'])]
        self.assertAlmostEqual(slopes[0], 0.8, delta=0.1)
        self.assertAlmostEqual(slopes[1], -0.5, delta=0.12)
        probabilities = [stats.logistic_predict(model, row) for row in rows]
        self.assertAlmostEqual(sum(probabilities), sum(labels), delta=1)

    def test_metrics(self):
        self.assertEqual(stats.auc([0.1, 0.4, 0.35, 0.8], [False, False, True, True]), 0.75)
        self.assertEqual(stats.auc([0.5, 0.5], [True, False]), 0.5)
        self.assertIsNone(stats.auc([0.5], [True]))
        self.assertAlmostEqual(stats.brier([0.9, 0.2], [True, False]), 0.025)
        self.assertEqual(stats.poisson_stock(2.0), 5)  # P(X <= 4) = 0.947, P(X <= 5) = 0.983
        self.assertEqual(stats.poisson_stock(0), 0)

    def test_theil_sen(self):
        self.assertAlmostEqual(stats.theil_sen([1, 3, 5, 7]), 2)
        self.assertAlmostEqual(stats.theil_sen([1, 3, 50, 7, 9]), 2, msg="one wrong value does not change the slope")
        self.assertEqual(stats.theil_sen([4]), 0)
