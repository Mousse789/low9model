"""Pre-registered evaluations: each runs exactly what its registration file specifies and
applies the pass criteria mechanically. Registrations live in bt/preregistered/."""
import json, time
from datetime import datetime, timezone
from pathlib import Path

from .bars import Loader
from .run import RESULTS, code_version, pct, ci
from .snapshot import Snapshot, BENCHMARKS
from .strategies.low9 import DoubleLow9
from .study import Study
from .universe import SP500, LiquidTopN

HERE = Path(__file__).resolve().parent / "preregistered"

def _stream(snap, loader):
    skip = set(BENCHMARKS)
    syms = [s for s in snap.symbols("ok") if s not in skip]
    for k, s in enumerate(syms, 1):
        b = loader.load(s)
        if b is not None and b.ok:
            yield s, b
        if k % 1000 == 0:
            print(f"    ranked {k}/{len(syms)}", flush=True)

def double9_bear(snap_id="latest"):
    """Registration: bt/preregistered/2026-10-03-double9-bear.md"""
    reg = HERE / "2026-10-03-double9-bear.md"
    snap = Snapshot(snap_id)
    loader = Loader(snap)
    print("  ranking all symbols by dollar volume (point-in-time, monthly) ...", flush=True)
    ranks, pool = LiquidTopN.rank(_stream(snap, loader))
    universes = {
        "E1": LiquidTopN.from_ranks(ranks, pool, n=1000, skip=1000),     # unseen stocks
        "sp500": SP500(snap),
        "top1000": LiquidTopN.from_ranks(ranks, pool, n=1000, skip=0),
    }
    H, REG = (5, 10, 20, 60), ("sma200", "sma100", "sma250", "dd10")
    runs = {}
    for key, uni in universes.items():
        t0 = time.time()
        print(f"  {key}: {uni.name} ({len(uni.pool):,} symbols) ...", flush=True)
        st = Study(snap, uni, [DoubleLow9()], horizons=H, cost_bps=5, start="1990-01-01", end="2026-10-02",
                   loader=loader, regimes=REG).run(progress=False)
        runs[key] = st.results()
        print(f"    done in {time.time() - t0:.0f}s", flush=True)

    def block(key, h=20):
        return runs[key]["strategies"]["double_low9"]["horizons"][h]

    e1 = block("E1")["regimes"]["sma200"]
    p1 = e1["bear"].get("edge_same_day_ci", (None,))[0]
    p2 = e1["bear_minus_bull_same_day"]["ci"][0]
    checks = {
        "P1": {"pass": p1 is not None and p1 > 0,
               "detail": f"E1 bear same-day edge {pct(e1['bear'].get('edge_same_day'))} {ci(e1['bear'].get('edge_same_day_ci'))}"},
        "P2": {"pass": p2 is not None and p2 > 0,
               "detail": (f"E1 bear minus bull {pct(e1['bear_minus_bull_same_day']['diff'])} "
                          f"{ci(e1['bear_minus_bull_same_day']['ci'])}")},
    }
    p3 = []
    for key in ("sp500", "top1000"):
        for r in ("sma100", "sma250", "dd10"):
            v = block(key)["regimes"][r]["bear"].get("edge_same_day")
            p3.append((key, r, v, v is not None and v > 0))
    checks["P3"] = {"pass": all(ok for *_, ok in p3),
                    "detail": "; ".join(f"{k}/{r} {pct(v)}" for k, r, v, _ in p3)}
    verdict = "SUPPORTED" if all(c["pass"] for c in checks.values()) else "NOT SUPPORTED"

    out = {"registration": reg.name, "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "snapshot": snap.id, "snapshot_fingerprint": snap.fingerprint(), "code": code_version(),
           "verdict": verdict, "checks": checks, "runs": runs}
    RESULTS.mkdir(parents=True, exist_ok=True)
    path = RESULTS / f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-prereg-double9-bear.json"
    path.write_text(json.dumps(out, indent=1, default=str), encoding="utf-8")

    # addendum: generated from the numbers, never hand-edited
    lines = [f"# Result: {reg.stem}", "",
             f"Run {out['created']} on snapshot {snap.id} (fingerprint {snap.fingerprint()}), "
             f"code {out['code']['git_commit']} (bt source {out['code']['bt_source_sha256']}). "
             f"Registration: [{reg.name}]({reg.name}). Full numbers: `data/bt/results/{path.name}`.", "",
             f"## Verdict: {verdict}", "", "| | Result | Detail |", "|---|---|---|"]
    for k, c in checks.items():
        lines.append(f"| {k} | {'pass' if c['pass'] else 'FAIL'} | {c['detail']} |")
    lines += ["", "## Double 9, by regime and horizon (same-day edge, 95% interval)", "",
              "| Universe | Regime | Side | 5d | 10d | 20d | 60d |", "|---|---|---|---|---|---|---|"]
    for key in universes:
        for r in REG:
            for side in ("bear", "bull"):
                cells = []
                for h in H:
                    s = block(key, h)["regimes"][r][side]
                    cells.append(f"{pct(s.get('edge_same_day'))} {ci(s.get('edge_same_day_ci'))}" if s.get("n") else "–")
                n20 = block(key, 20)["regimes"][r][side].get("n", 0)
                lines.append(f"| {key} | {r} | {side} (n={n20:,}) | " + " | ".join(cells) + " |")
    lines += ["", "E3 (forward test) is evaluated as new data arrives: rerun with "
              "`python -m bt study low9 --start 2026-10-05`."]
    addendum = HERE / f"{reg.stem}.RESULT.md"
    addendum.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"\n  VERDICT: {verdict}")
    for k, c in checks.items():
        print(f"    {k} {'pass' if c['pass'] else 'FAIL'}  {c['detail']}")
    print(f"\n  wrote {path}\n  wrote {addendum}")
    return out

REGISTERED = {"double9-bear": double9_bear}


def rsi_ensembles(snap_id="latest"):
    """Registration: bt/preregistered/2026-10-04-rsi-ensembles.md"""
    from .strategies import resolve
    from .strategies.low9 import DailyLow9, DoubleLow9
    reg = HERE / "2026-10-04-rsi-ensembles.md"
    cands = resolve("prereg_2026-10-04_rsi")
    label = dict(zip([c.name for c in cands], ["R1", "R2", "R3", "E1", "E2", "E3", "E4"]))
    baseline_of = {"low9_rsi2": "daily_low9", "low9_uptrend": "daily_low9", "low9_rsi2_uptrend": "daily_low9",
                   "double9_rsi14": "double_low9"}
    strategies = cands + [DailyLow9(), DoubleLow9()]
    snap = Snapshot(snap_id)
    loader = Loader(snap)
    print("  ranking all symbols by dollar volume (point-in-time, monthly) ...", flush=True)
    ranks, pool = LiquidTopN.rank(_stream(snap, loader))
    universes = {"sp500": SP500(snap), "top1000": LiquidTopN.from_ranks(ranks, pool, n=1000, skip=0)}
    periods = {"dev": (dict(start="1990-01-01", holdout_from="2013-01-01"), 0.95),
               "holdout": (dict(start="2013-01-01", end="2026-10-02"), 0.99)}
    H = (5, 10, 20, 60)
    runs = {}
    for uk, uni in universes.items():
        for pk, (kw, level) in periods.items():
            t0 = time.time()
            print(f"  {uk} / {pk} ...", flush=True)
            st = Study(snap, uni, strategies, horizons=H, cost_bps=5, loader=loader, **kw).run(progress=False)
            runs[f"{uk}/{pk}"] = st.results(level=level)
            print(f"    done in {time.time() - t0:.0f}s", flush=True)

    def stat(run, name, h=10):
        return runs[run]["strategies"][name]["horizons"][h]["all"]

    verdicts = {}
    for c in cands:
        dev, ho = stat("sp500/dev", c.name), stat("sp500/holdout", c.name)
        adv = bool(dev.get("n")) and dev["edge_same_day_ci"][0] > 0
        conf = adv and bool(ho.get("n")) and ho["edge_same_day_ci"][0] > 0
        v = "CONFIRMED" if conf else "ADVANCED BUT NOT CONFIRMED" if adv else "NOT ADVANCED"
        base = baseline_of.get(c.name)
        if conf and base and ho["edge_same_day"] > stat("sp500/holdout", base)["edge_same_day"]:
            v = "CONFIRMED AND IMPROVES THE LOW-9"
        verdicts[c.name] = v

    out = {"registration": reg.name, "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "snapshot": snap.id, "snapshot_fingerprint": snap.fingerprint(), "code": code_version(),
           "verdicts": verdicts, "runs": runs}
    RESULTS.mkdir(parents=True, exist_ok=True)
    path = RESULTS / f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-prereg-rsi-ensembles.json"
    path.write_text(json.dumps(out, indent=1, default=str), encoding="utf-8")

    def sd(run, name, h=10):
        s = stat(run, name, h)
        return f"{pct(s.get('edge_same_day'))} {ci(s.get('edge_same_day_ci'))}" if s.get("n") else "no signals"

    def wr(run, name, h=10):
        s = stat(run, name, h)
        return f"{pct(s['win_rate'])}% vs {pct(s['base_rate'])}%" if s.get("n") else "-"

    lines = [f"# Result: {reg.stem}", "",
             f"Run {out['created']} on snapshot {snap.id} (fingerprint {snap.fingerprint()}), code "
             f"{out['code']['git_commit']} (bt source {out['code']['bt_source_sha256']}). Registration: "
             f"[{reg.name}]({reg.name}). Full numbers: `data/bt/results/{path.name}`.", "",
             "## Verdicts (S&P 500, 10-day same-day edge, percentage points)", "",
             "| | Candidate | Development 1990-2012 (95%) | Holdout 2013-2026 (99%) | Holdout win rate vs random | n (dev / holdout) | Verdict |",
             "|---|---|---|---|---|---|---|"]
    for c in cands:
        nd, nh = stat("sp500/dev", c.name).get("n", 0), stat("sp500/holdout", c.name).get("n", 0)
        lines.append(f"| {label[c.name]} | `{c.name}` | {sd('sp500/dev', c.name)} | {sd('sp500/holdout', c.name)} | "
                     f"{wr('sp500/holdout', c.name)} | {nd:,} / {nh:,} | **{verdicts[c.name]}** |")
    for b in ("daily_low9", "double_low9"):
        nd, nh = stat("sp500/dev", b).get("n", 0), stat("sp500/holdout", b).get("n", 0)
        lines.append(f"| base | `{b}` | {sd('sp500/dev', b)} | {sd('sp500/holdout', b)} | {wr('sp500/holdout', b)} | "
                     f"{nd:,} / {nh:,} | baseline |")
    lines += ["", "## How much of each baseline an ensemble keeps (S&P 500, signals)", "",
              "| Ensemble | Baseline | Development | Holdout |", "|---|---|---|---|"]
    for name, base in baseline_of.items():
        cells = []
        for p in ("dev", "holdout"):
            a, b = stat(f"sp500/{p}", name).get("n", 0), stat(f"sp500/{p}", base).get("n", 0)
            cells.append(f"{a:,} of {b:,} ({100 * a / b:.0f}%)" if b else "-")
        lines.append(f"| `{name}` | `{base}` | {cells[0]} | {cells[1]} |")
    for run_label, run in (("S&P 500 - development", "sp500/dev"), ("S&P 500 - holdout", "sp500/holdout"),
                           ("Top 1,000 liquid - development", "top1000/dev"), ("Top 1,000 liquid - holdout", "top1000/holdout")):
        lines += ["", f"## {run_label}: same-day edge by horizon", "",
                  "| Strategy | 5d | 10d | 20d | 60d |", "|---|---|---|---|---|"]
        for s in strategies:
            lines.append(f"| `{s.name}` | " + " | ".join(sd(run, s.name, h) for h in H) + " |")
    addendum = HERE / f"{reg.stem}.RESULT.md"
    addendum.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n  VERDICTS")
    for c in cands:
        print(f"    {label[c.name]} {c.name:22s} dev {sd('sp500/dev', c.name):22s} "
              f"holdout {sd('sp500/holdout', c.name):22s} {verdicts[c.name]}")
    print(f"\n  wrote {path}\n  wrote {addendum}")
    return out

REGISTERED["rsi-ensembles"] = rsi_ensembles

def rsi_divergence(snap_id="latest"):
    """Registration: bt/preregistered/2026-10-04-rsi-divergence.md"""
    from .stats import same_day_edge_diff
    from .strategies import resolve
    reg = HERE / "2026-10-04-rsi-divergence.md"
    strategies = resolve("prereg_2026-10-04_divergence")
    pairs = {"wlow9_weekly_div": ("D1", "wlow9_no_weekly_div"), "wlow9_daily_div": ("D2", "wlow9_no_daily_div")}
    LEVEL, PRIMARY, H = 0.975, 20, (5, 10, 20, 60)
    snap = Snapshot(snap_id)
    loader = Loader(snap)
    print("  ranking all symbols by dollar volume (point-in-time, monthly) ...", flush=True)
    ranks, pool = LiquidTopN.rank(_stream(snap, loader))
    universes = {"ranks2001_3000": LiquidTopN.from_ranks(ranks, pool, n=1000, skip=2000), "sp500": SP500(snap),
                 "top1000": LiquidTopN.from_ranks(ranks, pool, n=1000, skip=0)}
    runs, diffs = {}, {}
    for key, uni in universes.items():
        t0 = time.time()
        print(f"  {key}: {uni.name} ({len(uni.pool):,} symbols) ...", flush=True)
        st = Study(snap, uni, strategies, horizons=H, cost_bps=5, start="1990-01-01", end="2026-10-02",
                   loader=loader).run(progress=False)
        runs[key] = st.results(level=LEVEL)
        base = st.base_by_dir["long"]
        diffs[key] = {c: {h: same_day_edge_diff(st.sig[c][h], base[h], st.sig[comp][h], base[h], B=2000, level=LEVEL)
                          for h in H} for c, (_, comp) in pairs.items()}
        print(f"    done in {time.time() - t0:.0f}s", flush=True)

    def stat(key, name, h=PRIMARY):
        return runs[key]["strategies"][name]["horizons"][h]["all"]

    verdicts = {}
    for cand, (label, comp) in pairs.items():
        s, d = stat("ranks2001_3000", cand), diffs["ranks2001_3000"][cand][PRIMARY]
        c1 = bool(s.get("n")) and s["edge_same_day_ci"][0] > 0
        c2 = d["diff"] is not None and d["ci"][0] > 0
        verdicts[cand] = ("IMPROVES THE WEEKLY LOW-9" if c1 and c2 else "EDGE BUT NO PROVEN IMPROVEMENT" if c1
                          else "BETTER THAN WITHOUT BUT NO EDGE" if c2 else "NOT SUPPORTED")

    out = {"registration": reg.name, "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "snapshot": snap.id, "snapshot_fingerprint": snap.fingerprint(), "code": code_version(),
           "verdicts": verdicts, "diffs": diffs, "runs": runs}
    RESULTS.mkdir(parents=True, exist_ok=True)
    path = RESULTS / f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-prereg-rsi-divergence.json"
    path.write_text(json.dumps(out, indent=1, default=str), encoding="utf-8")

    def sd(key, name, h=PRIMARY):
        s = stat(key, name, h)
        return f"{pct(s.get('edge_same_day'))} {ci(s.get('edge_same_day_ci'))}" if s.get("n") else "no signals"

    def dd(key, cand, h=PRIMARY):
        d = diffs[key][cand][h]
        return "-" if d["diff"] is None else f"{pct(d['diff'])} {ci(d['ci'])}"

    def share(key, cand):
        a, b = stat(key, cand).get("n", 0), stat(key, "wlow9").get("n", 0)
        return f"{a:,} of {b:,} ({100 * a / b:.0f}%)" if b else "-"

    cov = runs["ranks2001_3000"]["coverage_by_year"]
    first_year = next((y for y, v in cov.items() if v), None)
    lines = [f"# Result: {reg.stem}", "",
             f"Run {out['created']} on snapshot {snap.id} (fingerprint {snap.fingerprint()}), code "
             f"{out['code']['git_commit']} (bt source {out['code']['bt_source_sha256']}). Registration: "
             f"[{reg.name}]({reg.name}). Full numbers: `data/bt/results/{path.name}`.", "",
             f"## Verdicts (liquidity ranks 2,001-3,000, 20-day same-day edge, 97.5% intervals, percentage points)", "",
             "| | Candidate | Edge with divergence (C1) | With minus without (C2) | Weekly low-9s with the divergence | Win rate with / without / random | Verdict |",
             "|---|---|---|---|---|---|---|"]
    for cand, (label, comp) in pairs.items():
        s, c = stat("ranks2001_3000", cand), stat("ranks2001_3000", comp)
        wr = (f"{pct(s['win_rate'])}% / {pct(c['win_rate'])}% / {pct(s['base_rate'])}%" if s.get("n") and c.get("n") else "-")
        lines.append(f"| {label} | `{cand}` | {sd('ranks2001_3000', cand)} | {dd('ranks2001_3000', cand)} | "
                     f"{share('ranks2001_3000', cand)} | {wr} | **{verdicts[cand]}** |")
    b = stat("ranks2001_3000", "wlow9")
    lines += [f"| base | `wlow9` | {sd('ranks2001_3000', 'wlow9')} | - | - | "
              f"{pct(b.get('win_rate'))}% vs {pct(b.get('base_rate'))}% random (n={b.get('n', 0):,}) | baseline |", "",
              f"The ranks 2,001-3,000 band has members from {first_year} (fewer than 2,000 stocks with data before then).", ""]
    for key, title in (("ranks2001_3000", "Ranks 2,001-3,000 (verdict universe)"), ("sp500", "S&P 500 (descriptive)"),
                       ("top1000", "Top 1,000 liquid (descriptive)")):
        lines += [f"## {title}: same-day edge by horizon", "", "| Strategy | 5d | 10d | 20d | 60d |", "|---|---|---|---|---|"]
        for st_ in strategies:
            lines.append(f"| `{st_.name}` | " + " | ".join(sd(key, st_.name, h) for h in H) + " |")
        for cand, (label, comp) in pairs.items():
            lines.append(f"| {label} with minus without | " + " | ".join(dd(key, cand, h) for h in H) + " |")
        lines.append("")
    addendum = HERE / f"{reg.stem}.RESULT.md"
    addendum.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n  VERDICTS")
    for cand, (label, comp) in pairs.items():
        print(f"    {label} {cand:18s} edge {sd('ranks2001_3000', cand):22s} with-minus-without "
              f"{dd('ranks2001_3000', cand):22s} {verdicts[cand]}")
    print(f"\n  wrote {path}\n  wrote {addendum}")
    return out

REGISTERED["rsi-divergence"] = rsi_divergence
