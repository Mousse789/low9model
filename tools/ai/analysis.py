"""Turn the curated sources (sources.json) and fetched fundamentals (data/ai.json) into the
key AI-trade signals, grouped by the question each answers:

  Demand         is AI revenue growing?            Anthropic and OpenAI run-rate, Anthropic quarterly revenue
  Spending       is the buildout still growing?    Big-5 capex, Nvidia revenue
  Funding        can it be paid for?               capex vs cash flow, CoreWeave and Oracle credit
  Profitability  does AI make money?               Anthropic compute cost per revenue dollar

Share prices are deliberately left out: they are the result, not the cause.
Every signal carries its value, a status (ok / watch / danger), the rule behind the status,
and its source. The thresholds are rules of thumb, not backtested.
"""
from datetime import date, timedelta

from . import metrics as M

GROUPS = ["Demand", "Spending", "Funding", "Profitability"]
BIG5 = ["MSFT", "GOOGL", "AMZN", "META", "ORCL"]

def _latest_high(readings):
    hi = [r for r in readings if r.get("confidence") == "high"]
    return max(hi, key=lambda r: r["date"]) if hi else None

def _year_ago(rows, d):
    """(date, value) about one year before d (±20 days), from [(date, value)]."""
    t = date.fromisoformat(d).toordinal() - 365
    best = min(rows, key=lambda r: abs(date.fromisoformat(r[0]).toordinal() - t), default=None)
    if best and abs(date.fromisoformat(best[0]).toordinal() - t) <= 20:
        return best
    return None

def cal_quarter(d):
    """'2026 Q3' for any date in Jul-Sep 2026 (Oracle's fiscal quarters end a month earlier)."""
    x = date.fromisoformat(d)
    return f"{x.year} Q{(x.month - 1) // 3 + 1}"

def signal(key, group, name, value, status, rule, fmt, source, detail, asof):
    return {"key": key, "group": group, "name": name, "value": value, "status": status, "rule": rule,
            "fmt": fmt, "source": source, "detail": detail, "asof": asof}

def build(src, live):
    an, cw = src["anthropic"], src["coreweave"]
    fund = live.get("fundamentals") or {}
    S, out = [], {}

    # ---------------- Demand ----------------
    def run_rate(key, who, rows, basis=""):
        pts = [(r["date"], r["value"]) for r in rows]
        latest = rows[-1]
        end = latest["date"]
        mid = (date.fromisoformat(end) - timedelta(days=round(3 * 365.25 / 12))).isoformat()
        g3, g3_prev = M.window_growth(pts, end, 3), M.window_growth(pts, mid, 3)
        trend = M.trend_label(g3, g3_prev)
        S.append(signal(key, "Demand", f"{who} run-rate growth", g3, M.band(g3, 0.05, 0.0, higher_is_worse=False),
                        "OK 5%+ a month · Watch 0–5% · Danger shrinking. 3-month window, because run-rate dips seasonally.",
                        "pct_month", latest["url"],
                        f"${latest['value']:.0f}B run-rate{basis} · {100 * g3_prev:.0f}%/mo in the prior 3 months → {trend}", end))
        return {"g3": g3, "g3_prev": g3_prev, "trend": trend, "end": end, "latest": latest}

    out["run_rate"] = run_rate("ant_rr", "Anthropic", an["run_rate_b"])
    if src.get("openai"):
        out["openai"] = run_rate("oai_rr", "OpenAI", src["openai"]["run_rate_b"], " (net of partners)")

    qt = an["quarters"]
    rev = qt["revenue_m"]
    g = M.qoq(rev)
    out["qoq"] = g
    S.append(signal("ant_qoq", "Demand", "Anthropic quarterly revenue growth", g[-1],
                    M.band(g[-1], 0.20, 0.0, higher_is_worse=False), "OK 20%+ a quarter · Watch 0–20% · Danger shrinking",
                    "pct", qt["source"]["url"],
                    f"{qt['labels'][-1]} ${rev[-1] / 1e3:.1f}B · prior quarter grew {100 * g[-2]:.0f}% → "
                    f"{M.trend_label(g[-1], g[-2])}", qt["ends"][-1]))

    # ---------------- Spending ----------------
    now = ago = 0.0
    rows = []
    for s in BIG5:
        cap = (fund.get(s) or {}).get("CapitalExpenditure") or []
        if not cap:
            continue
        ya = _year_ago(cap, cap[-1][0])
        if ya:
            now += cap[-1][1]; ago += ya[1]
            rows.append({"sym": s, "date": cap[-1][0], "capex": cap[-1][1], "year_ago": ya[1]})
    if rows and ago:
        yoy = now / ago - 1
        out["capex_rows"] = rows
        S.append(signal("capex", "Spending", "Big-5 capex growth", yoy, M.band(yoy, 0.20, 0.0, higher_is_worse=False),
                        "OK 20%+ a year · Watch 0–20% · Danger falling (the buildout slowing)", "pct",
                        "SEC filings: Microsoft, Alphabet, Amazon, Meta, Oracle",
                        f"${now / 1e9:.0f}B last quarter vs ${ago / 1e9:.0f}B a year earlier", max(r["date"] for r in rows)))

    nv = (fund.get("NVDA") or {}).get("TotalRevenue") or []
    if len(nv) >= 2:
        gn = nv[-1][1] / nv[-2][1] - 1
        S.append(signal("nvda", "Spending", "Nvidia revenue growth", gn, M.band(gn, 0.10, 0.0, higher_is_worse=False),
                        "OK 10%+ a quarter · Watch 0–10% · Danger shrinking", "pct", "SEC filings: Nvidia income statement",
                        f"${nv[-1][1] / 1e9:.1f}B last quarter", nv[-1][0]))

    # ---------------- Funding ----------------
    by_q = {}
    for s in BIG5:
        f = fund.get(s) or {}
        ocf = dict(f.get("OperatingCashFlow") or [])
        for d, v in f.get("CapitalExpenditure") or []:
            if d in ocf:
                q = by_q.setdefault(cal_quarter(d), {"capex": 0.0, "ocf": 0.0, "n": 0})
                q["capex"] += v; q["ocf"] += ocf[d]; q["n"] += 1
    quarters = [{"q": k, **v} for k, v in sorted(by_q.items()) if v["n"] == len(BIG5)][-8:]
    out["funding"] = quarters
    if quarters:
        last = quarters[-1]
        share = last["capex"] / last["ocf"]
        S.append(signal("capex_ocf", "Funding", "Big-5 capex as % of operating cash flow", share, M.band(share, 0.80, 1.00),
                        "OK below 80% · Watch 80–100% · Danger 100%+ (spending more than the business earns: borrowing to build)",
                        "pct", "SEC filings: cash-flow statements",
                        f"${last['capex'] / 1e9:.0f}B capex vs ${last['ocf'] / 1e9:.0f}B cash flow", last["q"]))

    cds = _latest_high(src["cds_bps"]["CRWV"])
    if cds:
        pd1, pd5 = M.cds_default_probability(cds["value"], 1), M.cds_default_probability(cds["value"], 5)
        out["cds"] = {"latest": cds, "pd1": pd1, "pd5": pd5}
        S.append(signal("crwv_cds", "Funding", "CoreWeave 5-year CDS", cds["value"], M.band(cds["value"], 500, 1000),
                        "OK below 500 bps · Watch 500–1,000 · Danger 1,000+ (distressed)", "bps", cds["url"],
                        f"implies {100 * pd1:.0f}% default risk within 1 year, {100 * pd5:.0f}% within 5", cds["date"]))

    liq, due = cw["liquidity_m"]["total"], cw["maturities_m"]["2027"]
    S.append(signal("crwv_refi", "Funding", "CoreWeave cash vs debt due in 2027", liq / due,
                    M.band(liq / due, 1.0, 0.5, higher_is_worse=False),
                    "OK 1.0×+ (can repay without new money) · Watch 0.5–1.0× · Danger below 0.5×", "x", cw["filing"]["url"],
                    f"${liq / 1e3:.1f}B cash + undrawn credit vs ${due / 1e3:.1f}B due · covenants met at Sep 30",
                    cw["filing"]["period_end"]))

    q = cw["q3_2026_m"]
    cov = q["adjusted_ebitda"] / q["interest_expense_net"]
    S.append(signal("crwv_cov", "Funding", "CoreWeave interest coverage", cov, M.band(cov, 3.0, 1.5, higher_is_worse=False),
                    "OK 3×+ · Watch 1.5–3× · Danger below 1.5× (adjusted EBITDA ÷ interest)", "x", cw["filing"]["release_url"],
                    f"operating profit covers only {q['adjusted_operating_income'] / q['interest_expense_net']:.2f}× · "
                    f"interest rising to ~${sum(cw['guidance']['q4_2026_interest_expense_b']) / 2:.1f}B a quarter",
                    cw["filing"]["period_end"]))

    orcl = _latest_high(src["cds_bps"]["ORCL"])
    if orcl:
        S.append(signal("orcl_cds", "Funding", "Oracle 5-year CDS", orcl["value"], M.band(orcl["value"], 150, 300),
                        "OK below 150 bps · Watch 150–300 · Danger 300+ (Oracle carries much of the AI data-centre debt)",
                        "bps", orcl["url"], "record high", orcl["date"]))

    # ---------------- Profitability ----------------
    comp = [c / r for c, r in zip(qt["compute_m"], rev)]
    out["compute_share"] = comp
    S.append(signal("ant_compute", "Profitability", "Anthropic compute cost per $ of revenue", comp[-1],
                    M.band(comp[-1], 0.50, 0.80), "OK below 50% · Watch 50–80% · Danger 80%+", "pct", qt["source"]["url"],
                    f"{100 * comp[-2]:.0f}% the quarter before, {100 * comp[-5]:.0f}% a year earlier", qt["ends"][-1]))

    # stale data: the company has filed newer results than the quarter shown
    stale = {sym: i for sym, i in (live.get("results_filings") or {}).items() if i and i.get("newer")}
    uses = {"capex": BIG5, "capex_ocf": BIG5, "nvda": ["NVDA"]}
    for s in S:
        hit = [(sym, stale[sym]) for sym in uses.get(s["key"], []) if sym in stale]
        if hit:
            s["stale"] = [{"sym": sym, "date": i["newer"][0]["date"], "form": i["newer"][0]["form"],
                           "url": i["newer"][0]["url"]} for sym, i in hit]

    counts = {st: sum(1 for x in S if x["status"] == st) for st in ("ok", "watch", "danger")}
    return {**out, "signals": S, "counts": counts}
