"""RSI bullish divergence: behaviour on built scenarios, an independent brute-force version,
look-ahead checks, the weekly low-9 component, and negation as an exact complement."""
import unittest

from bt.bars import Calendar
from bt.canary import check, signals
from bt.ensemble import Ensemble, RSIBullishDivergence, WeeklyTDSetupComplete, component
from bt.strategies.low9 import WeeklyLow9
from bt.study import Bar
from tests.bt_helpers import make_bars, random_walk, weekdays
from tests.test_bt_rsi import plain_rsi

def brute_divergence(lows, closes, n=14, k=2, min_sep=5, max_sep=60, window=1):
    """Written independently: list every swing low with its confirmation bar, then test each bar."""
    rsi = plain_rsi(n, closes)
    T = len(lows)
    pivots = [p for p in range(k, T - k)
              if lows[p] < min(lows[p - k:p]) and lows[p] <= min(lows[p + 1:p + k + 1]) and rsi[p] is not None]
    div = []
    for t in range(T):
        ok = False
        if rsi[t] is not None and t >= k and lows[t] <= min(lows[t - k:t]):
            known = [p for p in pivots if p + k <= t and min_sep <= t - p <= max_sep]
            if known:
                p = max(known)
                ok = lows[t] < lows[p] and rsi[t] > rsi[p]
        div.append(ok)
    return [any(div[max(0, t - window + 1):t + 1]) for t in range(T)]

def run_component(comp, b, cal):
    st, bar, out = comp.new_state(), Bar(), []
    for i in range(len(b)):
        bar.day, bar.open, bar.high, bar.low, bar.close = b.d[i], b.o[i], b.h[i], b.l[i], b.c[i]
        bar.week_end = cal.is_week_end(b.d[i])
        out.append(comp.update(st, bar))
    return out

def walk_with_lows(seed, n):
    b = random_walk("X", weekdays(n), seed)
    b.l = [min(o, c) * (1 - 0.004 * ((i * 7 + seed) % 5)) for i, (o, c) in enumerate(zip(b.o, b.c))]
    return b

class DivergenceTest(unittest.TestCase):
    def scenario(self, first_step, first_n, second_step):
        """Drift up, a first decline to a swing low, a rebound, then a second decline to a lower
        low. RSI at each low reflects how hard and how long each decline was."""
        closes = [100 + 0.2 * i for i in range(30)]
        closes += [closes[-1] - first_step * (i + 1) for i in range(first_n)]   # first decline
        low1 = closes[-1]
        closes += [low1 + 1.0 * (i + 1) for i in range(4)]                     # rebound
        top = closes[-1]
        steps = int((top - (low1 - 0.5)) / second_step) + 1
        closes += [top - second_step * (i + 1) for i in range(steps)]          # second decline, below low1
        closes += [closes[-1] + 1.0, closes[-1] + 2.0, closes[-1] + 3.0]
        days = weekdays(len(closes))
        return make_bars("X", days, closes), Calendar(days), low1

    def test_gentle_second_low_is_a_divergence(self):
        # first decline: 6 large drops (RSI deeply oversold); second: many small drops to a lower low
        b, cal, low1 = self.scenario(first_step=2.5, first_n=6, second_step=0.35)
        fired = [i for i, f in enumerate(run_component(RSIBullishDivergence(), b, cal)) if f]
        self.assertTrue(fired, "expected a bullish divergence on the gentle lower low")
        self.assertTrue(all(b.l[i] < low1 for i in fired))

    def test_harsher_second_low_is_not(self):
        # first decline: 3 small drops; second: a long run of large drops — lower low AND lower RSI
        b, cal, _ = self.scenario(first_step=0.6, first_n=3, second_step=2.0)
        rsi = plain_rsi(14, b.c)
        self.assertFalse(any(run_component(RSIBullishDivergence(), b, cal)),
                         f"RSI path {[round(x, 1) for x in rsi[30:] if x is not None]}")

    def test_daily_matches_brute_force(self):
        for seed in range(8):
            b = walk_with_lows(seed, 900)
            cal = Calendar(b.d)
            for window in (1, 5):
                got = run_component(RSIBullishDivergence(window=window), b, cal)
                self.assertEqual(got, brute_divergence(b.l, b.c, window=window), f"seed {seed} window {window}")
            self.assertGreater(sum(brute_divergence(b.l, b.c)), 3)

    def test_weekly_matches_brute_force_on_finished_weeks(self):
        for seed in range(6):
            b = walk_with_lows(100 + seed, 2600)
            cal = Calendar(b.d)
            got = run_component(RSIBullishDivergence(timeframe="weekly", min_sep=3, max_sep=26), b, cal)
            wl, wc, idx, cur = [], [], [], None
            for i in range(len(b)):
                cur = b.l[i] if cur is None else min(cur, b.l[i])
                if cal.is_week_end(b.d[i]):
                    wl.append(cur); wc.append(b.c[i]); idx.append(i); cur = None
            want_w = brute_divergence(wl, wc, min_sep=3, max_sep=26)
            want = [False] * len(b)
            for j, i in enumerate(idx):
                want[i] = want_w[j]
            self.assertEqual(got, want, f"seed {seed}")

    def test_no_look_ahead(self):
        days = weekdays(900)
        cal = Calendar(days)
        for spec in ({"type": "rsi_bull_divergence"},
                     {"type": "rsi_bull_divergence", "timeframe": "weekly", "min_sep": 3, "max_sep": 26},
                     {"type": "rsi_bull_divergence", "window": 5}):
            strat = Ensemble("d", [component(spec)])
            for seed in range(3):
                self.assertEqual(check(strat, walk_with_lows(seed, 900), cal), [])

class WeeklyLow9ComponentTest(unittest.TestCase):
    def test_component_equals_the_weekly_low9_strategy(self):
        days = weekdays(2500)
        cal = Calendar(days)
        for seed in range(4):
            b = random_walk("X", days, seed)
            self.assertEqual(signals(Ensemble("w", [WeeklyTDSetupComplete()]), b, cal), signals(WeeklyLow9(), b, cal))

    def test_with_and_without_divergence_partition_the_weekly_low9(self):
        days = weekdays(3000)
        cal = Calendar(days)
        div = {"id": "div", "type": "rsi_bull_divergence", "timeframe": "daily", "window": 5}
        with_ = Ensemble.from_spec({"name": "a", "anchor": "w", "components": [{"id": "w", "type": "weekly_td_setup"}, div]})
        without = Ensemble.from_spec({"name": "b", "anchor": "w",
                                      "components": [{"id": "w", "type": "weekly_td_setup"}, dict(div, **{"not": True})]})
        total = 0
        for seed in range(6):
            b = walk_with_lows(seed, 3000)
            base = signals(WeeklyLow9(), b, cal)
            a, c = signals(with_, b, cal), signals(without, b, cal)
            self.assertFalse(any(x and y for x, y in zip(a, c)))                 # never both
            self.assertEqual([x or y for x, y in zip(a, c)], base)                # together: every weekly low-9
            total += sum(base)
        self.assertGreater(total, 10)

if __name__ == "__main__":
    unittest.main()
