"""TD Setup counting against hand-worked series."""
import unittest

from bt.signals import TDSetup, WeeklyTDSetup
from bt.bars import Calendar
from tests.bt_helpers import GOLDEN_CLOSES, GOLDEN_COUNTS, weekdays

def counts(closes, side="buy"):
    td = TDSetup(side)
    return [td.update(c) for c in closes]

class TDSetupTest(unittest.TestCase):
    def test_golden_buy_setup(self):
        self.assertEqual(counts(GOLDEN_CLOSES), GOLDEN_COUNTS)

    def test_sell_setup_mirrors_buy(self):
        self.assertEqual(counts([-c for c in GOLDEN_CLOSES], "sell"), GOLDEN_COUNTS)

    def test_equal_close_blocks_the_flip(self):
        # bar 5 equals the close 4 bars earlier, so bar 6 has no bearish flip and never counts,
        # even though every later close is below the close 4 bars before it.
        closes = [10, 10, 10, 10, 10, 10, 9, 9, 9, 9, 8, 8, 8, 8, 7]
        self.assertEqual(counts(closes), [0] * len(closes))

    def test_interruption_resets_and_needs_new_flip(self):
        closes = [100, 101, 102, 103, 104, 99, 98, 97, 105, 96, 95, 94, 93]
        # 99,98,97 count 1-3; 105 interrupts (105 >= 103); 96 < 104 but bar 8 (105) > bar 4 (104)
        # is a fresh flip -> count restarts at 1.
        self.assertEqual(counts(closes), [0, 0, 0, 0, 0, 1, 2, 3, 0, 1, 2, 3, 4])

    def test_count_continues_past_nine(self):
        c = counts(GOLDEN_CLOSES)
        self.assertEqual(c[13], 9)
        self.assertEqual(c[14], 10)

    def test_peek_does_not_consume(self):
        td = TDSetup("buy")
        for x in GOLDEN_CLOSES[:13]:
            td.update(x)
        self.assertEqual(td.peek(91), 9)
        self.assertEqual(td.peek(91), 9)
        self.assertEqual(td.update(91), 9)

class WeeklyTest(unittest.TestCase):
    def test_counts_only_completed_weeks_and_provisional_midweek(self):
        days = weekdays(5 * 18)                    # 18 full Mon-Fri weeks
        cal = Calendar(days)
        # weekly closes = GOLDEN_CLOSES; inside each week the price drifts toward that close
        daily = []
        for w, wc in enumerate(GOLDEN_CLOSES):
            prev = GOLDEN_CLOSES[w - 1] if w else wc
            daily += [prev + (wc - prev) * k / 5 for k in range(1, 6)]
        wt = WeeklyTDSetup("buy")
        committed = []
        for d, c in zip(days, daily):
            committed.append(wt.update(c, cal.is_week_end(d)))
        fridays = [committed[i] for i in range(4, len(days), 5)]
        self.assertEqual(fridays, GOLDEN_COUNTS)
        # mid-week (Wednesday of week 13) the committed count is still week 12's
        self.assertEqual(committed[13 * 5 + 2], GOLDEN_COUNTS[12])

if __name__ == "__main__":
    unittest.main()
