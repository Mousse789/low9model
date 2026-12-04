"""The look-ahead canary: it passes honest strategies and catches one that peeks."""
import unittest

from bt.canary import check
from bt.bars import Calendar
from bt.strategies.low9 import ALL
from tests.bt_helpers import random_walk, weekdays

class Peeker:
    """Uses a vectorised prepare() hook and, wrongly, tomorrow's close."""
    name = "peeker"

    def prepare(self, bars):
        return {"c": bars.c, "i": -1}

    def on_bar(self, st, bar):
        st["i"] += 1
        i, c = st["i"], st["c"]
        return i + 1 < len(c) and c[i + 1] > c[i] * 1.01

class CanaryTest(unittest.TestCase):
    def setUp(self):
        self.days = weekdays(800)
        self.cal = Calendar(self.days)
        self.bars = [random_walk(f"S{k}", self.days, seed=k) for k in range(5)]

    def test_low9_strategies_pass(self):
        for strat in ALL:
            for b in self.bars:
                self.assertEqual(check(strat, b, self.cal), [], strat.name)

    def test_peeking_strategy_is_caught(self):
        self.assertTrue(check(Peeker(), self.bars[0], self.cal))

if __name__ == "__main__":
    unittest.main()
