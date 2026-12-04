"""Refresh the AI Trade page's fundamentals -> data/ai.json.

  fundamentals  quarterly capex, operating cash flow and revenue for the Big-5 cloud spenders and
                Nvidia, from the companies' SEC filings (XBRL). Cash-flow statements in 10-Qs are
                year-to-date, so each quarter is derived as YTD minus the previous YTD; the
                result is cross-checked against Yahoo Finance (which serves as the fallback)
  filings       SEC EDGAR: results filed after the data shown — for CoreWeave and Anthropic
                (whose filing numbers are hand-entered in sources.json) and for the six companies
                above (to flag a newer quarter not yet in the data). Needs the SEC contact in
                local.json; EDGAR rejects requests without one.
"""
import json, re, sys, time, urllib.request
from datetime import date, datetime, timedelta, timezone

from kit.config import local_setting

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124 Safari/537.36")
# CoreWeave and Anthropic: figures hand-entered in sources.json; only new filings are checked
CURATED_CIKS = {"CRWV": "0001769628", "ANT": "0002130357"}
# The Big-5 cloud spenders and Nvidia: quarterly figures fetched from their SEC filings
RESULTS_CIKS = {"MSFT": "0000789019", "GOOGL": "0001652044", "AMZN": "0001018724", "META": "0001326801",
                "ORCL": "0001341439", "NVDA": "0001045810"}

def _get(url, ua=UA, timeout=40, attempts=4):
    req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept": "application/json,text/xml,*/*"})
    for k in range(attempts):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception:
            if k == attempts - 1:
                raise
            time.sleep(2 * (k + 1))

SEC_TAGS = {"CapitalExpenditure": ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"],
            "OperatingCashFlow": ["NetCashProvidedByUsedInOperatingActivities"],
            "TotalRevenue": ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax"]}

def quarters_from_facts(facts, tags):
    """Discrete quarterly values from XBRL facts. Facts sharing a start date are year-to-date
    totals; consecutive ones 80-100 days apart differ by exactly one quarter. The latest filing
    wins when a period was restated. Returns [(end_date, value)] sorted by date."""
    best = {}
    for tag in tags:
        for r in facts["facts"].get("us-gaap", {}).get(tag, {}).get("units", {}).get("USD", []):
            if r.get("form") not in ("10-Q", "10-K") or "start" not in r:
                continue
            k = (r["start"], r["end"])
            if k not in best or r["filed"] > best[k]["filed"]:
                best[k] = r
    by_start = {}
    for (st, e), r in best.items():
        by_start.setdefault(st, []).append((e, r["val"]))
    out = {}
    for st, rows in by_start.items():
        prev_end, prev_val = st, 0.0
        for e, v in sorted(rows):
            if 80 <= (date.fromisoformat(e) - date.fromisoformat(prev_end)).days <= 100:
                out[e] = v - prev_val
            prev_end, prev_val = e, v
    return sorted(out.items())

def sec_fundamentals(cik):
    ua = local_setting("sec_user_agent")
    if not ua:
        return None
    facts = json.loads(_get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json", ua=ua))
    return {k: quarters_from_facts(facts, tags) for k, tags in SEC_TAGS.items()}

def fundamentals(symbol):
    types = ["quarterlyCapitalExpenditure", "quarterlyOperatingCashFlow", "quarterlyTotalRevenue"]
    j = json.loads(_get(f"https://query2.finance.yahoo.com/ws/fundamentals-timeseries/v1/finance/timeseries/"
                        f"{symbol}?type={','.join(types)}&period1=1420070400&period2={int(time.time())}"))
    out = {}
    for r in j["timeseries"]["result"]:
        t = r["meta"]["type"][0]
        out[t.replace("quarterly", "")] = [(x["asOfDate"], x["reportedValue"]["raw"]) for x in r.get(t, []) if x]
    if "CapitalExpenditure" in out:               # Yahoo reports capex as a negative cash flow
        out["CapitalExpenditure"] = [(d, -v) for d, v in out["CapitalExpenditure"]]
    return out

def new_filings(cik, since):
    """Filings with new financial results after `since` (ISO date), newest first: 10-Q, 10-K,
    and 8-Ks reporting Item 2.02 (results of operations) — not routine 8-Ks."""
    ua = local_setting("sec_user_agent")
    if not ua:
        return None
    x = _get(f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}&type=&dateb=&owner=include"
             f"&count=40&output=atom", ua=ua).decode("utf-8", "replace")
    out = []
    for e in re.findall(r"<entry>(.*?)</entry>", x, re.S):
        g = lambda t: (re.search(rf"<{t}>(.*?)</{t}>", e, re.S) or [None, ""])[1]
        form, items = g("filing-type"), g("items-desc")
        if (form in ("10-Q", "10-K") or (form == "8-K" and "2.02" in items)) and g("filing-date") > since:
            out.append({"date": g("filing-date"), "form": form, "url": g("filing-href"), "items": items})
    return out

def _previous(out_path):
    """Fundamentals from the last successful fetch, to fall back on."""
    try:
        return json.loads(out_path.read_text(encoding="utf-8")).get("fundamentals") or {}
    except (OSError, ValueError):
        return {}

def refresh(out_path, sources):
    """Fetch everything; a source that fails is recorded under `errors` instead of aborting.
    A company whose figures can't be fetched from either source keeps its figures from the
    previous fetch, so one bad day never drops it from the Big-5 totals."""
    prev = _previous(out_path)
    data = {"fetched": datetime.now(timezone.utc).isoformat(timespec="seconds"), "fundamentals": {},
            "filings": {}, "results_filings": {}, "errors": []}

    def attempt(label, fn):
        try:
            return fn()
        except Exception as e:
            data["errors"].append(f"{label}: {e!r}"[:300])
            print(f"  ! {label}: {e!r}", file=sys.stderr)
            return None

    print("  fundamentals (SEC filings, cross-checked against Yahoo) ...", flush=True)
    data["crosscheck"] = {"compared": 0, "mismatches": []}
    for s, cik in RESULTS_CIKS.items():
        sec = attempt(f"sec {s}", lambda cik=cik: sec_fundamentals(cik))
        yah = attempt(f"yahoo {s}", lambda s=s: fundamentals(s))
        time.sleep(0.2)
        if sec and any(sec.values()):
            data["fundamentals"][s] = {k: v for k, v in sec.items() if v}
            data.setdefault("source", {})[s] = "sec"
            for k, rows in (yah or {}).items():
                ref = dict(sec.get(k) or [])
                for d, v in rows:
                    if d in ref:
                        data["crosscheck"]["compared"] += 1
                        if abs(ref[d] - v) > max(1e6, 0.001 * abs(v)):
                            data["crosscheck"]["mismatches"].append(f"{s} {k} {d}: SEC {ref[d]:,.0f} vs Yahoo {v:,.0f}")
        elif yah:
            data["fundamentals"][s] = yah
            data.setdefault("source", {})[s] = "yahoo"
        elif prev.get(s):
            data["fundamentals"][s] = prev[s]
            data.setdefault("source", {})[s] = "previous fetch"
            data["errors"].append(f"{s}: no new figures, kept those from the previous fetch")
    print("  EDGAR filings ...", flush=True)
    since = {"CRWV": sources["coreweave"]["filing"]["filed"], "ANT": sources["anthropic"]["ipo"]["date"]}
    for sym, cik in CURATED_CIKS.items():
        data["filings"][sym] = attempt(f"edgar {sym}", lambda cik=cik, s=since[sym]: new_filings(cik, s))
        time.sleep(0.3)
    # The report for a quarter is filed 3-8 weeks after it ends (10-Ks up to ~60 days); results
    # filed more than 80 days after the latest quarter in the data are for a NEWER quarter.
    for sym, cik in RESULTS_CIKS.items():
        f = data["fundamentals"].get(sym) or {}
        series = f.get("TotalRevenue") or f.get("CapitalExpenditure") or []
        if series:
            after = (date.fromisoformat(series[-1][0]) + timedelta(days=80)).isoformat()
            v = attempt(f"edgar results {sym}", lambda cik=cik, a=after: new_filings(cik, a))
            data["results_filings"][sym] = {"data_quarter": series[-1][0], "newer": v}
            time.sleep(0.3)
    out_path.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    print(f"  wrote {out_path} ({len(data['fundamentals'])} companies, {len(data['errors'])} errors)")
    return data
