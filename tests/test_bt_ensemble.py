"""Ensemble rules on scripted components, spec building, and a dual implementation."""
import unittest

from bt.bars import Calendar
from bt.canary import check
from bt.ensemble import Component, Ensemble, TDSetupComplete, component
from bt.strategies.low9 import DailyLow9
from bt.study import Bar, Study
from tests.bt_helpers import AllMembers, FakeLoader, FakeSnapshot, random_walk, weekdays
from tests import test_bt_dual as dual
from tests.test_bt_dual import plain_td_buy_counts
from tests.test_bt_rsi import plain_rsi

class Scripted(Component):
    """True on the listed bar indexes."""
    type = "scripted"

    def __init__(self, id, on):
        super().__init__(id)
        self.on = set(on)

    def new_state(self):
        return {"i": -1}

    def update(self, st, bar):
        st["i"] += 1
        return st["i"] in self.on

def fires(ens, n=12):
    st, bar, out = ens.new_state(), Bar(), []
    for i in range(n):
        bar.close = 100.0; bar.week_end = False
        if ens.on_bar(st, bar):
            out.append(i)
    return out

class RuleTest(unittest.TestCase):
    def test_all_any_and_k_of_n(self):
        a, b, c = Scripted("a", [2, 5, 7]), Scripted("b", [5, 8]), Scripted("c", [5, 7, 9])
        self.assertEqual(fires(Ensemble("e", [a, b, c], rule="all")), [5])
        self.assertEqual(fires(Ensemble("e", [a, b, c], rule="any")), [2, 5, 7])     # 7,8,9 consecutive: one fire
        self.assertEqual(fires(Ensemble("e", [a, b, c], rule=2)), [5, 7])

    def test_within_window(self):
        a, b = Scripted("a", [3]), Scripted("b", [5])
        self.assertEqual(fires(Ensemble("e", [a, b], within=3)), [5])      # a was 2 bars ago (< 3)
        self.assertEqual(fires(Ensemble("e", [a, b], within=2)), [])       # 2 bars ago is too old

    def test_anchor_must_be_true_on_the_bar(self):
        a, b = Scripted("a", [5]), Scripted("b", [3])
        self.assertEqual(fires(Ensemble("e", [a, b], within=3, anchor="a")), [5])
        a2, b2 = Scripted("a", [3]), Scripted("b", [5])
        self.assertEqual(fires(Ensemble("e", [a2, b2], within=3, anchor="a")), [])   # a not true on bar 5

    def test_fires_once_while_condition_holds(self):
        a = Scripted("a", [2, 3, 4, 8])
        self.assertEqual(fires(Ensemble("e", [a])), [2, 8])

    def test_spec_validation(self):
        spec = {"name": "x", "components": [{"id": "td", "type": "td_setup", "count": 9},
                                            {"id": "rsi", "type": "rsi_below", "n": 2, "level": 10}],
                "anchor": "td"}
        e = Ensemble.from_spec(spec)
        self.assertEqual(e.anchor, 0)
        self.assertIn("rsi_below(n=2, level=10)", e.description)
        with self.assertRaises(ValueError):
            component({"type": "macd"})
        with self.assertRaises(ValueError):
            Ensemble("x", [Scripted("a", []), Scripted("a", [])])
        with self.assertRaises(ValueError):
            Ensemble("x", [Scripted("a", [])], anchor="zzz")
        with self.assertRaises(ValueError):
            Ensemble("x", [Scripted("a", [])], rule=3)

class EquivalenceTest(unittest.TestCase):
    def test_single_component_equals_the_plain_strategy(self):
        days = weekdays(900)
        cal = Calendar(days)
        from bt.canary import signals
        for k in range(4):
            b = random_walk("X", days, k)
            self.assertEqual(signals(Ensemble("e", [TDSetupComplete()]), b, cal), signals(DailyLow9(), b, cal))

    def test_ensembles_pass_the_canary(self):
        days = weekdays(900)
        spec = {"name": "e", "within": 3, "anchor": "td",
                "components": [{"id": "td", "type": "td_setup"}, {"id": "rsi", "type": "rsi_below", "n": 2, "level": 10},
                               {"id": "trend", "type": "close_above_sma", "n": 200}]}
        for k in range(3):
            self.assertEqual(check(Ensemble.from_spec(spec), random_walk("X", days, k), Calendar(days)), [])

class EnsembleDualTest(dual.DualTest):
    """The study of an ensemble must equal a plain re-implementation: TD counts and RSI
    computed independently, combined by hand, outcomes by brute force."""

    def test_random_walks(self):
        days = weekdays(2000)
        bars = {f"S{k}": random_walk(f"S{k}", days, seed=300 + k, vol=0.03) for k in range(30)}
        ld = FakeLoader(bars, days)
        uni = AllMembers(bars)
        spec = {"name": "low9_rsi", "anchor": "td", "within": 3,
                "components": [{"id": "td", "type": "td_setup", "count": 9},
                               {"id": "rsi", "type": "rsi_below", "n": 2, "level": 10}]}

        def plain_fires(b):
            td = plain_td_buy_counts(b.c)
            rsi = plain_rsi(2, b.c)
            low = [v is not None and v < 10 for v in rsi]
            out, was = [], False
            for i in range(len(b)):
                recent = any(low[j] for j in range(max(0, i - 2), i + 1))
                on = td[i] == 9 and recent
                out.append(on and not was)
                was = on
            return out

        st = Study(FakeSnapshot(ld.bars), uni, [Ensemble.from_spec(spec)], horizons=(5, 10, 20, 60), cost_bps=5,
                   start="2000-01-01", loader=ld).run(progress=False)
        self.assertGreater(self.compare(st, ld, bars, uni.mask, name="low9_rsi", fires_fn=plain_fires), 30)

    test_random_walks_short_side = None
    test_real_snapshot_symbols = None

if __name__ == "__main__":
    unittest.main()
