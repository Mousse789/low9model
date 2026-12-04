"""Regime definitions, liquidity bands and the bear-minus-bull difference."""
import unittest

from bt.regimes import below_sma, drawdown
from bt.stats import DateGroups, same_day_edge_diff
from bt.universe import LiquidTopN
from tests.bt_helpers import make_bars, random_walk, weekdays

class RegimeTest(unittest.TestCase):
    def test_below_sma_by_hand(self):
        days = list(range(1, 7))
        closes = [10, 11, 12, 9, 15, 10]
        # 3-day averages from day 3: 11, 10.67, 12, 11.33
        self.assertEqual(below_sma(days, closes, 3), {3: False, 4: True, 5: False, 6: True})

    def test_drawdown_excludes_today_from_the_window(self):
        days = list(range(1, 7))
        closes = [100, 100, 95, 89, 91, 120]
        # window of the previous 3 closes; bear when close <= 90% of that window's high
        self.assertEqual(drawdown(days, closes, lookback=3, pct=0.10),
                         {4: True, 5: False, 6: False})

    def test_regimes_are_causal(self):
        b = random_walk("^GSPC", weekdays(1500), seed=5)
        d, c = list(b.d), list(b.c)
        for fn in (lambda d, c: below_sma(d, c, 200), lambda d, c: drawdown(d, c)):
            full, cut = fn(d, c), fn(d[:900], c[:900])
            self.assertEqual({k: v for k, v in full.items() if k <= d[899]}, cut)

class LiquidBandTest(unittest.TestCase):
    def test_band_skips_the_top_ranks(self):
        days = weekdays(60)
        bars = [(s, make_bars(s, days, [10.0] * 60, vols=[v] * 60)) for s, v in (("A", 3e6), ("B", 2e6), ("C", 1e6))]
        ranks, pool = LiquidTopN.rank(bars, lookback=20, min_bars=20)
        band = LiquidTopN.from_ranks(ranks, pool, n=1, skip=1)
        self.assertEqual(band.members(days[-1]), frozenset({"B"}))
        self.assertEqual(band.name, "liquid-ranks-2-2")

class DiffTest(unittest.TestCase):
    def groups(self, rows):
        g = DateGroups()
        for day, win in rows:
            g.add(day, win, 0.0, 0.0)
        return g

    def test_difference_of_same_day_edges(self):
        base = self.groups([(d, w) for d in range(40) for w in (1, 0)])          # 50% every day
        good = self.groups([(d, 1) for d in range(20)])                          # all win: edge +0.5
        flat = self.groups([(d, d % 2) for d in range(20, 40)])                  # half win: edge 0
        r = same_day_edge_diff(good, base, flat, base, B=500)
        self.assertAlmostEqual(r["diff"], 0.5)
        self.assertGreater(r["ci"][0], 0)
        same = same_day_edge_diff(flat, base, flat, base, B=500)
        self.assertAlmostEqual(same["diff"], 0.0)

class LevelTest(unittest.TestCase):
    def test_wider_level_gives_wider_interval(self):
        from bt.stats import summarize
        import random
        rng = random.Random(3)
        base, sig = DateGroups(), DateGroups()
        for d in range(300):
            for _ in range(20):
                base.add(d, rng.random() < 0.5, 0.0, 0.0)
            for _ in range(2):
                w = rng.random() < 0.55
                sig.add(d, w, 0.0, 0.0); base.add(d, w, 0.0, 0.0)
        a, b = summarize(sig, base, B=800, level=0.95), summarize(sig, base, B=800, level=0.99)
        self.assertEqual(a["win_rate"], b["win_rate"])
        self.assertLess(b["win_rate_ci"][0], a["win_rate_ci"][0])
        self.assertGreater(b["win_rate_ci"][1], a["win_rate_ci"][1])
        self.assertEqual(b["level"], 0.99)

if __name__ == "__main__":
    unittest.main()
