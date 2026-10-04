#!/usr/bin/env python3
"""Market Desk — one command for every tool on the site.

    python desk.py list                    show registered tools and their data status
    python desk.py run low9 [args...]      refresh one tool's data, then rebuild the site
    python desk.py run all                 refresh every tool, then rebuild
    python desk.py build [--out DIR]       rebuild the site from the data already in data/

Arguments after the tool name go to that tool's pipeline, e.g.
    python desk.py run low9 --limit 100 --sleep 0.12
"""
import argparse, sys
from pathlib import Path

from kit.build import build
from kit.config import DATA_DIR, SITE_DIR
from kit.registry import TOOLS

def _by_slug():
    return {t.META["slug"]: t for t in TOOLS}

def cmd_list(_):
    for t in TOOLS:
        m = t.META
        path = DATA_DIR / f'{m["slug"]}.json'
        status = f"data {path.stat().st_size:,} bytes" if path.exists() else "no data yet"
        print(f'  {m["slug"]:<12} {m["name"]:<24} [{m.get("group", "Tools")}]  {status}')

def cmd_run(a):
    tools = _by_slug()
    targets = list(tools) if a.tool == "all" else [a.tool]
    for slug in targets:
        if slug not in tools:
            raise SystemExit(f"unknown tool '{slug}' — choose from: {', '.join(tools)} or all")
        tool = tools[slug]
        if not hasattr(tool, "refresh"):
            print(f"{slug}: no refresh step, skipping")
            continue
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        print(f"Refreshing {tool.META['name']} ...")
        tool.refresh(DATA_DIR / f"{slug}.json", a.args if a.tool != "all" else [])
    if not a.no_build:
        print()
        _report(build(SITE_DIR))

def cmd_build(a):
    _report(build(Path(a.out).resolve()))

def _report(index):
    print(f"\nOpen {index.as_uri()}")

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="show tools and data status").set_defaults(fn=cmd_list)
    r = sub.add_parser("run", help="refresh a tool's data, then rebuild the site")
    r.add_argument("tool", help="tool slug, or 'all'")
    r.add_argument("--no-build", action="store_true", help="skip the site rebuild")
    r.add_argument("args", nargs=argparse.REMAINDER, help="passed through to the tool")
    r.set_defaults(fn=cmd_run)
    b = sub.add_parser("build", help="rebuild the site from data/")
    b.add_argument("--out", default=str(SITE_DIR))
    b.set_defaults(fn=cmd_build)
    a = ap.parse_args()
    a.fn(a)

if __name__ == "__main__":
    sys.exit(main())
