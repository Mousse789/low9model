"""The live scanner must count setups exactly as the backtests do."""
import unittest
from datetime import date

from bt.bars import Calendar
from bt.signals import TDSetup, WeeklyTDSetup
from tools.low9 import scanner
from tests.bt_helpers import GOLDEN_CLOSES, GOLDEN_COUNTS, random_walk, weekdays

EPOCH = date(1970, 1, 1).toordinal()

def rows_for(b):
    """Scanner input: (unix timestamp at 14:30 UTC, close)."""
    return [((d - EPOCH) * 86400 + 52200, c) for d, c in zip(b.d, b.c)]

class LiveScannerAlignmentTest(unittest.TestCase):
    def test_daily_counts_match_bt(self):
        self.assertEqual(scanner.setup_count(GOLDEN_CLOSES, "buy"), GOLDEN_COUNTS)
        # the price-flip rule applies live too: no count after an equal close
        self.assertEqual(scanner.setup_count([10] * 6 + [9] * 4 + [8] * 4, "buy"), [0] * 14)
        for seed in range(5):
            c = random_walk("X", weekdays(600), seed).c
            for side in ("buy", "sell"):
                td = TDSetup(side)
                self.assertEqual(scanner.setup_count(c, side), [td.update(x) for x in c])

    def test_weekly_asof_counts_match_bt(self):
        days = weekdays(700)
        cal = Calendar(days)
        for seed in range(5):
            b = random_walk("X", days, seed)
            for side in ("buy", "sell"):
                wt, want = WeeklyTDSetup(side), []
                for d, c in zip(b.d, b.c):
                    wt.update(c, cal.is_week_end(d) and d != days[-1])
                    want.append(wt.provisional)
                self.assertEqual(scanner.weekly_asof_counts(rows_for(b), side), want)

    def test_live_weekly_count_equals_count_over_weekly_closes(self):
        b = random_walk("X", weekdays(503), seed=11)            # ends mid-week (a Wednesday)
        rows = rows_for(b)
        weekly_closes = scanner.to_weekly(rows)                 # last week is the partial one
        self.assertEqual(scanner.weekly_asof_counts(rows, "buy")[-1],
                         scanner.setup_count(weekly_closes, "buy")[-1])

if __name__ == "__main__":
    unittest.main()
