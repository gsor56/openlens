import unittest
from backend.cpu_limit import budget_rate, replenish


class CpuBudget(unittest.TestCase):
    def test_cap_accepts_105_without_allowing_unbounded_cpu(self):
        self.assertEqual(budget_rate(105), 1.05)
        self.assertEqual(budget_rate(200), 1.05)

    def test_busy_child_exhausts_budget_but_idle_time_recovers(self):
        credit = replenish(0, 1, 1, .85)
        self.assertLess(credit, 0)
        self.assertGreater(replenish(credit, .3, 0, .85), 0)

    def test_idle_credit_cannot_accumulate_an_unbounded_burst(self):
        self.assertLessEqual(replenish(0, 1000, 0, .85), .08)
