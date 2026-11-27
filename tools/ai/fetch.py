"""Refresh the AI Trade page's live data -> data/ai.json.

  prices        Yahoo daily closes (2 years) for the AI-trade tickers and market gauges
  fundamentals  Yahoo quarterly capex, operating cash flow and revenue (last ~5 quarters)
  credit        FRED: ICE BofA US High Yield option-adjusted spread
  filings       SEC EDGAR: CoreWeave / Anthropic 10-Q, 10-K and 8-K filings newer than the
                ones the hand-curated numbers in sources.json come from (needs the SEC contact
                in local.json — EDGAR rejects requests without one)
"""
import json, sys, time, urllib.request
from datetime import datetime, timezone

from kit.config import local_setting

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124 Safari/537.36")

PRICE_TICKERS = {
    "CRWV": "CoreWeave", "ANT": "Anthropic", "ORCL": "Oracle", "NVDA": "Nvidia", "AVGO": "Broadcom",
    "TSM": "TSMC", "AMD": "AMD", "MU": "Micron", "MSFT": "Microsoft", "GOOGL": "Alphabet",
    "AMZN": "Amazon", "META": "Meta", "VRT": "Vertiv",
    "^SOX": "Philadelphia Semiconductor index", "SPY": "S&P 500 (SPY)", "^VIX": "VIX",
}
AI_LEADERS = ["NVDA", "AVGO", "TSM", "AMD", "MU"]
HYPERSCALERS = ["MSFT", "GOOGL", "AMZN", "META", "ORCL"]
FUNDAMENTAL_TICKERS = HYPERSCALERS + ["NVDA", "CRWV"]
FRED_SERIES = {"BAMLH0A0HYM2": "ICE BofA US High Yield option-adjusted spread (%)",
               "DGS1": "1-year Treasury yield (%), the risk-free rate for the default model"}
EDGAR_CIKS = {"CRWV": "0001769628", "ANT": "0002130357"}
# companies whose quarterly numbers come from Yahoo: checked for results filed after the data
RESULTS_CIKS = {"MSFT": "0000789019", "GOOGL": "0001652044", "AMZN": "0001018724", "META": "0001326801",
                "ORCL": "0001341439", "NVDA": "0001045810"}

def _get(url, ua=UA, timeout=40, attempts=4):
    req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept": "application/json,text/csv,*/*"})
    for k in range(attempts):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception:
            if k == attempts - 1:
                raise
            time.sleep(2 * (k + 1))

def prices(symbol):
    """[(iso_date, close)] for the last 2 years, nulls dropped, in exchange time."""
    j = json.loads(_get(f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.request.quote(symbol)}"
                        f"?range=2y&interval=1d"))["chart"]["result"][0]
    off = j["meta"].get("gmtoffset", -18000)
    closes = j["indicators"]["quote"][0]["close"]
    out = {}
    for t, c in zip(j.get("timestamp") or [], closes):
        if c is not None and c > 0:
            out[datetime.fromtimestamp(t + off, tz=timezone.utc).date().isoformat()] = c
    return sorted(out.items())

def fundamentals(symbol):
    types = ["quarterlyCapitalExpenditure", "quarterlyOperatingCashFlow", "quarterlyTotalRevenue"]
    j = json.loads(_get(f"https://query2.finance.yahoo.com/ws/fundamentals-timeseries/v1/finance/timeseries/"
                        f"{symbol}?type={','.join(types)}&period1=1420070400&period2={int(time.time())}"))
    out = {}
    for r in j["timeseries"]["result"]:
        t = r["meta"]["type"][0]
        rows = [x for x in r.get(t, []) if x]
        key = t.replace("quarterly", "")
        out[key] = [(x["asOfDate"], x["reportedValue"]["raw"]) for x in rows]
    if "CapitalExpenditure" in out:               # Yahoo reports capex as a negative cash flow
        out["CapitalExpenditure"] = [(d, -v) for d, v in out["CapitalExpenditure"]]
    return out

def fred(series_id):
    # FRED stalls browser-like user agents from scripts; a plain identifier is answered promptly
    raw = _get(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}", ua="low9model/1.0").decode()
    rows = []
    for line in raw.splitlines()[1:]:
        d, v = line.split(",")
        if v not in (".", ""):
            rows.append((d, float(v)))
    return rows[-600:]

def new_filings(cik, since):
    """Filings with new financial results after `since` (ISO date), newest first: 10-Q, 10-K,
    and 8-Ks reporting Item 2.02 (results of operations) — not routine 8-Ks."""
    ua = local_setting("sec_user_agent")
    if not ua:
        return None
    import re
    x = _get(f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}&type=&dateb=&owner=include"
             f"&count=40&output=atom", ua=ua).decode("utf-8", "replace")
    out = []
    for e in re.findall(r"<entry>(.*?)</entry>", x, re.S):
        g = lambda t: (re.search(rf"<{t}>(.*?)</{t}>", e, re.S) or [None, ""])[1]
        form, items = g("filing-type"), g("items-desc")
        results = form in ("10-Q", "10-K") or (form == "8-K" and "2.02" in items)
        if results and g("filing-date") > since:
            out.append({"date": g("filing-date"), "form": form, "url": g("filing-href"), "items": items})
    return out

def refresh(out_path, sources):
    """Fetch everything; a source that fails is recorded under `errors` instead of aborting."""
    data = {"fetched": datetime.now(timezone.utc).isoformat(timespec="seconds"), "prices": {}, "fundamentals": {},
            "fred": {}, "filings": {}, "errors": []}

    def attempt(label, fn):
        try:
            return fn()
        except Exception as e:
            data["errors"].append(f"{label}: {e!r}"[:300])
            print(f"  ! {label}: {e!r}", file=sys.stderr)
            return None

    print("  prices ...", flush=True)
    for s in PRICE_TICKERS:
        v = attempt(f"prices {s}", lambda s=s: prices(s))
        if v:
            data["prices"][s] = v
        time.sleep(0.15)
    print("  fundamentals ...", flush=True)
    for s in FUNDAMENTAL_TICKERS:
        v = attempt(f"fundamentals {s}", lambda s=s: fundamentals(s))
        if v:
            data["fundamentals"][s] = v
        time.sleep(0.15)
    print("  FRED ...", flush=True)
    for sid in FRED_SERIES:
        v = attempt(f"fred {sid}", lambda sid=sid: fred(sid))
        if v:
            data["fred"][sid] = v
    print("  EDGAR filings ...", flush=True)
    since = {"CRWV": sources["coreweave"]["filing"]["filed"], "ANT": sources["anthropic"]["ipo"]["date"]}
    for sym, cik in EDGAR_CIKS.items():
        v = attempt(f"edgar {sym}", lambda sym=sym, cik=cik: new_filings(cik, since[sym]))
        data["filings"][sym] = v
        time.sleep(0.3)
    # The report for a quarter is filed 3-8 weeks after it ends (10-Ks up to ~60 days); results
    # filed more than 80 days after the latest quarter in the Yahoo data are for a NEWER quarter,
    # meaning the company has reported something Yahoo has not loaded yet.
    from datetime import date, timedelta
    data["results_filings"] = {}
    for sym, cik in RESULTS_CIKS.items():
        f = data["fundamentals"].get(sym) or {}
        series = f.get("TotalRevenue") or f.get("CapitalExpenditure") or []
        if not series:
            continue
        after = (date.fromisoformat(series[-1][0]) + timedelta(days=80)).isoformat()
        v = attempt(f"edgar results {sym}", lambda cik=cik, after=after: new_filings(cik, after))
        data["results_filings"][sym] = {"data_quarter": series[-1][0], "newer": v}
        time.sleep(0.3)
    out_path.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    print(f"  wrote {out_path} ({len(data['prices'])} price series, {len(data['errors'])} errors)")
    return data
