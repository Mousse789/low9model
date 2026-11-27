"""Turn the curated sources (sources.json) and live data (data/ai.json) into the signals the
page shows. Every signal carries its value, a status (ok / watch / danger), the rule that
produced the status, and where the number came from.

The thresholds are rules of thumb stated on the page — they are not backtested.
"""
from datetime import date

from . import metrics as M

def _closes(live, sym):
    rows = (live.get("prices") or {}).get(sym) or []
    return [d for d, _ in rows], [c for _, c in rows]

def _latest_high(readings):
    hi = [r for r in readings if r.get("confidence") == "high"]
    return max(hi, key=lambda r: r["date"]) if hi else None

def _year_ago(rows, d):
    """Value about one year before date d (±20 days), from [(date, value)]."""
    t = date.fromisoformat(d).toordinal() - 365
    best = min(rows, key=lambda r: abs(date.fromisoformat(r[0]).toordinal() - t), default=None)
    if best and abs(date.fromisoformat(best[0]).toordinal() - t) <= 20:
        return best
    return None

def signal(key, name, value, status, rule, fmt, source, detail="", asof=None, group=""):
    return {"key": key, "name": name, "value": value, "status": status, "rule": rule, "fmt": fmt,
            "source": source, "detail": detail, "asof": asof, "group": group}

# ---------------- CoreWeave ----------------

def coreweave(src, live):
    cw, cds = src["coreweave"], src["cds_bps"]["CRWV"]
    out = {"signals": []}
    sig = out["signals"].append
    fl = cw["filing"]

    last = _latest_high(cds)
    if last:
        pd5 = M.cds_default_probability(last["value"], 5)
        pd1 = M.cds_default_probability(last["value"], 1)
        out["cds"] = {"latest": last, "pd5": pd5, "pd1": pd1}
        sig(signal("crwv_cds", "CoreWeave 5-year CDS", last["value"], M.band(last["value"], 500, 1000),
                   "OK below 500 bps · Watch 500–1,000 · Danger 1,000+ (1,000 is the usual 'distressed' line)",
                   "bps", last["url"], f"implies {100 * pd5:.0f}% default probability over 5 years, "
                   f"{100 * pd1:.0f}% over 1 year (40% recovery)", last["date"], "CoreWeave"))

    d, c = _closes(live, "CRWV")
    if len(c) > 260:
        debt = cw["debt_m"]
        current = debt["recourse_current"] + debt["nonrecourse_current"]
        noncurrent = debt["recourse_noncurrent"] + debt["nonrecourse_noncurrent"]
        F = M.kmv_default_point(current, noncurrent) * 1e6
        E = c[-1] * cw["shares_outstanding_m"]["value"] * 1e6
        vol = M.realized_vol(c, 252)
        prior = c[-1] / c[-253] - 1
        rf_rows = (live.get("fred") or {}).get("DGS1") or []
        rf = rf_rows[-1][1] / 100 if rf_rows else 0.04
        dd, pd = M.naive_distance_to_default(E, F, vol, rf)              # risk-neutral: comparable with CDS
        dd_rw, pd_rw = M.naive_distance_to_default(E, F, vol, prior)     # the paper's own drift, for reference
        out["merton"] = {"E": E, "F": F, "vol": vol, "prior_return": prior, "rf": rf, "dd": dd, "pd": pd,
                         "dd_rw": dd_rw, "pd_rw": pd_rw, "price": c[-1], "date": d[-1]}
        cds_pd1 = out.get("cds", {}).get("pd1")
        sig(signal("crwv_merton", "CoreWeave stock-market-implied default risk (1 year)", pd, M.band(pd, 0.05, 0.20),
                   "OK below 5% · Watch 5–20% · Danger 20%+", "pct",
                   "Merton distance to default (Bharath & Shumway volatility), share price + 10-Q debt",
                   f"distance to default {dd:.2f} · equity ${E / 1e9:.1f}B vs default point ${F / 1e9:.1f}B · "
                   f"volatility {100 * vol:.0f}%"
                   + (f" · the CDS market implies {100 * cds_pd1:.0f}% over the same year" if cds_pd1 else ""),
                   d[-1], "CoreWeave"))
        out["price"] = {"dates": d, "closes": c, "drawdown": M.drawdown(c)}

    liq, mat = cw["liquidity_m"]["total"], cw["maturities_m"]["2027"]
    cover = liq / mat
    out["refi"] = {"liquidity": liq, "due_2027": mat, "cover": cover}
    sig(signal("crwv_refi", "CoreWeave liquidity vs 2027 debt due", cover, M.band(cover, 1.0, 0.5, higher_is_worse=False),
               "OK if liquidity covers next year's maturities (1.0×+) · Watch 0.5–1.0× · Danger below 0.5×", "x",
               fl["url"], f"${liq / 1e3:.1f}B liquidity (cash ${cw['liquidity_m']['cash'] / 1e3:.1f}B + undrawn facilities "
               f"${cw['liquidity_m']['facility_availability'] / 1e3:.1f}B) vs ${mat / 1e3:.1f}B principal due in 2027. "
               f"{cw['covenant_statement']}", fl["period_end"], "CoreWeave"))

    q = cw["q3_2026_m"]
    cov = q["adjusted_ebitda"] / q["interest_expense_net"]
    ebit_cov = q["adjusted_operating_income"] / q["interest_expense_net"]
    lo, hi = cw["guidance"]["q4_2026_interest_expense_b"]
    out["coverage"] = {"ebitda": cov, "ebit": ebit_cov}
    sig(signal("crwv_cov", "CoreWeave interest coverage (adj. EBITDA ÷ interest)", cov, M.band(cov, 3.0, 1.5, higher_is_worse=False),
               "OK 3×+ · Watch 1.5–3× · Danger below 1.5×", "x", fl["release_url"],
               f"Q3 adjusted EBITDA ${q['adjusted_ebitda'] / 1e3:.2f}B vs interest ${q['interest_expense_net'] / 1e3:.2f}B; "
               f"adjusted operating income covers only {ebit_cov:.2f}× · Q4 interest guided ${lo:.2f}–{hi:.2f}B",
               fl["period_end"], "CoreWeave"))
    return out

# ---------------- Anthropic ----------------

def anthropic(src, live):
    an = src["anthropic"]
    out = {"signals": []}
    sig = out["signals"].append
    pts = [(r["date"], r["value"]) for r in an["run_rate_b"]]
    steps = M.growth_steps(pts)
    out["steps"] = steps
    latest = an["run_rate_b"][-1]
    # 3-month windows smooth out the seasonal summer/winter dips the prospectus warns about
    from datetime import timedelta
    end = latest["date"]
    mid = (date.fromisoformat(end) - timedelta(days=round(3 * 365.25 / 12))).isoformat()
    g3, g3_prev = M.window_growth(pts, end, 3), M.window_growth(pts, mid, 3)
    out["window"] = {"end": end, "mid": mid, "g3": g3, "g3_prev": g3_prev}
    out["run_rate_trend"] = M.trend_label(g3, g3_prev)
    sig(signal("ant_rr", "Anthropic run-rate growth (last 3 months, per month)", g3,
               M.band(g3, 0.05, 0.0, higher_is_worse=False),
               "OK 5%+ per month · Watch 0–5% · Danger shrinking", "pct_month", latest["url"],
               f"{100 * g3:.1f}%/month over the 3 months to {end} vs {100 * g3_prev:.1f}%/month in the 3 months before: "
               f"{out['run_rate_trend']} · latest month {100 * steps[-1]['monthly']:+.1f}% "
               f"(${pts[-2][1]:.0f}B → ${pts[-1][1]:.0f}B)", latest["date"], "Anthropic"))

    qt = an["quarters"]
    rev = qt["revenue_m"]
    g = M.qoq(rev)
    out["qoq"] = g
    out["qoq_trend"] = M.trend_label(g[-1], g[-2])
    sig(signal("ant_qoq", "Anthropic revenue growth (quarter over quarter)", g[-1], M.band(g[-1], 0.20, 0.0, higher_is_worse=False),
               "OK 20%+ · Watch 0–20% · Danger shrinking", "pct", qt["source"]["url"],
               f"{qt['labels'][-1]} ${rev[-1] / 1e3:.1f}B vs {qt['labels'][-2]} ${rev[-2] / 1e3:.1f}B; the quarter before grew "
               f"{100 * g[-2]:.0f}% — {out['qoq_trend']}", qt["ends"][-1], "Anthropic"))

    comp = [c / r for c, r in zip(qt["compute_m"], rev)]
    out["compute_share"] = comp
    sig(signal("ant_compute", "Anthropic compute cost as % of revenue", comp[-1], M.band(comp[-1], 0.50, 0.80),
               "OK below 50% · Watch 50–80% · Danger 80%+ (rising = each dollar of revenue costs more compute)",
               "pct", qt["source"]["url"], f"{qt['labels'][-1]} {100 * comp[-1]:.0f}% vs {qt['labels'][-2]} {100 * comp[-2]:.0f}% · "
               f"a year earlier {100 * comp[-5]:.0f}%", qt["ends"][-1], "Anthropic"))

    d, c = _closes(live, "ANT")
    if c:
        ipo = an["ipo"]["price"]
        out["price"] = {"dates": d, "closes": c, "vs_ipo": c[-1] / ipo - 1, "ipo": ipo}
        sig(signal("ant_px", "Anthropic share price vs IPO ($83)", c[-1] / ipo - 1,
                   M.band(c[-1] / ipo - 1, 0.0, -0.20, higher_is_worse=False),
                   "OK above the IPO price · Watch 0 to −20% · Danger below −20%", "pct",
                   "Yahoo Finance daily close", f"${c[-1]:.2f} on {d[-1]} · high since listing ${max(c):.2f}", d[-1], "Anthropic"))
    return out

# ---------------- AI trade gauges ----------------

def gauges(src, live):
    out = {"signals": []}
    sig = out["signals"].append

    d, sox = _closes(live, "^SOX")
    if sox:
        dd = M.drawdown(sox)
        m200 = M.sma(sox, 200)
        out["sox"] = {"dates": d, "closes": sox, "drawdown": dd, "sma200": m200}
        sig(signal("sox", "Semiconductor index drawdown from its high", dd, M.band(dd, -0.15, -0.30, higher_is_worse=False),
                   "OK within 15% of the high · Watch 15–30% down · Danger 30%+ down", "pct", "Yahoo Finance (^SOX)",
                   f"{'below' if m200 and sox[-1] < m200 else 'above'} its 200-day average", d[-1], "Markets"))

    _, spy = _closes(live, "SPY")
    rels = []
    for s in ("NVDA", "AVGO", "TSM", "AMD", "MU"):
        _, c = _closes(live, s)
        r = M.rel_return(c, spy, 63)
        if r is not None:
            rels.append(r)
    if rels:
        avg = sum(rels) / len(rels)
        sig(signal("leaders", "AI chip leaders vs S&P 500 (3 months)", avg, M.band(avg, 0.0, -0.10, higher_is_worse=False),
                   "OK ahead of the S&P · Watch 0 to −10 points behind · Danger 10+ points behind", "pct_pts",
                   "Yahoo Finance", "average of NVDA, AVGO, TSM, AMD, MU return minus SPY return over 63 trading days",
                   None, "Markets"))

    fund = live.get("fundamentals") or {}
    now = ago = cfo = 0.0
    rows = []
    for s in ("MSFT", "GOOGL", "AMZN", "META", "ORCL"):
        cap = (fund.get(s) or {}).get("CapitalExpenditure") or []
        ocf = dict((fund.get(s) or {}).get("OperatingCashFlow") or [])
        if not cap:
            continue
        dl, vl = cap[-1]
        ya = _year_ago(cap, dl)
        if not ya:
            continue
        now += vl; ago += ya[1]; cfo += ocf.get(dl, 0.0)
        rows.append({"sym": s, "date": dl, "capex": vl, "year_ago": ya[1], "ocf": ocf.get(dl)})
    if rows and ago:
        yoy = now / ago - 1
        share = now / cfo if cfo else None
        out["capex"] = {"rows": rows, "total": now, "year_ago": ago, "yoy": yoy, "ocf_share": share}
        sig(signal("capex", "Big-5 cloud capex growth (latest quarter, year over year)", yoy, M.band(yoy, 0.20, 0.0, higher_is_worse=False),
                   "OK 20%+ (spending still rising fast) · Watch 0–20% · Danger falling — the AI buildout slowing", "pct",
                   "Yahoo Finance quarterly cash flow (MSFT, GOOGL, AMZN, META, ORCL)",
                   f"${now / 1e9:.0f}B in the latest quarters vs ${ago / 1e9:.0f}B a year earlier", max(r["date"] for r in rows), "Spending"))
        if share:
            sig(signal("capex_ocf", "Big-5 capex as % of operating cash flow", share, M.band(share, 0.80, 1.00),
                       "OK below 80% · Watch 80–100% · Danger 100%+ (spending more than the business generates — borrowing to build)",
                       "pct", "Yahoo Finance quarterly cash flow", f"${now / 1e9:.0f}B capex vs ${cfo / 1e9:.0f}B operating cash flow",
                       max(r["date"] for r in rows), "Spending"))

    rev = (fund.get("NVDA") or {}).get("TotalRevenue") or []
    if len(rev) >= 2:
        g = rev[-1][1] / rev[-2][1] - 1
        out["nvda"] = rev
        sig(signal("nvda", "Nvidia revenue growth (quarter over quarter)", g, M.band(g, 0.10, 0.0, higher_is_worse=False),
                   "OK 10%+ · Watch 0–10% · Danger shrinking", "pct", "Yahoo Finance quarterly income statement",
                   f"${rev[-1][1] / 1e9:.1f}B (quarter to {rev[-1][0]}) vs ${rev[-2][1] / 1e9:.1f}B", rev[-1][0], "Spending"))
    # stale data: the company has filed newer results than the quarter shown
    stale = {sym: i for sym, i in (live.get("results_filings") or {}).items() if i and i.get("newer")}
    uses = {"capex": ["MSFT", "GOOGL", "AMZN", "META", "ORCL"], "capex_ocf": ["MSFT", "GOOGL", "AMZN", "META", "ORCL"],
            "nvda": ["NVDA"]}
    for s in out["signals"]:
        hit = [(sym, stale[sym]) for sym in uses.get(s["key"], []) if sym in stale]
        if hit:
            s["stale"] = [{"sym": sym, "date": i["newer"][0]["date"], "form": i["newer"][0]["form"],
                           "url": i["newer"][0]["url"], "data_quarter": i["data_quarter"]} for sym, i in hit]

    hy = (live.get("fred") or {}).get("BAMLH0A0HYM2") or []
    if hy:
        v = hy[-1][1]
        out["hy"] = hy
        sig(signal("hy", "US high-yield credit spread", v, M.band(v, 4.0, 5.5),
                   "OK below 4% · Watch 4–5.5% · Danger 5.5%+ (broad credit stress, not just AI)", "pct_level",
                   "FRED: ICE BofA US High Yield OAS", "", hy[-1][0], "Credit"))

    orcl = _latest_high(src["cds_bps"]["ORCL"])
    if orcl:
        sig(signal("orcl_cds", "Oracle 5-year CDS", orcl["value"], M.band(orcl["value"], 150, 300),
                   "OK below 150 bps · Watch 150–300 · Danger 300+ (Oracle carries much of the AI data-centre debt)",
                   "bps", orcl["url"], orcl["note"], orcl["date"], "Credit"))

    d, vix = _closes(live, "^VIX")
    if vix:
        sig(signal("vix", "VIX (stock-market fear gauge)", vix[-1], M.band(vix[-1], 20, 30),
                   "OK below 20 · Watch 20–30 · Danger 30+", "num", "Yahoo Finance (^VIX)", "", d[-1], "Markets"))
    return out

def build(src, live):
    cw, an, g = coreweave(src, live), anthropic(src, live), gauges(src, live)
    signals = cw["signals"] + an["signals"] + g["signals"]
    counts = {s: sum(1 for x in signals if x["status"] == s) for s in ("ok", "watch", "danger")}
    return {"coreweave": cw, "anthropic": an, "gauges": g, "signals": signals, "counts": counts}
