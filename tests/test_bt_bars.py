"""Parsing and validating raw Yahoo chart responses."""
import unittest
from datetime import datetime, timezone

from bt.bars import parse_chart, iso, STOCK_TYPES

OFF = -18000            # US/Eastern standard time

def ts(y, m, d):
    return int(datetime(y, m, d, 14, 30, tzinfo=timezone.utc).timestamp())

def chart(rows, divs=(), splits=(), session_end=None, itype="EQUITY"):
    """rows: [(timestamp, o, h, l, c, v, adjclose)]"""
    t, o, h, l, c, v, a = (list(x) for x in zip(*rows))
    res = {"meta": {"gmtoffset": OFF, "instrumentType": itype}, "timestamp": t,
           "indicators": {"quote": [{"open": o, "high": h, "low": l, "close": c, "volume": v}],
                          "adjclose": [{"adjclose": a}]},
           "events": {"dividends": {str(x): {"date": x, "amount": amt} for x, amt in divs},
                      "splits": {str(x): {"date": x, "numerator": n, "denominator": dn} for x, n, dn in splits}}}
    if session_end:
        res["meta"]["currentTradingPeriod"] = {"regular": {"start": session_end - 23400, "end": session_end}}
    return {"chart": {"result": [res]}}

class ParseTest(unittest.TestCase):
    def test_drops_nulls_nonpositive_and_duplicates_and_repairs_ohlc(self):
        rows = [(ts(2024, 1, 2), 10, 11, 9, 10.5, 100, 10.5),
                (ts(2024, 1, 3), None, 11, 9, 10, 100, 10),          # null -> dropped
                (ts(2024, 1, 4), 10, 11, 9, 0, 100, 0),              # zero close -> dropped
                (ts(2024, 1, 5), 10, 10.2, 9.5, 10.4, 100, 10.4),    # high below close -> repaired
                (ts(2024, 1, 5) + 60, 10, 10.6, 9.5, 10.4, 100, 10.4)]  # same date again -> kept last
        b = parse_chart("X", chart(rows))
        self.assertEqual([iso(d) for d in b.d], ["2024-01-02", "2024-01-05"])
        self.assertEqual(b.issues.get("null_rows"), 1)
        self.assertEqual(b.issues.get("nonpositive_rows"), 1)
        self.assertEqual(b.issues.get("duplicate_dates"), 1)
        self.assertEqual(b.h[1], 10.6)
        self.assertTrue(b.ok)

    def test_ohlc_repair_counts(self):
        b = parse_chart("X", chart([(ts(2024, 1, 2), 10, 9.8, 9, 9.9, 1, 9.9)]))
        self.assertEqual((b.h[0], b.issues.get("ohlc_repaired")), (10, 1))

    def test_partial_bar_dropped_only_if_fetched_before_close(self):
        rows = [(ts(2024, 1, 2), 10, 11, 9, 10, 1, 10), (ts(2024, 1, 3), 10, 11, 9, 10.2, 1, 10.2)]
        end = int(datetime(2024, 1, 3, 21, 0, tzinfo=timezone.utc).timestamp())
        early = parse_chart("X", chart(rows, session_end=end), "2024-01-03T18:00:00+00:00")
        late = parse_chart("X", chart(rows, session_end=end), "2024-01-03T22:00:00+00:00")
        self.assertEqual((len(early), early.issues.get("partial_bar_dropped")), (1, 1))
        self.assertEqual(len(late), 2)

    def test_dividend_on_ex_date_and_cross_checked_against_adjclose(self):
        # 1.00 dividend on 2024-01-04; previous close 50 -> prior prices scaled by 0.98
        rows = [(ts(2024, 1, 2), 50, 50, 50, 50, 1, 49.0),
                (ts(2024, 1, 3), 50, 50, 50, 50, 1, 49.0),
                (ts(2024, 1, 4), 49, 49, 49, 49, 1, 49.0)]
        good = parse_chart("X", chart(rows, divs=[(ts(2024, 1, 4), 1.0)]))
        self.assertEqual(good.div, {2: 1.0})
        self.assertNotIn("dividend_mismatch", good.issues)
        bad = parse_chart("X", chart(rows, divs=[(ts(2024, 1, 4), 3.0)]))
        self.assertEqual(bad.issues.get("dividend_mismatch"), 1)

    def test_unadjusted_split_is_an_error_adjusted_split_is_fine(self):
        base = [(ts(2024, 1, 2), 100, 100, 100, 100, 1, 100)]
        raw = base + [(ts(2024, 1, 3), 50, 50, 50, 50, 1, 50)]         # 2:1 split, history NOT adjusted
        adj = [(ts(2024, 1, 2), 50, 50, 50, 50, 1, 50), (ts(2024, 1, 3), 50.5, 51, 50, 51, 1, 51)]
        split = [(ts(2024, 1, 3), 2, 1)]
        self.assertFalse(parse_chart("X", chart(raw, splits=split)).ok)
        self.assertTrue(parse_chart("X", chart(adj, splits=split)).ok)

    def test_non_stock_instrument_rejected_for_stock_universes(self):
        rows = [(ts(2024, 1, 2), 10, 10, 10, 10, 1, 10)]
        self.assertFalse(parse_chart("GR", chart(rows, itype="MUTUALFUND"), allowed_types=STOCK_TYPES).ok)
        self.assertFalse(parse_chart("FB", chart(rows, itype="ETF"), allowed_types=STOCK_TYPES).ok)
        self.assertTrue(parse_chart("IBM", chart(rows), allowed_types=STOCK_TYPES).ok)
        self.assertTrue(parse_chart("SPY", chart(rows, itype="ETF")).ok)          # benchmarks: any type

    def test_repeated_spike_and_revert_is_corruption(self):
        closes = [10, 10, 25, 10, 10, 25, 10, 10, 4, 10, 10]                    # 3 one-day round trips
        rows = [(ts(2024, 1, 2 + i), c, c, c, c, 1, c) for i, c in enumerate(closes)]
        b = parse_chart("X", chart(rows))
        self.assertEqual(b.issues.get("spike_and_revert"), 3)
        self.assertFalse(b.ok)
        two = parse_chart("X", chart(rows[:7]))                                 # two: kept, counted
        self.assertTrue(two.ok)

if __name__ == "__main__":
    unittest.main()
