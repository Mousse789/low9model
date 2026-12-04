"""Run studies from the command line and write reproducible result files.

Every result file records: strategy definitions, universe definition, period, costs,
snapshot id + fingerprint, the code version (git commit + dirty flag), and the bt source
hash — enough to reproduce or to explain any number in it.
"""
import hashlib, json, subprocess, time
from datetime import datetime, timezone
from pathlib import Path

from .bars import Loader
from .snapshot import Snapshot, BENCHMARKS
from .strategies import resolve
from .study import Study
from .universe import SP500, LiquidTopN, CapNow

RESULTS = Path(__file__).resolve().parent.parent / "data" / "bt" / "results"

def _code_version_now():
    root = Path(__file__).resolve().parent.parent
    h = hashlib.sha256()
    for p in sorted((root / "bt").rglob("*.py")):
        h.update(p.read_bytes())
    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=root, capture_output=True,
                                text=True).stdout.strip()
        # only code and strategy specs count — reports and notes under bt/ are not code
        status = subprocess.run(["git", "status", "--porcelain", "bt"], cwd=root, capture_output=True,
                                text=True).stdout.splitlines()
        dirty = any(line.rstrip().endswith((".py", ".json")) for line in status)
    except Exception:
        commit, dirty = None, None
    return {"git_commit": commit, "bt_dirty": dirty, "bt_source_sha256": h.hexdigest()[:16]}

# Captured when the process starts (this module is imported before any work begins), so a
# result records the code that actually ran — not whatever is on disk when it finishes.
_CODE_AT_START = _code_version_now()

def code_version():
    return dict(_CODE_AT_START)

def build_universe(kind, snap, loader, top_n=1000):
    if kind == "sp500":
        return SP500(snap)
    if kind == "cap1b":
        return CapNow(snap, min_cap=1e9)
    skip = set(BENCHMARKS)
    def stream():
        syms = [s for s in snap.symbols("ok") if s not in skip]
        for k, s in enumerate(syms, 1):
            b = loader.load(s)
            if b is not None and b.ok:
                yield s, b
            if k % 1000 == 0:
                print(f"    ranked {k}/{len(syms)}", flush=True)
    print(f"  building point-in-time top-{top_n} liquid universe ...", flush=True)
    return LiquidTopN.build(stream(), n=top_n)

def pct(x, d=1):
    return "   –  " if x is None else f"{100 * x:5.{d}f}"

def ci(c, d=1):
    return "" if not c or c[0] is None else f"[{100 * c[0]:.{d}f}, {100 * c[1]:.{d}f}]"

def print_summary(res):
    print(f"\n=== {res['universe']} · {res['period'][0]} → {res['period'][1]} · costs {res['cost_bps_per_side']:g} bps/side ===")
    print(f"    {res['universe_note']}")
    for name, s in res["strategies"].items():
        print(f"\n  {name}: {s['description']}")
        print(f"    {'hold':>5} {'signals':>8} {'dates':>6}  {'win%':>6} {'95% CI':>14}  {'base%':>6}  "
              f"{'edge':>6} {'95% CI':>14}  {'same-day edge':>14}  {'avg net':>8}  {'avg vs SPY':>10}")
        for h, block in s["horizons"].items():
            r = block["all"]
            if not r.get("n"):
                print(f"    {h:>4}d  no signals"); continue
            print(f"    {h:>4}d {r['n']:>8,} {r['n_dates']:>6,}  {pct(r['win_rate'])} {ci(r['win_rate_ci']):>14}  "
                  f"{pct(r['base_rate'])}  {pct(r['edge'])} {ci(r['edge_ci']):>14}  "
                  f"{pct(r['edge_same_day'])} {ci(r['edge_same_day_ci']):>9}  {pct(r['mean_net'], 2)}%  "
                  f"{pct(r['mean_excess'], 2)}%")

def study_cli(a):
    strategies = resolve(a.strategy)
    snap = Snapshot(a.id)
    loader = Loader(snap)
    kinds = {"both": ["sp500", "liquid"], "all": ["cap1b", "sp500", "liquid"]}.get(a.universe, [a.universe])
    out = {"created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "snapshot": snap.id, "snapshot_fingerprint": snap.fingerprint(), "code": code_version(),
           "strategy_set": a.strategy, "studies": []}
    for kind in kinds:
        t0 = time.time()
        uni = build_universe(kind, snap, loader, a.top_n)
        print(f"  running {a.strategy} on {uni.name} ({len(uni.pool):,} symbols) ...", flush=True)
        st = Study(snap, uni, strategies, cost_bps=a.cost_bps, start=a.start, end=a.end,
                   holdout_from=a.holdout_from, loader=loader).run()
        res = st.results()
        res["seconds"] = round(time.time() - t0)
        out["studies"].append(res)
        print_summary(res)
    RESULTS.mkdir(parents=True, exist_ok=True)
    path = RESULTS / f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-{a.strategy}-{a.universe}.json"
    path.write_text(json.dumps(out, indent=1, default=str), encoding="utf-8")
    print(f"\nwrote {path}")
    return out

# ---------- portfolio simulation ----------
def benchmark_cagr(loader, start_day, end_day):
    """S&P 500 total return (index closes) over the same span, for context."""
    tr = loader.load("^SP500TR")
    pts = [(d, c) for d, c in zip(tr.d, tr.c) if start_day <= d <= end_day]
    (d0, c0), (d1, c1) = pts[0], pts[-1]
    years = (d1 - d0) / 365.25
    peak, mdd = 0.0, 0.0
    for _, c in pts:
        peak = max(peak, c); mdd = min(mdd, c / peak - 1)
    return {"cagr": (c1 / c0) ** (1 / years) - 1, "max_drawdown": mdd}

def sim_cli(a):
    from .sim import Sim, Low9Portfolio
    from .strategies import low9
    snap = Snapshot(a.id)
    loader = Loader(snap)
    sig = {"daily": low9.DailyLow9(), "weekly": low9.WeeklyLow9(), "double": low9.DoubleLow9()}[a.signal]
    uni = build_universe(a.universe, snap, loader, a.top_n)
    out = {"created": datetime.now(timezone.utc).isoformat(timespec="seconds"), "snapshot": snap.id,
           "snapshot_fingerprint": snap.fingerprint(), "code": code_version(), "universe": uni.name,
           "universe_note": uni.describe(),
           "settings": {k: getattr(a, k) for k in ("signal", "slots", "hold", "stop", "start", "end", "cost_bps")},
           "runs": []}
    print(f"\nSimulating {a.signal} low-9 · {uni.name} · {a.slots} slots · hold {a.hold} bars · stop={a.stop} · "
          f"costs {a.cost_bps:g} bps/side · seeds {a.seeds}")
    for seed in range(a.seeds):
        t0 = time.time()
        strat = Low9Portfolio(sig, slots=a.slots, hold=a.hold, stop=None if a.stop == "none" else a.stop, seed=seed)
        s = Sim(loader, uni, strat, start=a.start, end=a.end, initial=100_000, cost_bps=a.cost_bps).run()
        r = s.results()
        r["seed"], r["seconds"] = seed, round(time.time() - t0)
        if seed == 0:
            r["bench"] = benchmark_cagr(loader, s.equity_curve[0][0], s.equity_curve[-1][0])
        out["runs"].append(r)
        print(f"  seed {seed}: {r['trades']:,} trades · win rate {pct(r['win_rate'])}% · avg trade "
              f"{pct(r['avg_trade_ret'], 2)}% · CAGR {pct(r['cagr'], 2)}% · max drawdown {pct(r['max_drawdown'])}% "
              f"· {r['seconds']}s")
    b = out["runs"][0]["bench"]
    print(f"  S&P 500 total return, same span: CAGR {pct(b['cagr'], 2)}% · max drawdown {pct(b['max_drawdown'])}%")
    RESULTS.mkdir(parents=True, exist_ok=True)
    path = RESULTS / f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-sim-{a.signal}-{a.universe}.json"
    path.write_text(json.dumps(out, indent=1, default=str), encoding="utf-8")
    print(f"wrote {path}")
