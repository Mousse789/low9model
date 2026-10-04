"""Portfolio simulation: fill rules, a known-answer strategy, and agreement with the study."""
import unittest

from bt.sim import Order, Sim, Low9Portfolio
from bt.study import Study
from bt.strategies.low9 import DailyLow9
from tests.bt_helpers import AllMembers, FakeLoader, make_bars, random_walk, weekdays, FakeSnapshot

class Scripted:
    """Issues pre-set orders on given days (by bar index)."""
    name = "scripted"

    def __init__(self, days, script):
        self.script = {days[i]: orders for i, orders in script.items()}

    def new_state(self):
        return None

    def on_bar(self, st, bar):
        return False

    def orders(self, day, fired, book, closes):
        return [Order(*a, **k) for a, k in self.script.get(day, [])]

def sim_on(bars, days, script, **kw):
    ld = FakeLoader({"X": bars}, days)
    s = Sim(ld, AllMembers(["X"]), Scripted(days, script), start="2000-01-01", initial=10_000,
            cost_bps=0, **kw)
    return s.run()

class FillRuleTest(unittest.TestCase):
    def setUp(self):
        self.days = weekdays(6)

    def bars(self, day2):
        o, h, l, c = day2
        return make_bars("X", self.days, [10, 10, c, c, c, c], [10, 10, o, c, c, c],
                         [10, 10, h, c, c, c], [10, 10, l, c, c, c])

    def run_case(self, day2, orders_day1):
        script = {0: [(("X", 100, "moo"), {})], 1: orders_day1}
        return sim_on(self.bars(day2), self.days, script)

    def exit_price(self, s):
        sells = [f for f in s.ledger.fills if f.qty < 0]
        return sells[0].price if sells else None

    def test_market_on_open_buy_fills_next_open(self):
        s = self.run_case((10, 10, 10, 10), [])
        self.assertEqual((s.ledger.fills[0].day, s.ledger.fills[0].price), (self.days[1], 10.0))

    def test_stop_gapped_through_fills_at_open(self):
        s = self.run_case((9.0, 9.2, 8.8, 9.1), [(("X", -100, "stop", 9.5), {})])
        self.assertEqual(self.exit_price(s), 9.0)
        # opens below the stop, then trades back above it: still filled at the open, not the stop
        s = self.run_case((9.0, 9.7, 8.8, 9.6), [(("X", -100, "stop", 9.5), {})])
        self.assertEqual(self.exit_price(s), 9.0)

    def test_stop_touched_intraday_fills_at_stop(self):
        s = self.run_case((9.8, 10.0, 9.4, 9.9), [(("X", -100, "stop", 9.5), {})])
        self.assertEqual(self.exit_price(s), 9.5)

    def test_limit_fills_at_limit_or_better_open(self):
        self.assertEqual(self.exit_price(self.run_case((10.2, 10.6, 10.1, 10.3), [(("X", -100, "limit", 10.5), {})])), 10.5)
        self.assertEqual(self.exit_price(self.run_case((10.7, 10.9, 10.6, 10.8), [(("X", -100, "limit", 10.5), {})])), 10.7)

    def test_stop_and_limit_same_bar_assumes_stop(self):
        s = self.run_case((10.0, 10.6, 9.4, 10.0), [(("X", -100, "limit", 10.5), {}), (("X", -100, "stop", 9.5), {})])
        self.assertEqual(self.exit_price(s), 9.5)
        self.assertEqual(s.counts["cancelled_no_position"], 1)

    def test_buy_reduced_to_available_cash(self):
        s = self.run_case((10, 10, 10, 10), [(("X", 10_000, "moo"), {})])
        self.assertEqual(s.counts["reduced_for_cash"], 1)
        self.assertGreaterEqual(s.ledger.cash, 0)

class KnownAnswerTest(unittest.TestCase):
    def test_buy_and_hold_matches_hand_calculation(self):
        days = weekdays(30)
        b = random_walk("X", days, seed=3)
        b.div = {10: 0.40, 20: 0.40}
        qty = 10_000 / b.o[1]                         # all cash at bar 1's open, no costs
        s = sim_on(b, days, {0: [(("X", qty, "moo"), {})]}, fractional=True)
        expected = qty * b.c[-1] + qty * 0.80
        self.assertAlmostEqual(s.equity_curve[-1][1], expected, places=6)

class StudyAgreementTest(unittest.TestCase):
    """With unlimited slots, fractional shares and no cash limit, every simulated trade
    must equal the study's outcome for the same signal — two code paths, one answer."""

    def test_trades_match_study_outcomes(self):
        days = weekdays(1200)
        bars = {f"S{k}": random_walk(f"S{k}", days, seed=100 + k) for k in range(20)}
        for k, b in enumerate(bars.values()):          # quarterly dividends on half the names
            if k % 2:
                b.div = {i: 0.15 for i in range(30, len(days), 63)}
        ld = FakeLoader(bars, days)
        uni = AllMembers(bars)
        for hold in (2, 5, 10):
            st = Study(FakeSnapshot(ld.bars), uni, [DailyLow9()], horizons=(hold,), cost_bps=5,
                       start="2000-01-01", loader=ld).run(progress=False)
            want = {}
            for sym, day, net, _ in st.events["daily_low9"]:
                b = bars[sym]
                want[(sym, b.d[b.d.index(day) + 1])] = net
            sim = Sim(ld, uni, Low9Portfolio(DailyLow9(), slots=10 ** 6, hold=hold), start="2000-01-01",
                      initial=1e12, cost_bps=5, fractional=True).run()
            got = {(t.sym, t.entry_day): t.ret for t in sim.ledger.trades}
            self.assertEqual(set(got), set(want), f"hold={hold}: different trades")
            for k, v in want.items():
                self.assertAlmostEqual(got[k], v, places=9, msg=f"hold={hold} {k}")
            self.assertGreater(len(got), 100)

if __name__ == "__main__":
    unittest.main()
