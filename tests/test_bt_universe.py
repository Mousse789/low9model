"""Point-in-time universe rules."""
import tempfile, unittest
from datetime import date
from pathlib import Path

from bt.universe import SP500, LiquidTopN
from tests.bt_helpers import make_bars, weekdays

def ordn(s):
    return date.fromisoformat(s).toordinal()

class FakeSnap:
    def __init__(self, csv_text):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        (self.dir / "universe").mkdir()
        (self.dir / "universe" / "sp500_history.csv").write_text(csv_text, encoding="utf-8")

HISTORY = ('date,tickers\n'
           '1996-01-02,"AAA,BBB,REUSED"\n'
           '2000-03-01,"AAA,CCC,REUSED"\n'          # BBB leaves, CCC joins
           '2005-06-01,"AAA,CCC"\n')                # REUSED leaves

class SP500Test(unittest.TestCase):
    def setUp(self):
        self.u = SP500(FakeSnap(HISTORY))

    def test_membership_intervals(self):
        days = [ordn(d) for d in ("1995-06-01", "1999-12-31", "2000-03-01", "2010-01-04")]
        self.assertEqual(self.u.mask("AAA", days), [True, True, True, True])     # 1995: backfilled
        self.assertEqual(self.u.mask("BBB", days), [True, True, False, False])
        self.assertEqual(self.u.mask("CCC", [ordn("2000-02-28"), ordn("2000-03-01")]), [False, True])
        self.assertTrue(self.u.backfilled(ordn("1995-06-01")))

    def test_series_starting_after_membership_is_a_different_company(self):
        # REUSED was a member from 1996, but this price series only starts in 2001
        days = [ordn("2001-01-02"), ordn("2003-01-02")]
        self.assertEqual(self.u.mask("REUSED", days), [False, False])
        self.assertIn("REUSED", self.u.mismatched)
        # a series that existed when the company joined is accepted
        self.assertEqual(self.u.mask("CCC", [ordn("1998-01-02"), ordn("2003-01-02")]), [False, True])
        self.assertNotIn("CCC", self.u.mismatched)

class LiquidTest(unittest.TestCase):
    def test_ranked_at_month_end_and_applied_next_month_only(self):
        days = weekdays(130)
        big = make_bars("BIG", days, [10.0] * 130, vols=[1e6] * 130)
        small = make_bars("SMALL", days, [10.0] * 130, vols=[1e3] * 65 + [1e9] * 65)   # becomes huge mid-way
        u = LiquidTopN.build([("BIG", big), ("SMALL", small)], n=1, lookback=20, min_bars=20)
        jump = days[65]
        # the month in which SMALL's volume explodes still uses the previous month's ranking
        self.assertEqual(u.members(jump), frozenset({"BIG"}))
        self.assertEqual(u.members(days[-1]), frozenset({"SMALL"}))

if __name__ == "__main__":
    unittest.main()

class CapNowTest(unittest.TestCase):
    def test_today_market_cap_filter_excludes_small_names_and_funds(self):
        import json
        from bt.universe import CapNow
        snap = FakeSnap(HISTORY)
        listing = [
            {"symbol": "BIG", "name": "Big Industries Inc. Common Stock", "marketCap": "5000000000.00"},
            {"symbol": "EDGE", "name": "Edge Corp", "marketCap": "1000000000"},
            {"symbol": "TINY", "name": "Tiny Co", "marketCap": "999999999"},
            {"symbol": "CEF", "name": "BlackRock Example Income Trust", "marketCap": "2000000000"},
            {"symbol": "MUN", "name": "Nuveen Muni Value Fund", "marketCap": "3000000000"},
            {"symbol": "REIT", "name": "Federal Realty Investment Trust", "marketCap": "8000000000"},
            {"symbol": "BIGW", "name": "Big Industries Warrants", "marketCap": "9000000000"},
            {"symbol": "NA", "name": "No Cap Corp", "marketCap": ""},
        ]
        (snap.dir / "universe" / "listing_nasdaq.json").write_text(json.dumps(listing), encoding="utf-8")
        snap.manifest = {"universe_fetched": "2026-10-03T00:00:00+00:00"}
        u = CapNow(snap)
        self.assertEqual(u.pool, ["BIG", "EDGE", "REIT"])               # REIT "Trust" kept; fund trusts dropped
        self.assertEqual(u.funds_excluded, ["CEF", "MUN"])
        self.assertEqual(u.mask("BIG", [1, 2, 3]), [True, True, True])  # whole history
        self.assertEqual(u.mask("TINY", [1, 2]), [False, False])
