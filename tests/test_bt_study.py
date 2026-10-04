"""Signal-study outcomes against hand-computed answers."""
import unittest

from bt.bars import iso
from bt.study import Study
from bt.strategies.low9 import DailyLow9, DailyHigh9
from tests.bt_helpers import (AllMembers, FakeLoader, FakeSnapshot, GOLDEN_CLOSES, GOLDEN_OPENS,
                              make_bars, weekdays)

COST = 10 / 1e4

def run(bars_by_sym, days, horizons=(1, 2, 3), universe=None, strategies=None, **kw):
    ld = FakeLoader(bars_by_sym, days)
    st = Study(FakeSnapshot(ld.bars), universe or AllMembers(bars_by_sym), strategies or [DailyLow9()],
               horizons=horizons, cost_bps=10, start="2000-01-01", loader=ld, **kw)
    return st.run(progress=False)

def only_signal(st, h):
    g = st.sig["daily_low9"][h].by_date
    assert len(g) == 1, g
    (day, (n, w, s, x)), = g.items()
    return day, n, w, s

class GoldenStudyTest(unittest.TestCase):
    def setUp(self):
        self.days = weekdays(40)
        self.bars = make_bars("G", self.days, GOLDEN_CLOSES, GOLDEN_OPENS, divs={15: 0.50})

    def test_entry_next_open_exit_close_with_dividend_and_costs(self):
        st = run({"G": self.bars}, self.days)
        # signal on bar 13; entry = open of bar 14 = 90.5
        expected = {
            1: (93 * (1 - COST)) / (90.5 * (1 + COST)) - 1,            # exit close bar 14
            2: (96 * (1 - COST) + 0.50) / (90.5 * (1 + COST)) - 1,     # exit close bar 15, dividend ex bar 15
            3: (97 * (1 - COST) + 0.50) / (90.5 * (1 + COST)) - 1,     # exit close bar 16
        }
        for h, exp in expected.items():
            day, n, w, s = only_signal(st, h)
            self.assertEqual(day, self.days[13])
            self.assertEqual((n, w), (1, 1))
            self.assertAlmostEqual(s, exp, places=12)

    def test_short_side_high9(self):
        # mirror image of the golden series: the TD SELL setup completes on bar 13
        closes = [200 - c for c in GOLDEN_CLOSES]
        opens = [200 - o for o in GOLDEN_OPENS]                      # entry = open of bar 14 = 109.5
        st = run({"M": make_bars("M", self.days, closes, opens, divs={15: 0.50})}, self.days,
                 strategies=[DailyHigh9()])
        expected = {
            1: (109.5 * (1 - COST) - 107 * (1 + COST)) / 109.5,             # price fell: a winning short
            2: (109.5 * (1 - COST) - 104 * (1 + COST) - 0.50) / 109.5,      # the short pays the dividend
        }
        for h, exp in expected.items():
            g = st.sig["daily_high9"][h].by_date
            (day, (n, w, s, x)), = g.items()
            self.assertEqual((day, n, w), (self.days[13], 1, 1))
            self.assertAlmostEqual(s, exp, places=12)
        # short signals are compared with random SHORT entries, not random longs
        res = st.results(B=50)["strategies"]["daily_high9"]
        self.assertEqual(res["direction"], "short")
        n_s, w_s, _, _ = st.base_by_dir["short"][1].totals()
        n_l, w_l, _, _ = st.base_by_dir["long"][1].totals()
        self.assertNotAlmostEqual(w_s / n_s, w_l / n_l)
        self.assertAlmostEqual(res["horizons"][1]["all"]["base_rate"], w_s / n_s)

    def test_signal_on_final_bar_cannot_trade(self):
        bars = make_bars("G", self.days, GOLDEN_CLOSES[:14])           # series ends on the signal bar
        st = run({"G": bars}, self.days[:14])
        self.assertEqual(st.sig["daily_low9"][1].by_date, {})
        self.assertEqual(st.counts["skipped_no_entry"], 1)

    def test_window_past_end_of_current_data_is_not_counted(self):
        st = run({"G": self.bars}, self.days[:len(GOLDEN_CLOSES)], horizons=(10,))
        self.assertEqual(st.sig["daily_low9"][10].by_date, {})
        self.assertEqual(st.counts["unresolved"], 1)

    def test_series_that_ended_exits_at_last_close(self):
        # calendar runs 22 days past the stock's last bar -> treated as delisted
        st = run({"G": self.bars}, self.days, horizons=(10,))
        day, n, w, s = only_signal(st, 10)
        exp = (98 * (1 - COST) + 0.50) / (90.5 * (1 + COST)) - 1      # last close = bar 17
        self.assertAlmostEqual(s, exp, places=12)
        self.assertEqual(st.counts["ended_early_exits"], 1)

    def test_non_member_signal_is_ignored(self):
        class NotOnSignalDay(AllMembers):
            def mask(s, sym, days):
                return [d != self.days[13] for d in days]
        st = run({"G": self.bars}, self.days, universe=NotOnSignalDay({"G": 0}))
        self.assertEqual(st.sig["daily_low9"][1].by_date, {})

    def test_holdout_excludes_windows_that_reach_it(self):
        st = run({"G": self.bars}, self.days, holdout_from=iso(self.days[15]))
        self.assertEqual(len(st.sig["daily_low9"][1].by_date), 1)      # exit bar 14 < holdout
        self.assertEqual(st.sig["daily_low9"][2].by_date, {})          # exit bar 15 = holdout

    def test_base_rate_counts_every_eligible_day(self):
        st = run({"G": self.bars}, self.days, horizons=(1,))
        n = sum(g[0] for g in st.base[1].by_date.values())
        self.assertEqual(n, len(GOLDEN_CLOSES) - 1)                    # every bar with a next bar

if __name__ == "__main__":
    unittest.main()
