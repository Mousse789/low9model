"""Accuracy audit: python -m bt audit [--offline] [--mutations] [--quick]

Runs every check below against the current snapshot, code and result files, and writes
bt/audits/<date>.md. Each check reports PASS, FAIL, WARN (needs a human look) or INFO.

  data      file integrity · trading calendar · reference index closes · FRED S&P 500 ·
            known splits · Nasdaq prices/dividends (independent source) · S&P membership
  code      verification suite · planted-bug mutations · independent full reproduction ·
            determinism · look-ahead canary on real data · live scanner vs backtest ·
            simulation re-run
  stats     interval calibration on simulated clustered data
  site      pages show exactly the numbers in the result files
  results   every result file traces to this snapshot and to committed code
"""
import json, random, re, subprocess, sys, time, unittest, urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

from .bars import Loader, iso
from .snapshot import Snapshot

ROOT = Path(__file__).resolve().parent.parent
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124 Safari/537.36")

class Audit:
    def __init__(self, snap_id="latest", offline=False, quick=False):
        self.snap = Snapshot(snap_id)
        self.loader = Loader(self.snap)
        self.offline, self.quick = offline, quick
        self.findings = []          # (section, check, level, detail)

    def add(self, section, check, level, detail):
        self.findings.append((section, check, level, detail))
        print(f"  [{level:4}] {section}/{check}: {detail}", flush=True)

    def run_check(self, section, name, fn):
        t0 = time.time()
        try:
            fn()
        except Exception as e:                      # a crashing check is itself a finding
            import traceback; traceback.print_exc()
            self.add(section, name, "FAIL", f"check crashed: {e!r}")
        print(f"         ({time.time() - t0:.0f}s)", flush=True)

    # ======================= data =======================
    def data_integrity(self):
        syms = self.snap.symbols("ok")
        for s in syms:
            self.snap.read_raw(s)                   # raises on any hash mismatch
        self.add("data", "integrity", "PASS", f"all {len(syms):,} raw files match their manifest sha256; "
                 f"snapshot fingerprint {self.snap.fingerprint()}")

    def data_calendar(self):
        cal = self.loader.cal.days
        weekend = [iso(d) for d in cal if date.fromordinal(d).weekday() >= 5]
        closed = ["2001-09-11", "2001-09-12", "2001-09-13", "2001-09-14", "2012-10-29", "2012-10-30",
                  "2004-06-11", "2007-01-02", "2018-12-05", "2025-01-09", "1994-04-27",
                  "2019-07-04", "2020-12-25", "2023-11-23", "2024-01-01"]
        opened = ["2001-09-17", "2012-10-31", "2020-03-16", "2008-10-15", "2024-12-24"]
        present = {iso(d) for d in cal}
        bad = [d for d in closed if d in present] + [f"missing {d}" for d in opened if d not in present]
        per_year = {}
        for d in cal:
            per_year[date.fromordinal(d).year] = per_year.get(date.fromordinal(d).year, 0) + 1
        last_full = date.fromordinal(cal[-1]).year - 1
        odd = {y: n for y, n in per_year.items() if 1990 <= y <= last_full and not 248 <= n <= 254}
        if weekend or bad or odd:
            self.add("data", "calendar", "FAIL", f"weekend days {weekend[:5]}, closure problems {bad}, odd years {odd}")
        else:
            self.add("data", "calendar", "PASS", f"{len(cal):,} trading days, none on weekends; {len(closed)} known closures "
                     f"absent, {len(opened)} known sessions present; 248–254 days in every full year 1990–{last_full}")

    def data_reference_closes(self):
        # well-documented S&P 500 closes (market tops/bottoms and crash days)
        ref = {"2000-03-24": 1527.46, "2002-10-09": 776.76, "2007-10-09": 1565.15, "2008-10-15": 907.84,
               "2009-03-09": 676.53, "2020-03-23": 2237.40, "2022-01-03": 4796.56}
        g = self.loader.load("^GSPC", check_calendar=False)
        pos = {iso(d): i for i, d in enumerate(g.d)}
        bad = {d: (round(g.c[pos[d]], 2) if d in pos else None, v) for d, v in ref.items()
               if d not in pos or abs(g.c[pos[d]] - v) > 0.006}
        self.add("data", "reference-closes", "FAIL" if bad else "PASS",
                 f"mismatches {bad}" if bad else f"{len(ref)} documented S&P 500 closes match to the cent (dates not shifted)")

    def data_fred(self):
        if self.offline:
            return self.add("data", "fred-sp500", "INFO", "skipped (offline)")
        raw = _get("https://fred.stlouisfed.org/graph/fredgraph.csv?id=SP500", ua="bt-audit/1.0").decode()
        fred = {}
        for line in raw.splitlines()[1:]:
            d, v = line.split(",")
            if v not in (".", ""):
                fred[d] = float(v)
        g = self.loader.load("^GSPC", check_calendar=False)
        ours = {iso(d): c for d, c in zip(g.d, g.c)}
        common = sorted(set(fred) & set(ours))
        diffs = [(d, round(ours[d], 2), fred[d]) for d in common if abs(ours[d] - fred[d]) > 0.011]
        only_fred = sorted(set(fred) - set(ours))
        # Index levels feed only the market-regime definitions (the calendar uses dates, the
        # benchmark uses SPY). Would the official closes change any regime classification?
        from . import regimes
        days, closes = list(g.d), list(g.c)
        fixed = [fred.get(iso(d), c) for d, c in zip(days, closes)]
        flips = {}
        for name, (_, fn) in regimes.DEFINITIONS.items():
            a, b = fn(days, closes), fn(days, fixed)
            changed = [iso(d) for d in a if d in b and a[d] != b[d]]
            if changed:
                flips[name] = changed
        worst = max((abs(y / f - 1) for _, y, f in diffs), default=0.0)
        if only_fred or flips or len(diffs) > 0.01 * len(common):
            level = "FAIL"
        elif diffs:
            level = "WARN"
        else:
            level = "PASS"
        self.add("data", "fred-sp500", level,
                 f"{len(common):,} days vs the Federal Reserve's S&P 500 series (official S&P DJI closes, "
                 f"{common[0]} → {common[-1]}): {len(common) - len(diffs):,} agree to the cent; {len(diffs)} differ "
                 f"(largest {100 * worst:.3f}%: {diffs}); {len(only_fred)} official days missing here. "
                 + ("Using the official closes changes NO regime classification under any definition, and nothing "
                    "else uses index levels — no effect on any result." if not flips else f"REGIME CHANGES: {flips}"))

    def data_splits(self):
        known = [("AAPL", "2014-06-09", 7), ("AAPL", "2020-08-31", 4), ("TSLA", "2020-08-31", 5),
                 ("TSLA", "2022-08-25", 3), ("NVDA", "2021-07-20", 4), ("NVDA", "2024-06-10", 10),
                 ("GOOGL", "2022-07-18", 20), ("AMZN", "2022-06-06", 20)]
        bad = []
        for sym, d, ratio in known:
            b = self.loader.load(sym)
            hit = [(iso(b.d[i]), r) for i, r in b.splits if abs(b.d[i] - date.fromisoformat(d).toordinal()) <= 3]
            i = b.index_on_or_after(date.fromisoformat(d).toordinal())
            move = b.c[i] / b.c[i - 1]
            if not hit or abs(hit[0][1] - ratio) > 1e-6 or abs(move - 1) > 0.25:
                bad.append(f"{sym} {d}: events {hit}, close move {move:.2f}x")
        self.add("data", "splits", "FAIL" if bad else "PASS",
                 "; ".join(bad) if bad else f"{len(known)} known splits recorded with the right ratio and prices "
                 f"continuous across each (history adjusted)")

    def data_nasdaq(self):
        """Compare with Nasdaq's daily prices. Sources differ in how they adjust history for
        spin-offs (Yahoo scales earlier prices like a split, or books the spun-off value as a
        dividend; Nasdaq may leave history unadjusted), so price LEVELS can differ for years
        while every daily RETURN agrees. The backtests consume returns, so returns are what is
        checked: day-to-day close changes, and each open relative to that day's close (the
        entry price). Days with a split or spin-off event, or a dividend above 1% of the price,
        are compared separately."""
        if self.offline:
            return self.add("data", "nasdaq-prices", "INFO", "skipped (offline)")
        rng = random.Random(42)
        from .universe import SP500
        current = sorted(SP500(self.snap).members(self.loader.cal.days[-1]))
        sample = sorted(set(rng.sample(current, 40 if not self.quick else 12)) | {"AAPL", "MSFT", "KO", "JPM", "XOM"})
        n_ret = ok_ret = n_open = ok_open = events = used = level_diff = 0
        bad_ret, bad_open, per_stock = [], [], {}
        for sym in sample:
            b = self.loader.load(sym)
            if b is None or not b.ok:
                continue
            rows = _nasdaq_history(sym, self.loader.cal.days[-1])
            if not rows:
                continue
            used += 1
            ev_days = {iso(b.d[i]) for i, _ in b.splits} | {iso(b.d[i]) for i, v in b.div.items() if v > 0.01 * b.c[i - 1]}
            ours = {iso(d): (o, c) for d, o, c in zip(b.d, b.o, b.c)}
            common = sorted(set(rows) & set(ours))
            level_diff += sum(1 for d in common if abs(ours[d][1] - rows[d][1]) > max(0.011, 0.0005 * rows[d][1]))
            for k in range(1, len(common)):
                d0, d1 = common[k - 1], common[k]
                if d1 in ev_days:
                    events += 1
                    continue
                ry = ours[d1][1] / ours[d0][1] - 1
                rn = rows[d1][1] / rows[d0][1] - 1
                n_ret += 1
                if abs(ry - rn) <= 0.002:
                    ok_ret += 1
                else:
                    bad_ret.append((abs(ry - rn), sym, d1, round(100 * ry, 2), round(100 * rn, 2)))
                    per_stock[sym] = per_stock.get(sym, 0) + 1
            for d in common:
                yo, yc = ours[d]
                no, nc = rows[d]
                if not (yc and nc):
                    continue
                n_open += 1
                if abs(yo / yc - no / nc) <= 0.002:
                    ok_open += 1
                else:
                    bad_open.append((abs(yo / yc - no / nc), sym, d, round(yo / yc, 4), round(no / nc, 4)))
        # A stock with many disagreements: decide which series is broken. A real price series
        # rarely closes unchanged and moves with the market; a stale feed does neither.
        spy = self.loader.load("SPY")
        spy_c = {iso(d): c for d, c in zip(spy.d, spy.c)}
        broken_nasdaq, disputed = [], []
        for sym, k in list(per_stock.items()):
            if k < 20:
                continue
            b = self.loader.load(sym)
            rows = _nasdaq_history(sym, self.loader.cal.days[-1])
            ours = {iso(d): c for d, c in zip(b.d, b.c)}
            bad_days = [d for _, s2, d, _, _ in bad_ret if s2 == sym]
            lo, hi = min(bad_days), max(bad_days)
            days = sorted(d for d in set(ours) & set(rows) & set(spy_c) if lo <= d <= hi)
            r = lambda m: [m[days[i]] / m[days[i - 1]] - 1 for i in range(1, len(days))]
            ry, rn, rs = r(ours), r({d: v[1] for d, v in rows.items()}), r(spy_c)
            cy, cn = _corr(ry, rs), _corr(rn, rs)
            flat_n = sum(1 for x in rn if x == 0) / len(rn)
            flat_y = sum(1 for x in ry if x == 0) / len(ry)
            verdict = (f"{sym} {lo}→{hi}: Nasdaq closes unchanged on {100 * flat_n:.0f}% of days (ours {100 * flat_y:.0f}%), "
                       f"correlation with SPY {cn:.2f} (ours {cy:.2f})")
            if flat_n > 0.2 and flat_n > 5 * flat_y and cy > cn + 0.2:
                broken_nasdaq.append(verdict)
                n_ret -= sum(1 for _, s2, *_ in bad_ret if s2 == sym)       # judged on Nasdaq's side: not a disagreement with real data
                bad_ret = [x for x in bad_ret if x[1] != sym]
                bad_open = [x for x in bad_open if x[1] != sym]
                del per_stock[sym]
            else:
                disputed.append(verdict)
        n_open_bad = len(bad_open)
        ok_open = n_open - n_open_bad
        bad_ret.sort(reverse=True); bad_open.sort(reverse=True)
        pr, po = ok_ret / n_ret, ok_open / n_open
        level = "PASS" if pr >= 0.999 and po >= 0.995 and not disputed else "WARN"
        worst = sorted(per_stock.items(), key=lambda kv: -kv[1])[:4]
        self.add("data", "nasdaq-prices", level,
                 f"{used} stocks vs Nasdaq, last 10 years (independent source): daily close-to-close returns agree "
                 f"within 0.2 points on {100 * pr:.3f}% of {n_ret:,} days, and opens relative to the close on "
                 f"{100 * po:.3f}% of {n_open:,} days; {events} corporate-action days compared separately. "
                 f"Price levels differ on {level_diff:,} days (spin-off adjustment conventions). "
                 f"Remaining return disagreements by stock: {worst}; largest: {[(s, d, y, n) for _, s, d, y, n in bad_ret[:3]]}; "
                 f"largest open gaps: {[(s, d, y, n) for _, s, d, y, n in bad_open[:3]]}. "
                 + (f"Excluded as a broken Nasdaq series: {broken_nasdaq}. " if broken_nasdaq else "")
                 + (f"DISPUTED (needs a look): {disputed}" if disputed else ""))

    def data_dividends(self):
        if self.offline:
            return self.add("data", "nasdaq-dividends", "INFO", "skipped (offline)")
        syms = ["AAPL", "MSFT", "CSCO", "PEP", "COST", "INTC", "AMGN", "QCOM", "TXN", "ADP", "SBUX", "GILD",
                "CMCSA", "HON", "MDLZ", "PAYX"]
        since = date.fromordinal(self.loader.cal.days[-1]).replace(year=date.fromordinal(self.loader.cal.days[-1]).year - 10)
        checked = matched = 0
        bad = []
        for sym in syms:
            b = self.loader.load(sym)
            if b is None or not b.ok:
                continue
            nd = _nasdaq_dividends(sym)
            if not nd:
                continue
            ours = {b.d[i]: amt for i, amt in b.div.items()}
            for d, amt in nd:
                if d < since.toordinal() or d > b.d[-1]:
                    continue
                # Nasdaq amounts are as paid; ours are split-adjusted
                factor = 1.0
                for i, r in b.splits:
                    if b.d[i] > d:
                        factor *= r
                want = amt / factor
                near = [v for k, v in ours.items() if abs(k - d) <= 4]
                checked += 1
                if any(abs(v - want) <= max(0.002, 0.01 * want) for v in near):
                    matched += 1
                else:
                    bad.append((sym, iso(d), round(want, 4), [round(v, 4) for v in near]))
        level = "PASS" if checked and matched == checked else ("WARN" if checked else "INFO")
        self.add("data", "nasdaq-dividends", level,
                 f"{matched}/{checked} cash dividends (16 Nasdaq-listed payers, last 10 years) found on the same "
                 f"ex-date (±4 days) with the same split-adjusted amount{('; mismatches ' + str(bad[:5])) if bad else ''}")

    def data_membership(self):
        from .universe import SP500
        u = SP500(self.snap)
        # additions that were widely reported (ticker, first day in the index)
        known = [("TSLA", "2020-12-21"), ("NFLX", "2010-12-20"), ("UBER", "2023-12-18"), ("PLTR", "2024-09-23"),
                 ("FB", "2013-12-23")]
        bad = []
        for t, d in known:
            day = date.fromisoformat(d).toordinal()
            before, on = u.is_member(t, day - 3), u.is_member(t, day)
            if before or not on:
                bad.append(f"{t}: member 3 days before {d}={before}, on {d}={on}")
        n_now = len(u.members(self.loader.cal.days[-1]))
        level = "WARN" if bad or not 495 <= n_now <= 510 else "PASS"
        self.add("data", "sp500-membership", level,
                 (("; ".join(bad) + "; ") if bad else f"{len(known)} well-known additions start on the reported day; ")
                 + f"{n_now} members on the last day")

    def data_quality_summary(self):
        chk = json.loads((self.snap.dir / "check.json").read_text(encoding="utf-8"))
        self.add("data", "validation-summary", "INFO",
                 f"{len(chk['excluded'])} series excluded as untrustworthy, {len(chk['missing'])} symbols not on Yahoo "
                 f"(mostly delisted), repairs {chk['repairs']}")

    # ======================= code =======================
    def code_suite(self):
        r = subprocess.run([sys.executable, "-m", "bt", "test"], cwd=ROOT, capture_output=True, text=True)
        ran = re.search(r"Ran (\d+) tests", r.stderr)
        tail = r.stderr.strip().splitlines()[-1] if r.stderr.strip() else ""
        self.add("code", "test-suite", "PASS" if r.returncode == 0 else "FAIL",
                 f"`python -m bt test`: {ran.group(1) if ran else '?'} tests — {tail}")

    def code_mutations(self):
        from .audit_mutants import MUTANTS
        caught, missed = 0, []
        for name, rel, old, new in MUTANTS:
            p = ROOT / rel
            src = p.read_text(encoding="utf-8")
            if src.count(old) != 1:
                missed.append(f"{name} (anchor not found — mutant is stale)"); continue
            try:
                p.write_text(src.replace(old, new), encoding="utf-8")
                r = subprocess.run([sys.executable, "-m", "bt", "test"], cwd=ROOT, capture_output=True, text=True)
                if r.returncode != 0:
                    caught += 1
                else:
                    missed.append(name)
            finally:
                p.write_text(src, encoding="utf-8")
        self.add("code", "planted-bugs", "PASS" if not missed else "FAIL",
                 f"{caught}/{len(MUTANTS)} deliberately planted bugs make the suite fail"
                 + (f"; NOT caught: {missed}" if missed else ""))

    def code_reproduction(self):
        from . import audit_repro as R
        from .strategies import resolve
        from .strategies.low9 import DailyLow9, DoubleLow9
        from .study import Study
        from .universe import SP500
        excluded = set(json.loads((self.snap.dir / "check.json").read_text(encoding="utf-8"))["excluded"])
        print("         independent reproduction (all S&P 500 symbols) ...", flush=True)
        sig, base = R.reproduce(self.snap.dir, excluded,
                                progress=lambda k, n: print(f"           repro {k}/{n}", flush=True))
        r3 = [s for s in resolve("prereg_2026-10-04_rsi") if s.name == "rsi2_below10_uptrend"]
        print("         bt study (same universe, strategies, horizons) ...", flush=True)
        st = Study(self.snap, SP500(self.snap), [DailyLow9(), DoubleLow9()] + r3, horizons=R.HORIZONS,
                   cost_bps=5, loader=self.loader).run(progress=False)
        cells, problems = 0, []
        for h in R.HORIZONS:
            c, p = R.compare(st.base[h].by_date, base[h])
            cells += c; problems += [f"base h={h} {x}" for x in p]
            for name in sig:
                c, p = R.compare(st.sig[name][h].by_date, sig[name][h])
                cells += c; problems += [f"{name} h={h} {x}" for x in p]
        n_sig = sum(g[0] for name in sig for g in sig[name][60].values())
        n_base = sum(g[0] for g in base[60].values())
        self.add("code", "independent-reproduction", "PASS" if not problems else "FAIL",
                 f"{cells:,} (strategy, horizon, date) cells compared over all S&P 500 symbols 1990→now — "
                 f"{n_sig:,} signals and {n_base:,} random-entry stock-days at 60 days; "
                 + (f"{len(problems)} mismatches, e.g. {problems[:4]}" if problems else "every count, win and return sum agrees"))

    def code_determinism(self):
        from .study import Study
        from .universe import SP500
        from .strategies import resolve
        u = SP500(self.snap)
        syms = u.pool[::12]
        runs = []
        for _ in range(2):
            st = Study(self.snap, u, resolve("td9"), loader=self.loader).run(symbols=syms, progress=False)
            r = st.results(B=300)
            runs.append(json.dumps(r, sort_keys=True, default=str))
        self.add("code", "determinism", "PASS" if runs[0] == runs[1] else "FAIL",
                 f"two identical runs ({len(syms)} symbols, 6 strategies, incl. bootstrap intervals) give "
                 + ("byte-identical results" if runs[0] == runs[1] else "DIFFERENT results"))

    def code_canary_real(self):
        from .canary import check
        from .strategies import resolve
        strategies = resolve("td9") + resolve("prereg_2026-10-04_rsi")
        from .universe import SP500
        syms = [s for s in SP500(self.snap).pool if self.snap.status(s) == "ok"][::40][:25]
        problems, tested = [], 0
        for sym in syms:
            b = self.loader.load(sym)
            if b is None or not b.ok or len(b) < 300:
                continue
            for s in strategies:
                problems += check(s, b, self.loader.cal, cuts=6)
                tested += 1
        self.add("code", "look-ahead-real-data", "PASS" if not problems else "FAIL",
                 f"{tested} (strategy, real symbol) pairs: decisions never change when future bars are removed or "
                 f"scrambled" if not problems else f"look-ahead detected: {problems[:3]}")

    def code_live_vs_backtest(self):
        from .signals import TDSetup, WeeklyTDSetup
        p = ROOT / "data" / "low9.json"
        if not p.exists():
            return self.add("code", "live-vs-backtest", "INFO", "no live scan data")
        live = json.loads(p.read_text(encoding="utf-8"))
        rows = {r["sym"]: r for rs in live["cls"].values() for r in rs}
        compared, diffs, skipped = 0, [], 0
        for sym, r in rows.items():
            if self.snap.status(sym) != "ok":
                skipped += 1; continue
            b = self.loader.load(sym)
            if b is None or not b.ok:
                skipped += 1; continue
            out = {}
            for side, key in (("buy", "low"), ("sell", "high")):
                td, wt = TDSetup(side), WeeklyTDSetup(side)
                for i, (d, c) in enumerate(zip(b.d, b.c)):
                    td.update(c)
                    wt.update(c, self.loader.cal.is_week_end(d) and i + 1 < len(b))
                out[f"daily_{key}"], out[f"weekly_{key}"] = td.count, wt.provisional
            compared += 1
            bad = {k: (r[k], v) for k, v in out.items() if r.get(k) != v}
            if bad:
                diffs.append((sym, bad))
        level = "PASS" if not diffs else "WARN"
        self.add("code", "live-vs-backtest", level,
                 f"{compared} live-scan hits recomputed from the backtest snapshot: "
                 + ("daily and weekly counts identical for every one" if not diffs else
                    f"{len(diffs)} differ, e.g. {diffs[:4]}") + (f" ({skipped} not in the snapshot)" if skipped else ""))

    def code_sim_rerun(self):
        from .sim import Sim, Low9Portfolio
        from .strategies.low9 import DailyLow9
        from .universe import SP500
        from tools.backtests import data as D
        stored = next((d for d in D.latest_sims() if d["settings"]["signal"] == "daily" and d["settings"]["stop"] == "none"), None)
        if not stored:
            return self.add("code", "simulation-rerun", "INFO", "no stored simulation")
        s = Sim(self.loader, SP500(self.snap), Low9Portfolio(DailyLow9(), slots=10, hold=10, seed=0),
                cost_bps=5).run()
        r, want = s.results(), stored["runs"][0]
        same = r["trades"] == want["trades"] and abs(r["final_equity"] - want["final_equity"]) < 1e-6
        self.add("code", "simulation-rerun", "PASS" if same else "FAIL",
                 f"re-ran the daily low-9 portfolio (seed 0) with ledger checks on every bar: {r['trades']:,} trades, "
                 f"final equity ${r['final_equity']:,.2f} — " + ("identical to the stored result" if same else
                 f"stored {want['trades']:,} trades / ${want['final_equity']:,.2f}"))

    def code_liquid_ranking(self):
        from . import audit_repro as R
        from .snapshot import BENCHMARKS
        from .universe import LiquidTopN
        rng = random.Random(7)
        months = sorted({(rng.randrange(1992, 2026), rng.randrange(1, 13)) for _ in range(6)})
        chk = json.loads((self.snap.dir / "check.json").read_text(encoding="utf-8"))
        excluded = set(chk["excluded"]) | set(BENCHMARKS)
        syms = [s for s in self.snap.symbols("ok") if s not in excluded]
        print(f"         independent ranking for {months} over {len(syms):,} symbols ...", flush=True)
        indep = R.liquid_ranking(self.snap.dir, syms, months)
        def stream():
            for s in syms:
                b = self.loader.load(s)
                if b is not None and b.ok:
                    yield s, b
        ranks, pool = LiquidTopN.rank(stream())
        u = LiquidTopN.from_ranks(ranks, pool, n=1000)
        bad = []
        for (y, m), want in indep.items():
            got = u.membership.get(y * 12 + m - 1, frozenset())
            if got != want:
                bad.append(f"{y}-{m:02d}: {len(got ^ want)} symbols differ")
        self.add("code", "liquid-ranking", "PASS" if not bad else "FAIL",
                 f"top-1,000 liquid membership recomputed independently from the raw files for "
                 f"{', '.join(f'{y}-{m:02d}' for y, m in months)}: " + ("identical member lists" if not bad else "; ".join(bad)))

    def code_benchmark(self):
        from .study import Benchmark
        bench = Benchmark(self.loader)
        spy, tr = self.loader.load("SPY"), self.loader.load("^SP500TR")
        rng = random.Random(11)
        bad, n = [], 0
        cal = self.loader.cal.days
        for _ in range(300):
            i = rng.randrange(250, len(cal) - 70)
            e, x = cal[i], cal[i + rng.choice((5, 10, 20, 60))]
            got = bench.ret(e, x)
            if e > spy.d[0]:
                ie, ix = list(spy.d).index(e), list(spy.d).index(x)
                divs = sum(spy.div.get(k, 0.0) for k in range(ie + 1, ix + 1))
                want = (spy.c[ix] + divs) / spy.o[ie] - 1
            else:
                ie, ix = list(tr.d).index(e), list(tr.d).index(x)
                want = tr.c[ix] / tr.c[ie - 1] - 1
            n += 1
            if abs(got - want) > 1e-12:
                bad.append((iso(e), iso(x), got, want))
        self.add("code", "benchmark-returns", "PASS" if not bad else "FAIL",
                 f"{n} random holding windows: the S&P benchmark return (SPY open→close with dividends; total-return "
                 f"index before 1993) equals an independent recomputation" if not bad else f"mismatches {bad[:3]}")

    def code_sim_vs_study_real(self):
        from .sim import Sim, Low9Portfolio
        from .strategies.low9 import DailyLow9
        from .study import Study
        from .universe import SP500
        u = SP500(self.snap)
        syms = [s for s in u.pool if self.snap.status(s) == "ok"][::15]
        st = Study(self.snap, u, [DailyLow9()], horizons=(10,), cost_bps=5, loader=self.loader).run(symbols=syms, progress=False)
        loaded = {s: self.loader.load(s) for s in syms}
        want = {}
        for sym, day, net, _ in st.events["daily_low9"]:
            b = loaded[sym]
            i = list(b.d).index(day)
            if b.d[-1] >= self.loader.cal.stale_cutoff(10) and i + 10 < len(b):
                want[(sym, b.d[i + 1])] = net
        sim = Sim(self.loader, u, Low9Portfolio(DailyLow9(), slots=10 ** 6, hold=10), initial=1e12, cost_bps=5,
                  fractional=True, symbols=syms).run()
        got = {(t.sym, t.entry_day): t.ret for t in sim.ledger.trades}
        missing = set(want) - set(got)
        off = [k for k in set(want) & set(got) if abs(want[k] - got[k]) > 1e-9]
        self.add("code", "sim-vs-study-real", "PASS" if not missing and not off else "FAIL",
                 f"{len(want):,} real daily low-9 trades ({len(syms)} S&P stocks, 10-day hold): the portfolio simulator's "
                 f"ledger P&L equals the study's outcome for every one" if not missing and not off else
                 f"{len(missing)} study trades absent from the simulation, {len(off)} with different returns, e.g. "
                 f"{sorted(missing)[:3]} {off[:3]}")

    # ======================= stats =======================
    def stats_calibration(self):
        from .stats import DateGroups, summarize
        reps = 120 if self.quick else 300
        rng = random.Random(2026)
        cover_w = cover_e = naive = 0
        p_sig, p_base = 0.56, 0.52
        for _ in range(reps):
            sig, base = DateGroups(), DateGroups()
            for d in range(250):
                shock = rng.uniform(-0.25, 0.25)                    # the whole market moves together that day
                for _ in range(30):
                    base.add(d, rng.random() < p_base + shock, 0.0, 0.0)
                for _ in range(rng.choice((0, 0, 1, 2, 6))):       # signals cluster on some days
                    w = rng.random() < p_sig + shock
                    sig.add(d, w, 0.0, 0.0); base.add(d, w, 0.0, 0.0)
            r = summarize(sig, base, B=300)
            lo, hi = r["win_rate_ci"]
            cover_w += lo <= p_sig <= hi
            elo, ehi = r["edge_same_day_ci"]
            cover_e += elo <= p_sig - p_base <= ehi
            n = r["n"]; ph = r["win_rate"]; se = (ph * (1 - ph) / n) ** 0.5
            naive += ph - 1.96 * se <= p_sig <= ph + 1.96 * se
        cw, ce, cn = cover_w / reps, cover_e / reps, naive / reps
        ok = 0.91 <= cw <= 0.99 and 0.91 <= ce <= 0.99
        self.add("stats", "interval-calibration", "PASS" if ok else "WARN",
                 f"{reps} simulated histories with market-wide daily shocks and clustered signals: the 95% date-clustered "
                 f"interval contained the true win rate {100 * cw:.0f}% of the time and the true same-day edge "
                 f"{100 * ce:.0f}%; a naive interval that ignores clustering covered only {100 * cn:.0f}%")

    # ======================= site =======================
    def site_backtests(self):
        from tools.backtests import data as D
        page = (ROOT / "site" / "backtests.html").read_text(encoding="utf-8")
        m = re.search(r"window\.BK = (\{.*?\});</script>", page, re.S)
        payload = json.loads(m.group(1).replace("<\\/", "</"))
        study = D.latest_study()
        want = D.compact_signals(study)
        mism = []
        for u, by_h in want.items():
            for h, rows in by_h.items():
                got = {r["key"]: r for r in payload["signals"].get(u, {}).get(h, [])}
                for r in rows:
                    g = got.get(r["key"])
                    if g is None or any(abs(g[k] - r[k]) > 1e-12 for k in ("win", "base", "edge", "sd", "net")) or g["n"] != r["n"]:
                        mism.append((u, h, r["key"]))
        rsi = D.latest_prereg("prereg-rsi-ensembles")
        if rsi and payload.get("rsi"):
            for period, run in (("dev", "sp500/dev"), ("holdout", "sp500/holdout")):
                shown = {(r["n"], round(r["sd"], 12)) for r in payload["rsi"][period]}
                for name in list(rsi["verdicts"]) + ["daily_low9", "double_low9"]:
                    s = rsi["runs"][run]["strategies"][name]["horizons"]["10"]["all"]
                    if s.get("n") and (s["n"], round(s["edge_same_day"], 12)) not in shown:
                        mism.append(("rsi", period, name))
            n_rows = sum(len(v) for v in payload["rsi"].values())
            if n_rows != 2 * (len(rsi["verdicts"]) + 2):
                mism.append(("rsi section", "rows", n_rows))
        self.add("site", "backtests-page", "PASS" if not mism else "FAIL",
                 f"every number in the Backtests page's data matches {study['_file']}" if not mism else f"mismatches {mism[:5]}")

    def site_low9(self):
        page = (ROOT / "site" / "low9.html").read_text(encoding="utf-8")
        live = json.loads((ROOT / "data" / "low9.json").read_text(encoding="utf-8"))
        tiles = [int(x) for x in re.findall(r'<div class="tile[^"]*"><div class="v">([\d,]+)</div>', page)[:4]]
        from tools.low9.page import conf_rows
        C = live["cls"]
        want = [len(conf_rows(C, "low")), len(C.get("weekly_low_9", [])), len(C.get("daily_low_9", [])), len(conf_rows(C, "high"))]
        from tools.backtests import data as D
        study = D.latest_study()
        cells = re.findall(r'<div class="bt-u" data-u="([^"]+)".*?</table>', page, re.S)
        perf_ok = bool(cells)
        expected_cells = 0
        for s in study["studies"]:
            if s["universe"] not in ("cap1b-now", "sp500-pit", "liquid-top-n"):
                continue
            block = re.search(rf'<div class="bt-u" data-u="{s["universe"]}".*?</table>', page, re.S).group(0)
            shown = re.findall(r'<td class="pv [a-z]+" title="[^"]*">([\d.]+)%', block)
            for name in ("double_low9", "weekly_low9", "daily_low9", "double_high9", "weekly_high9", "daily_high9"):
                for h in ("5", "10", "20", "60"):
                    a = s["strategies"].get(name, {}).get("horizons", {}).get(h, {}).get("all")
                    if a and a.get("n"):
                        expected_cells += 1
                        if f"{100 * a['win_rate']:.1f}" not in shown:
                            perf_ok = False
        ok = tiles == want and perf_ok
        self.add("site", "low9-page", "PASS" if ok else "FAIL",
                 f"headline tiles {tiles} match the live scan; all {expected_cells} backtest cells show the study's win rates"
                 if ok else f"tiles {tiles} vs data {want}; perf table ok={perf_ok}")

    # ======================= results =======================
    def results_provenance(self):
        res_dir = ROOT / "data" / "bt" / "results"
        fp = self.snap.fingerprint()
        rows, warn = [], []
        for p in sorted(res_dir.glob("*.json")):
            d = json.loads(p.read_text(encoding="utf-8"))
            code = d.get("code", {})
            commit = code.get("git_commit")
            exists = commit and subprocess.run(["git", "cat-file", "-e", f"{commit}^{{commit}}"], cwd=ROOT,
                                               capture_output=True).returncode == 0
            ok_fp = d.get("snapshot_fingerprint") == fp
            dirty = code.get("bt_dirty")
            rows.append(p.name)
            if not ok_fp or not exists or dirty:
                warn.append(f"{p.name}: fingerprint {'ok' if ok_fp else 'DIFFERENT'}, commit {commit} "
                            f"{'exists' if exists else 'MISSING'}{', run with uncommitted bt changes' if dirty else ''}")
        self.add("results", "provenance", "PASS" if not warn else "WARN",
                 f"{len(rows)} result files: all on snapshot {fp} with committed code" if not warn else "; ".join(warn))

    # ======================= report =======================
    def run(self, mutations=False):
        t0 = time.time()
        plan = [("data", "integrity", self.data_integrity), ("data", "calendar", self.data_calendar),
                ("data", "reference-closes", self.data_reference_closes), ("data", "fred", self.data_fred),
                ("data", "splits", self.data_splits), ("data", "nasdaq-prices", self.data_nasdaq),
                ("data", "nasdaq-dividends", self.data_dividends), ("data", "membership", self.data_membership),
                ("data", "summary", self.data_quality_summary),
                ("code", "suite", self.code_suite)]
        if mutations:
            plan.append(("code", "mutations", self.code_mutations))
        plan += [("code", "reproduction", self.code_reproduction), ("code", "determinism", self.code_determinism),
                 ("code", "canary", self.code_canary_real), ("code", "live-vs-backtest", self.code_live_vs_backtest),
                 ("code", "sim-rerun", self.code_sim_rerun), ("code", "liquid-ranking", self.code_liquid_ranking),
                 ("code", "benchmark", self.code_benchmark), ("code", "sim-vs-study-real", self.code_sim_vs_study_real),
                 ("stats", "calibration", self.stats_calibration),
                 ("site", "backtests", self.site_backtests), ("site", "low9", self.site_low9),
                 ("results", "provenance", self.results_provenance)]
        for section, name, fn in plan:
            print(f"\n== {section}/{name} ==", flush=True)
            self.run_check(section, name, fn)
        return self.report(time.time() - t0)

    def report(self, seconds):
        from .run import code_version
        counts = {}
        for *_, level, _ in self.findings:
            counts[level] = counts.get(level, 0) + 1
        cv = code_version()
        lines = [f"# Accuracy audit — {date.today().isoformat()}", "",
                 f"Snapshot {self.snap.id} (fingerprint {self.snap.fingerprint()}), code {cv['git_commit']} "
                 f"(bt source {cv['bt_source_sha256']}{', uncommitted changes' if cv['bt_dirty'] else ''}). "
                 f"Generated by `python -m bt audit` in {seconds / 60:.0f} minutes.", "",
                 "**" + " · ".join(f"{counts.get(k, 0)} {k}" for k in ("PASS", "FAIL", "WARN", "INFO")) + "**", "",
                 "| Area | Check | Result | Detail |", "|---|---|---|---|"]
        for section, check, level, detail in self.findings:
            lines.append(f"| {section} | {check} | {level} | {detail.replace('|', '/')} |")
        out = ROOT / "bt" / "audits" / f"{date.today().isoformat()}.md"
        out.parent.mkdir(exist_ok=True)
        out.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"\n{' · '.join(f'{v} {k}' for k, v in counts.items())}\nwrote {out}")
        return self.findings

# ---------- external sources ----------
def _get(url, attempts=4, ua=UA):
    """GET with retries — public data servers time out now and then."""
    req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept": "application/json,text/csv,*/*"})
    for k in range(attempts):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except Exception:
            if k == attempts - 1:
                raise
            time.sleep(3 * (k + 1))

def _corr(a, b):
    n = len(a)
    if n < 3:
        return 0.0
    ma, mb = sum(a) / n, sum(b) / n
    va = sum((x - ma) ** 2 for x in a); vb = sum((y - mb) ** 2 for y in b)
    return sum((x - ma) * (y - mb) for x, y in zip(a, b)) / ((va * vb) ** 0.5 or 1.0)

def _nasdaq_history(sym, last_day):
    end = date.fromordinal(last_day)
    start = end.replace(year=end.year - 10)
    url = (f"https://api.nasdaq.com/api/quote/{sym.replace('.', '%25sl%25')}/historical?assetclass=stocks"
           f"&fromdate={start}&todate={end}&limit=9999")
    try:
        rows = json.loads(_get(url))["data"]["tradesTable"]["rows"] or []
    except Exception:
        return {}
    out = {}
    num = lambda s: float(s.replace("$", "").replace(",", ""))
    for r in rows:
        try:
            m, d, y = r["date"].split("/")
            out[f"{y}-{m}-{d}"] = (num(r["open"]), num(r["close"]))
        except (ValueError, KeyError):
            continue
    time.sleep(0.3)
    return out

def _nasdaq_dividends(sym):
    try:
        rows = json.loads(_get(f"https://api.nasdaq.com/api/quote/{sym}/dividends?assetclass=stocks"))["data"]["dividends"]["rows"] or []
    except Exception:
        return []
    out = []
    for r in rows:
        if r.get("type") != "Cash":
            continue
        try:
            m, d, y = r["exOrEffDate"].split("/")
            out.append((date(int(y), int(m), int(d)).toordinal(), float(r["amount"].replace("$", ""))))
        except (ValueError, KeyError):
            continue
    time.sleep(0.3)
    return out

def audit_cli(a):
    Audit(a.id, offline=a.offline, quick=a.quick).run(mutations=a.mutations)
