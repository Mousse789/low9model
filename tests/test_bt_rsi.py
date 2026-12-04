"""Wilder RSI: hand-computed values, edge cases, and two independent implementations."""
import unittest

from bt.signals import RSI
from bt.bars import Calendar
from bt.canary import check
from bt.ensemble import Ensemble, RSIBelow
from tests.bt_helpers import random_walk, weekdays

def stream(n, closes):
    r = RSI(n)
    return [r.update(c) for c in closes]

def plain_rsi(n, closes):
    """Array version written independently: gains/losses lists, SMA seed, Wilder recursion."""
    out = [None] * len(closes)
    ch = [closes[i] - closes[i - 1] for i in range(1, len(closes))]
    gains = [max(x, 0.0) for x in ch]
    losses = [max(-x, 0.0) for x in ch]
    if len(ch) < n:
        return out
    ag, al = sum(gains[:n]) / n, sum(losses[:n]) / n
    for i in range(n - 1, len(ch)):
        if i >= n:
            ag = (ag * (n - 1) + gains[i]) / n
            al = (al * (n - 1) + losses[i]) / n
        out[i + 1] = 50.0 if ag == 0 and al == 0 else 100.0 if al == 0 else 100 - 100 / (1 + ag / al)
    return out

class RSITest(unittest.TestCase):
    def test_hand_computed_wilder_values(self):
        # n=3, closes 10, 11, 10.5, 11.5, 11, 12 -> changes +1, -.5, +1, -.5, +1
        # seed: avg gain 2/3, avg loss 1/6 -> RS 4 -> 80
        # next: gain (2/3*2+0)/3 = 4/9, loss (1/6*2+.5)/3 = 5/18 -> RS 8/5 -> 100-100/2.6
        # next: gain (4/9*2+1)/3 = 17/27, loss (5/18*2)/3 = 5/27 -> RS 17/5 -> 100-100/4.4
        v = stream(3, [10, 11, 10.5, 11.5, 11, 12])
        self.assertEqual(v[:3], [None, None, None])
        self.assertAlmostEqual(v[3], 80.0)
        self.assertAlmostEqual(v[4], 100 - 100 / 2.6)
        self.assertAlmostEqual(v[5], 100 - 100 / 4.4)

    def test_wilder_smoothing_is_not_a_simple_average(self):
        # a simple 3-change average at the last bar would use changes -.5,+1,-.5,+1 window of 3:
        # gains (1+0+1)/3... the Wilder value differs, and must match the recursion above
        closes = [10, 11, 10.5, 11.5, 11, 12]
        ch = [closes[i] - closes[i - 1] for i in range(1, len(closes))][-3:]
        g = sum(max(x, 0) for x in ch) / 3
        l = sum(max(-x, 0) for x in ch) / 3
        sma_rsi = 100 - 100 / (1 + g / l)
        self.assertNotAlmostEqual(stream(3, closes)[-1], sma_rsi)

    def test_edge_cases(self):
        self.assertEqual(stream(3, [5, 5, 5, 5, 5])[-1], 50.0)          # flat
        self.assertEqual(stream(3, [1, 2, 3, 4, 5])[-1], 100.0)         # only gains
        self.assertEqual(stream(3, [5, 4, 3, 2, 1])[-1], 0.0)           # only losses
        self.assertEqual(stream(14, list(range(14)))[-1], None)         # 13 changes: not warmed up
        self.assertIsNotNone(stream(14, list(range(15)))[-1])

    def test_matches_independent_implementation(self):
        for seed in range(6):
            c = random_walk("X", weekdays(800), seed).c
            for n in (2, 3, 14):
                a, b = stream(n, c), plain_rsi(n, c)
                self.assertEqual([x is None for x in a], [x is None for x in b])
                for x, y in zip(a, b):
                    if x is not None:
                        self.assertAlmostEqual(x, y, places=9)
                        self.assertTrue(0 <= x <= 100)

    def test_matches_pandas_ewm(self):
        try:
            import pandas as pd
        except ImportError:
            self.skipTest("pandas not installed")
        c = random_walk("X", weekdays(600), 9).c
        n = 14
        s = pd.Series(c).diff()
        g, l = s.clip(lower=0), (-s).clip(lower=0)
        def wilder(x):
            seed = x.iloc[1:n + 1].mean()
            return pd.concat([pd.Series([seed]), x.iloc[n + 1:]], ignore_index=True).ewm(alpha=1 / n, adjust=False).mean()
        ag, al = wilder(g), wilder(l)
        want = (100 - 100 / (1 + ag / al)).tolist()
        got = [v for v in stream(n, c) if v is not None]
        self.assertEqual(len(got), len(want))
        for x, y in zip(got, want):
            self.assertAlmostEqual(x, y, places=8)

    def test_rsi_condition_passes_the_canary(self):
        days = weekdays(700)
        strat = Ensemble("rsi2", [RSIBelow(n=2, level=10)])
        for k in range(3):
            self.assertEqual(check(strat, random_walk("X", days, k), Calendar(days)), [])

if __name__ == "__main__":
    unittest.main()
