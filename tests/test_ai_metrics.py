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

class GrowthTest(unittest.TestCase):
    def test_monthly_growth(self):
        g = M.monthly_growth(10, 20, 4)
        self.assertAlmostEqual((1 + g) ** 4, 2.0, places=12)
        with self.assertRaises(ValueError):
            M.monthly_growth(0, 20, 4)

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

class BandTest(unittest.TestCase):
    def test_band(self):
        self.assertEqual([M.band(v, 500, 1000) for v in (100, 500, 999, 1000)], ["ok", "watch", "watch", "danger"])
        self.assertEqual([M.band(v, 0.05, 0.0, higher_is_worse=False) for v in (0.06, 0.05, 0.0)], ["ok", "watch", "danger"])

class SourcesTest(unittest.TestCase):
    """Every hand-entered number must say where it came from."""

    def setUp(self):
        self.src = json.loads(SOURCES.read_text(encoding="utf-8"))

    def test_every_point_has_a_source_and_valid_date(self):
        from datetime import date
        rows = (self.src["anthropic"]["run_rate_b"] + self.src["openai"]["run_rate_b"]
                + self.src["cds_bps"]["CRWV"] + self.src["cds_bps"]["ORCL"])
        for r in rows:
            self.assertTrue(r["url"].startswith("https://"), r)
            date.fromisoformat(r["date"])
            self.assertGreater(r["value"], 0)
        for r in self.src["anthropic"]["run_rate_b"] + self.src["openai"]["run_rate_b"]:
            self.assertIn(r["kind"], ("filing", "company", "press"))
            self.assertTrue(r.get("quote"))
        for series in (self.src["anthropic"]["run_rate_b"], self.src["openai"]["run_rate_b"]):
            ds = [r["date"] for r in series]
            self.assertEqual(ds, sorted(ds))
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
        # OpenAI: the derived end-of-June point must equal $50B / 1.77 (the reported Q3 growth)
        jun = [r for r in self.src["openai"]["run_rate_b"] if r["date"] == "2026-06-30"][0]
        self.assertAlmostEqual(jun["value"], 50 / 1.77, places=1)
        # prospectus: nine months to Sep 30, 2026 revenue $33.2B; first half $16.3B
        self.assertAlmostEqual(sum(q["revenue_m"][-3:]) / 1e3, 33.2, places=1)
        self.assertAlmostEqual(sum(q["revenue_m"][-3:-1]) / 1e3, 16.3, places=1)

class AnalysisTest(unittest.TestCase):
    def test_builds_from_sources_without_live_data(self):
        src = json.loads(SOURCES.read_text(encoding="utf-8"))
        m = analysis.build(src, {"fundamentals": {}})
        keys = {s["key"] for s in m["signals"]}
        self.assertTrue({"crwv_cds", "crwv_refi", "crwv_cov", "ant_rr", "oai_rr", "ant_qoq", "ant_compute", "orcl_cds"} <= keys)
        self.assertEqual({s["group"] for s in m["signals"]}, {"Demand", "Funding", "Profitability"})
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

class SecQuarterTest(unittest.TestCase):
    """10-Q cash-flow statements are year-to-date; quarters must be derived by differencing."""

    def facts(self, rows, tag="PaymentsToAcquirePropertyPlantAndEquipment"):
        return {"facts": {"us-gaap": {tag: {"units": {"USD": [
            {"start": s, "end": e, "val": v, "form": f, "filed": fd} for s, e, v, f, fd in rows]}}}}}

    def test_ytd_differencing_including_q4_from_the_annual_report(self):
        from tools.ai.fetch import quarters_from_facts
        rows = [("2025-01-01", "2025-03-31", 10, "10-Q", "2025-04-30"),
                ("2025-01-01", "2025-06-30", 25, "10-Q", "2025-07-30"),       # Q2 = 15
                ("2025-01-01", "2025-09-30", 45, "10-Q", "2025-10-30"),       # Q3 = 20
                ("2025-01-01", "2025-12-31", 70, "10-K", "2026-02-01"),       # Q4 = 25
                ("2025-04-01", "2025-06-30", 15, "10-Q", "2025-07-30")]       # a 3-month fact: same Q2
        got = quarters_from_facts(self.facts(rows), ["PaymentsToAcquirePropertyPlantAndEquipment"])
        self.assertEqual(got, [("2025-03-31", 10), ("2025-06-30", 15), ("2025-09-30", 20), ("2025-12-31", 25)])

    def test_restatement_uses_the_latest_filing(self):
        from tools.ai.fetch import quarters_from_facts
        rows = [("2025-01-01", "2025-03-31", 10, "10-Q", "2025-04-30"),
                ("2025-01-01", "2025-03-31", 12, "10-Q", "2026-04-30")]       # restated a year later
        got = quarters_from_facts(self.facts(rows), ["PaymentsToAcquirePropertyPlantAndEquipment"])
        self.assertEqual(got, [("2025-03-31", 12)])

class CompanyListTest(unittest.TestCase):
    def test_fetches_the_big5_and_nvidia(self):
        from tools.ai import fetch
        self.assertEqual(set(fetch.RESULTS_CIKS), set(analysis.BIG5) | {"NVDA"})
        self.assertTrue(all(len(c) == 10 and c.isdigit() for c in fetch.RESULTS_CIKS.values()))

class RefreshFallbackTest(unittest.TestCase):
    """A daily job must not lose a company because one day's fetch failed."""

    def test_failed_company_keeps_its_previous_figures(self):
        import tempfile
        from unittest import mock
        from tools.ai import fetch
        src = json.loads(SOURCES.read_text(encoding="utf-8"))
        old = {"CapitalExpenditure": [["2026-09-30", 1e9]]}
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "ai.json"
            out.write_text(json.dumps({"fundamentals": {"MSFT": old, "NVDA": old}}), encoding="utf-8")
            fresh = {"CapitalExpenditure": [("2026-12-31", 2e9)], "OperatingCashFlow": [], "TotalRevenue": []}

            def sec(cik):
                if cik == fetch.RESULTS_CIKS["MSFT"]:
                    raise OSError("network down")
                return fresh
            with mock.patch.object(fetch, "sec_fundamentals", sec),                  mock.patch.object(fetch, "fundamentals", side_effect=OSError("network down")),                  mock.patch.object(fetch, "new_filings", return_value=[]),                  mock.patch.object(fetch.time, "sleep"):
                data = fetch.refresh(out, src)
        self.assertEqual(data["fundamentals"]["MSFT"], old)                     # kept from the last fetch
        self.assertEqual(data["source"]["MSFT"], "previous fetch")
        self.assertTrue(any(e.startswith("MSFT: no new figures") for e in data["errors"]))
        self.assertEqual(data["fundamentals"]["NVDA"]["CapitalExpenditure"], [("2026-12-31", 2e9)])   # fresh wins

class StandalonePageTest(unittest.TestCase):
    def test_sidebar_links_only_home_and_itself(self):
        import re
        from kit.build import standalone
        from tools import ai
        html = standalone(ai, ("./", "Low-9 / High-9", "pulse"))
        sidebar = html.split('<nav class="nav-links"', 1)[1].split("</nav>", 1)[0]
        self.assertEqual(re.findall(r'href="([^"]+)"', sidebar), ["./", "ai.html"])
        self.assertIn('<a class="brand" href="./">', html)

class ServerEntryPointTest(unittest.TestCase):
    """The server's daily job calls these names; each must still exist and reach its tool."""

    def test_old_names_run_the_tools(self):
        import subprocess, sys
        root = SOURCES.parent.parent.parent
        for name in ("low9_scanner.py", "low9_fetch_pe.py", "low9_score.py", "low9_dashboard_builder.py", "ai_trade.py"):
            r = subprocess.run([sys.executable, str(root / name), "--help"], capture_output=True, text=True, cwd=root)
            if name == "low9_dashboard_builder.py":     # takes positional args only: no --help
                self.assertTrue((root / "tools" / "low9" / "dashboard_builder.py").exists())
                continue
            self.assertEqual(r.returncode, 0, (name, r.stderr[-500:]))
            self.assertIn("usage", r.stdout.lower(), name)

if __name__ == "__main__":
    unittest.main()
