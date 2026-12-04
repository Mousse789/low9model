#!/usr/bin/env python3
"""Server daily job for the AI Trade page: fetch fresh figures, then write the page.

    python3 ai_trade.py /var/www/html/ai.html               fetch, then write the page
    python3 ai_trade.py /var/www/html/ai.html --no-fetch    rewrite it from the last fetch

Like low9_dashboard_builder.py, the output is one self-contained HTML file, meant to sit
in the same web folder as the Low-9 dashboard; its sidebar links back to that folder's
index page. Name it ai.html so the sidebar's own link resolves. The fetched figures are
kept in data/ai.json.

SEC filings are the main source and need a contact, which SEC EDGAR requires: put
{"sec_user_agent": "name email"} in local.json next to this file (git-ignored). Without
it the page uses Yahoo Finance figures and skips the check for newly filed results.

Cron, weekdays after the US close (21:40 UTC = 1:40 PM Pacific):
    40 21 * * 1-5  cd /path/to/low9model && python3 ai_trade.py /var/www/html/ai.html
"""
import argparse, sys
from pathlib import Path

from kit.build import standalone
from kit.config import DATA_DIR, local_setting
from tools import ai

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", help="where to write the page, e.g. /var/www/html/ai.html")
    ap.add_argument("--no-fetch", action="store_true", help="skip the fetch; rewrite the page from data/ai.json")
    ap.add_argument("--home", default="./", help="the sidebar's link back to the dashboard (default: ./)")
    a = ap.parse_args()
    if not a.no_fetch:
        if not local_setting("sec_user_agent"):
            print("note: no sec_user_agent in local.json: using Yahoo figures, skipping the new-filings check",
                  file=sys.stderr)
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        ai.refresh(DATA_DIR / "ai.json", [])
    out = Path(a.out)
    out.write_text(standalone(ai, (a.home, "Low-9 / High-9", "pulse")), encoding="utf-8")
    print(f"wrote {out}")

if __name__ == "__main__":
    main()
