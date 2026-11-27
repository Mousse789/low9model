"""AI Trade page: calculations against hand-worked values, and the curated data's integrity."""
import json, math, unittest
from pathlib import Path

from tools.ai import metrics as M
from tools.ai import analysis

SOURCES = Path(__file__).resolve().parent.parent / "tools" / "ai" / "sources.json"

class CreditTest(unittest.TestCase):
    def test_cds_default_probability_by_hand(self):
        # 1,314 bps, 40% recovery: hazard = 0.1314 / 0.6 = 0.219 per year
        self.assertAlmostEqual(M.cds_default_probability(1314, 1), 1 - math.exp(-0.219), places=12)
        self.assertAlmostEqual(M.cds_default_probability(1314, 5), 1 - math.exp(-1.095), places=12)
        self.assertAlmostEqual(round(M.cds_default_probability(1314, 5), 2), 0.67)   # the widely reported ~67-68%
        self.assertEqual(M.cds_default_probability(0, 5), 0.0)
        with self.assertRaises(ValueError):
            M.cds_default_probability(100, 5, recovery=1.0)

    def test_naive_distance_to_default_by_hand(self):
        E, F, sE, mu = 60.0, 40.0, 0.50, 0.05
        sD = 0.05 + 0.25 * sE                                   # 0.175
        sV = 0.6 * sE + 0.4 * sD                                # 0.37
        dd = (math.log(100 / 40) + (mu - 0.5 * sV ** 2)) / sV
        got_dd, got_pd = M.naive_distance_to_default(E, F, sE, mu)
        self.assertAlmostEqual(got_dd, dd, places=12)
        self.assertAlmostEqual(got_pd, 0.5 * (1 + math.erf(-dd / math.sqrt(2))), places=12)
        # more debt, more volatility, worse drift -> more risk
        self.assertGreater(M.naive_distance_to_default(E, 80, sE, mu)[1], got_pd)
        self.assertGreater(M.naive_distance_to_default(E, F, 1.0, mu)[1], got_pd)
        self.assertGreater(M.naive_distance_to_default(E, F, sE, -0.4)[1], got_pd)

    def test_kmv_default_point(self):
        self.assertEqual(M.kmv_default_point(10_572, 36_301), 10_572 + 18_150.5)

class GrowthTest(unittest.TestCase):
    def test_monthly_growth_and_doubling(self):
        g = M.monthly_growth(10, 20, 4)
        self.assertAlmostEqual((1 + g) ** 4, 2.0, places=12)
        self.assertAlmostEqual(M.doubling_months(g), 4.0, places=9)
        self.assertIsNone(M.doubling_months(-0.01))

    def test_log_interpolation_and_windows(self):
        pts = [("2026-01-01", 10.0), ("2026-03-01", 40.0)]               # x4 over 59 days
        mid = M.value_at(pts, "2026-01-30")                              # 29 of 59 days
        self.assertAlmostEqual(mid, 10 * 4 ** (29 / 59), places=9)
        self.assertIsNone(M.value_at(pts, "2025-12-31"))
        # constant growth: every window gives the same monthly rate
        pts = [(f"2026-{m:02d}-01", 10 * 1.1 ** (m - 1)) for m in range(1, 13)]
        a = M.window_growth(pts, "2026-12-01", 3)
        b = M.window_growth(pts, "2026-09-01", 3)
        self.assertAlmostEqual(a, b, places=2)
        self.assertEqual(M.trend_label(a, b), "steady")
        self.assertEqual(M.trend_label(0.05, 0.15), "slowing")
        self.assertEqual(M.trend_label(0.15, 0.05), "accelerating")

    def test_qoq(self):
        self.assertEqual(M.qoq([100, 150, 75])[1:], [0.5, -0.5])

class MarketTest(unittest.TestCase):
    def test_drawdown_sma_relative(self):
        self.assertAlmostEqual(M.drawdown([10, 20, 15]), -0.25)
        self.assertEqual(M.sma([1, 2, 3, 4], 2), 3.5)
        self.assertAlmostEqual(M.rel_return([100, 110], [100, 105], 1), 0.05)

    def test_realized_vol_of_constant_growth_is_zero(self):
        self.assertAlmostEqual(M.realized_vol([100 * 1.001 ** i for i in range(300)]), 0.0, places=9)

    def test_band(self):
        self.assertEqual([M.band(v, 500, 1000) for v in (100, 500, 999, 1000)], ["ok", "watch", "watch", "danger"])
        self.assertEqual([M.band(v, 0.05, 0.0, higher_is_worse=False) for v in (0.06, 0.05, 0.0)], ["ok", "watch", "danger"])

class SourcesTest(unittest.TestCase):
    """Every hand-entered number must say where it came from."""

    def setUp(self):
        self.src = json.loads(SOURCES.read_text(encoding="utf-8"))

    def test_every_point_has_a_source_and_valid_date(self):
        from datetime import date
        rows = self.src["anthropic"]["run_rate_b"] + self.src["cds_bps"]["CRWV"] + self.src["cds_bps"]["ORCL"]
        for r in rows:
            self.assertTrue(r["url"].startswith("https://"), r)
            date.fromisoformat(r["date"])
            self.assertGreater(r["value"], 0)
        for r in self.src["anthropic"]["run_rate_b"]:
            self.assertIn(r["kind"], ("filing", "company", "press"))
            self.assertTrue(r.get("quote"))
        for r in self.src["cds_bps"]["CRWV"] + self.src["cds_bps"]["ORCL"]:
            self.assertIn(r["confidence"], ("high", "low"))
        dates = [r["date"] for r in self.src["anthropic"]["run_rate_b"]]
        self.assertEqual(dates, sorted(dates))

    def test_filing_arithmetic_is_consistent(self):
        cw = self.src["coreweave"]
        liq = cw["liquidity_m"]
        self.assertEqual(liq["cash"] + liq["marketable_securities"] + liq["facility_availability"], liq["total"])
        mat = cw["maturities_m"]
        self.assertEqual(sum(v for k, v in mat.items() if k != "total"), mat["total"])
        q = self.src["anthropic"]["quarters"]
        self.assertEqual(len({len(q["labels"]), len(q["ends"]), len(q["revenue_m"]), len(q["compute_m"])}), 1)
        # prospectus: nine months to Sep 30, 2026 revenue $33.2B; first half $16.3B
        self.assertAlmostEqual(sum(q["revenue_m"][-3:]) / 1e3, 33.2, places=1)
        self.assertAlmostEqual(sum(q["revenue_m"][-3:-1]) / 1e3, 16.3, places=1)

class AnalysisTest(unittest.TestCase):
    def test_builds_from_sources_without_live_data(self):
        src = json.loads(SOURCES.read_text(encoding="utf-8"))
        m = analysis.build(src, {"prices": {}, "fundamentals": {}, "fred": {}})
        keys = {s["key"] for s in m["signals"]}
        self.assertTrue({"crwv_cds", "crwv_refi", "crwv_cov", "ant_rr", "ant_qoq", "ant_compute", "orcl_cds"} <= keys)
        for s in m["signals"]:
            self.assertIn(s["status"], ("ok", "watch", "danger"))
            self.assertTrue(s["rule"] and s["source"])

    def test_stale_flag_when_company_reported_newer_results(self):
        src = json.loads(SOURCES.read_text(encoding="utf-8"))
        live = {"fundamentals": {"NVDA": {"TotalRevenue": [["2026-04-30", 80e9], ["2026-07-31", 96e9]]}},
                "results_filings": {"NVDA": {"data_quarter": "2026-07-31",
                                             "newer": [{"date": "2026-11-17", "form": "8-K", "url": "https://x"}]}}}
        nv = [s for s in analysis.build(src, live)["signals"] if s["key"] == "nvda"][0]
        self.assertEqual(nv["stale"][0]["sym"], "NVDA")

if __name__ == "__main__":
    unittest.main()
