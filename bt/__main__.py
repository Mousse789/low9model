"""bt command line.

    python -m bt fetch [--id ID] [--only sp500|all] [--workers 8]   build/resume a snapshot
    python -m bt check [--id ID]                                    validate every symbol, write report
    python -m bt study low9|high9|td9|<spec> [--universe cap1b|sp500|liquid|all]   run a signal study
    python -m bt sim low9 [--signal daily] [--slots 10] [--hold 10]  simulate a portfolio through the ledger
    python -m bt prereg double9-bear                                run a pre-registered evaluation
    python -m bt audit [--mutations] [--offline]                    full accuracy audit -> bt/audits/
    python -m bt test                                               run the verification suite
"""
import argparse, sys

def cmd_fetch(a):
    from .snapshot import Snapshot, BENCHMARKS
    from .universe import sp500_all_tickers, listing_tickers
    snap = Snapshot.create(a.id)
    if not (snap.dir / "universe" / "sp500_history.csv").exists() or a.refresh_universe:
        snap.fetch_universe_sources()
    sp = sp500_all_tickers(snap)
    syms = list(BENCHMARKS) + sp
    if a.only == "all":
        syms += [s for s in listing_tickers(snap) if s not in set(syms)]
    snap.fetch(syms, workers=a.workers)
    st = [m["status"] for m in snap.manifest["symbols"].values()]
    print(f"done: {snap.dir}  ok={st.count('ok')} missing={st.count('missing')} error={st.count('error')}  "
          f"fingerprint={snap.fingerprint()}")

def cmd_check(a):
    from .bars import check_snapshot
    check_snapshot(a.id)

def cmd_study(a):
    from .run import study_cli
    study_cli(a)

def cmd_sim(a):
    from .run import sim_cli
    sim_cli(a)

def cmd_prereg(a):
    from .prereg import REGISTERED
    REGISTERED[a.name](a.id)

def cmd_audit(a):
    from .audit import audit_cli
    audit_cli(a)

def cmd_test(a):
    import unittest
    from pathlib import Path
    suite = unittest.defaultTestLoader.discover(str(Path(__file__).resolve().parent.parent / "tests"),
                                                pattern="test_bt_*.py")
    r = unittest.TextTestRunner(verbosity=2 if a.verbose else 1).run(suite)
    sys.exit(0 if r.wasSuccessful() else 1)

def main():
    ap = argparse.ArgumentParser(prog="python -m bt", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch", help="build or resume a price snapshot")
    f.add_argument("--id", default=None, help="snapshot id (default: today's date)")
    f.add_argument("--only", choices=["sp500", "all"], default="all")
    f.add_argument("--workers", type=int, default=8)
    f.add_argument("--refresh-universe", action="store_true")
    f.set_defaults(fn=cmd_fetch)
    c = sub.add_parser("check", help="validate a snapshot")
    c.add_argument("--id", default="latest")
    c.set_defaults(fn=cmd_check)
    s = sub.add_parser("study", help="run a signal study")
    s.add_argument("strategy")
    s.add_argument("--id", default="latest", help="snapshot id")
    s.add_argument("--universe", choices=["cap1b", "sp500", "liquid", "both", "all"], default="cap1b",
                   help="cap1b = every company over $1B market cap today (default); all = cap1b + sp500 + liquid")
    s.add_argument("--start", default="1990-01-01")
    s.add_argument("--end", default=None)
    s.add_argument("--holdout-from", default=None, help="exclude dates on/after this (YYYY-MM-DD)")
    s.add_argument("--cost-bps", type=float, default=5.0, help="cost per side, basis points")
    s.add_argument("--top-n", type=int, default=1000)
    s.set_defaults(fn=cmd_study)
    m = sub.add_parser("sim", help="simulate a low-9 portfolio through the ledger")
    m.add_argument("strategy", choices=["low9"])
    m.add_argument("--signal", choices=["daily", "weekly", "double"], default="daily")
    m.add_argument("--id", default="latest")
    m.add_argument("--universe", choices=["cap1b", "sp500", "liquid"], default="cap1b")
    m.add_argument("--slots", type=int, default=10)
    m.add_argument("--hold", type=int, default=10, help="holding period in bars (>= 2)")
    m.add_argument("--stop", choices=["none", "setup_low"], default="none")
    m.add_argument("--seeds", type=int, default=3, help="re-runs with different tie-break draws")
    m.add_argument("--start", default="1990-01-01")
    m.add_argument("--end", default=None)
    m.add_argument("--cost-bps", type=float, default=5.0)
    m.add_argument("--top-n", type=int, default=1000)
    m.set_defaults(fn=cmd_sim)
    r = sub.add_parser("prereg", help="run a pre-registered evaluation (bt/preregistered/)")
    r.add_argument("name", choices=["double9-bear", "rsi-ensembles", "rsi-divergence"])
    r.add_argument("--id", default="latest")
    r.set_defaults(fn=cmd_prereg)
    u = sub.add_parser("audit", help="full accuracy audit; writes bt/audits/<date>.md")
    u.add_argument("--id", default="latest")
    u.add_argument("--offline", action="store_true", help="skip the FRED / Nasdaq cross-checks")
    u.add_argument("--mutations", action="store_true", help="also re-run the planted-bug check (slow)")
    u.add_argument("--quick", action="store_true", help="smaller samples")
    u.set_defaults(fn=cmd_audit)
    t = sub.add_parser("test", help="run the verification suite")
    t.add_argument("-v", "--verbose", action="store_true")
    t.set_defaults(fn=cmd_test)
    a = ap.parse_args()
    a.fn(a)

if __name__ == "__main__":
    main()
