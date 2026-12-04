"""Low-9 / High-9 — TD Sequential setup scanner (九转序列), daily + weekly.

Pipeline (refresh): scanner.py -> fetch_pe.py -> score.py -> data/low9.json
Page (render):      page.py, styled by page.css, filtered client-side by page.js
"""
import subprocess, sys
from pathlib import Path

from .page import render, summary   # noqa: F401  (part of the tool interface)

META = dict(
    slug="low9",
    name="Low-9 / High-9",
    group="Signals",
    icon="pulse",
    blurb="TD Sequential exhaustion setups across ~1,000 liquid US stocks — daily and weekly, backtested.",
)

HERE = Path(__file__).resolve().parent

def refresh(out_path, argv):
    """Scan, enrich with P/E, score -> out_path. Extra argv goes to scanner.py
    (e.g. --limit 100 --sleep 0.12 --universe sp500). P/E enrichment is best-effort:
    if Yahoo's quote endpoint refuses, the page still builds without P/E."""
    work = out_path.parent / META["slug"]
    work.mkdir(parents=True, exist_ok=True)
    hits, hits_pe = work / "hits.json", work / "hits_pe.json"

    def step(label, script, *args, required=True):
        print(f"\n== {label} ==", flush=True)
        r = subprocess.run([sys.executable, str(HERE / script), *map(str, args)])
        if r.returncode != 0 and required:
            raise SystemExit(f"{label} failed (exit {r.returncode})")
        return r.returncode == 0

    step("scan", "scanner.py", "--json", hits, *argv)
    pe_ok = step("P/E + market cap", "fetch_pe.py", "--in", hits, "--out", hits_pe, required=False)
    if not pe_ok:
        print("  P/E step failed — continuing without P/E", file=sys.stderr)
    step("confidence score", "score.py", "--in", hits_pe if pe_ok else hits, "--out", out_path)
