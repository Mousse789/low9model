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
