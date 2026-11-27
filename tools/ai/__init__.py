"""AI Trade — is the AI trade healthy or in danger?

Three questions, each answered from primary sources where they exist:
  1. CoreWeave credit stress: CDS readings (news-reported), a stock-market-implied default
     probability, liquidity vs maturities and interest coverage from the 10-Q.
  2. Anthropic revenue: run-rate milestones and quarterly revenue from the IPO prospectus and
     company announcements — growth rates, doubling time, and whether growth is slowing.
  3. AI-trade gauges: semiconductors, AI leaders vs the S&P, Big-5 capex and its funding,
     Nvidia growth, credit spreads, volatility.

Data: tools/ai/sources.json (hand-curated, every number with a source link) and data/ai.json
(prices and fundamentals fetched by `python desk.py run ai`). Calculations: metrics.py;
signal rules: analysis.py.
"""
import json
from pathlib import Path

from kit import ui
from kit.config import DATA_DIR
from . import analysis, fetch

META = dict(
    slug="ai",
    name="AI Trade",
    group="Macro",
    icon="globe",
    blurb="Is the AI trade healthy or in danger? CoreWeave credit, Anthropic's growth, capex, chips and credit spreads.",
)

HERE = Path(__file__).resolve().parent
SOURCES = HERE / "sources.json"
STATUS_TONE = {"ok": "pos", "watch": "warn", "danger": "neg"}
STATUS_WORD = {"ok": "OK", "watch": "Watch", "danger": "Danger"}

def sources():
    return json.loads(SOURCES.read_text(encoding="utf-8"))

def refresh(out_path, argv):
    fetch.refresh(out_path, sources())

def load():
    p = DATA_DIR / "ai.json"
    if not p.exists():
        return None
    src, live = sources(), json.loads(p.read_text(encoding="utf-8"))
    return {"src": src, "live": live, "model": analysis.build(src, live)}

# ---------------- formatting ----------------

def fmt(value, kind):
    if value is None:
        return "–"
    if kind == "bps":
        return f"{value:,.0f} bps"
    if kind == "pct":
        return f"{100 * value:.1f}%"
    if kind == "pct_month":
        return f"{100 * value:.1f}%/mo"
    if kind == "pct_pts":
        return f"{100 * value:+.1f} pts"
    if kind == "pct_level":
        return f"{value:.2f}%"
    if kind == "x":
        return f"{value:.2f}×"
    return f"{value:,.1f}"

def badge(status):
    if not status:
        return ""
    return f'<span class="st t-{STATUS_TONE[status]}">{STATUS_WORD[status]}</span>'

def link(url, text="source"):
    if not url or not url.startswith("http"):
        return ui.esc(url or "")
    return f'<a href="{ui.esc(url)}" target="_blank" rel="noopener">{ui.esc(text)}</a>'

# ---------------- summary (Overview card) ----------------

def summary(data):
    m, src = data["model"], data["src"]
    c = m["counts"]
    rr = src["anthropic"]["run_rate_b"][-1]
    cds = m["coreweave"].get("cds", {}).get("latest")
    kpis = [("Danger signals", c["danger"], "neg"), ("Watch", c["watch"], "warn"), ("OK", c["ok"], "pos")]
    note = []
    if cds:
        note.append(f"CoreWeave CDS {cds['value']:,.0f} bps")
    note.append(f"Anthropic run-rate ${rr['value']:.0f}B ({m['anthropic']['run_rate_trend']})")
    sox = m["gauges"].get("sox")
    if sox:
        note.append(f"semis {100 * sox['drawdown']:.0f}% from high")
    return dict(kpis=kpis, asof=data["live"]["fetched"], note=ui.esc(" · ".join(note)),
                badge=c["danger"] or None)

# ---------------- page sections ----------------

def _scorecard(m):
    rows, group = [], None
    for s in m["signals"]:
        if s["group"] != group:
            group = s["group"]
            rows.append(f'<tr class="grp"><td colspan="4">{ui.esc(group)}</td></tr>')
        stale = ""
        if s.get("stale"):
            stale = " ".join(f'<span class="stale">{ui.esc(x["sym"])} reported newer results on {ui.esc(x["date"])} '
                             f'({link(x["url"], x["form"])}) — not yet in this data</span>' for x in s["stale"])
        src = link(s["source"]) if s["source"].startswith("http") else ui.esc(s["source"])
        rows.append(
            f'<tr class="s-{s["status"]}"><td class="sn"><b>{ui.esc(s["name"])}</b>'
            f'<small>{ui.esc(s["detail"])}</small>{stale}</td>'
            f'<td class="sv">{ui.esc(fmt(s["value"], s["fmt"]))}</td>'
            f'<td class="ss">{badge(s["status"])}</td>'
            f'<td class="sr"><small>{ui.esc(s["rule"])}</small><small class="src">'
            f'{ui.esc(s["asof"] or "")}{" · " if s["asof"] else ""}{src}</small></td></tr>')
    return (f'<section class="panel"><div class="scroll-x"><table class="data score">'
            f'<tr><th>Signal</th><th class="num">Now</th><th>Status</th><th>Rule · as of · source</th></tr>'
            f'{"".join(rows)}</table></div></section>')

def _coreweave(m, src):
    cw, model = src["coreweave"], m["coreweave"]
    fl = cw["filing"]
    cds = model.get("cds", {})
    mer = model.get("merton", {})
    pd_cards = ""
    if cds:
        pd_cards += (f'<div class="pd"><div class="pv">{100 * cds["pd1"]:.0f}%</div><div class="pl">1-year default probability '
                     f'implied by the CDS ({cds["latest"]["value"]:,.0f} bps)</div>'
                     f'<div class="pf">{100 * cds["pd5"]:.0f}% over 5 years</div></div>')
    if mer:
        pd_cards += (f'<div class="pd"><div class="pv">{100 * mer["pd"]:.0f}%</div><div class="pl">1-year default probability '
                     f'implied by the stock price (${mer["price"]:.2f})</div>'
                     f'<div class="pf">distance to default {mer["dd"]:.2f}</div></div>')
    agree = ""
    if cds and mer:
        gap = abs(mer["pd"] - cds["pd1"])
        agree = (f'<p class="explain">Two independent markets — credit (CDS) and stock — '
                 f'{"roughly agree" if gap < 0.08 else "disagree"}: '
                 f'{100 * cds["pd1"]:.0f}% vs {100 * mer["pd"]:.0f}% over the next year. Both are '
                 f'<i>market-priced</i> (risk-neutral) probabilities, which run higher than historical default '
                 f'rates because investors demand a premium for bearing the risk.</p>')
    liq, mat = cw["liquidity_m"], cw["maturities_m"]
    q = cw["q3_2026_m"]
    facts = [
        ("Covenant status", cw["covenant_statement"]),
        ("Liquidity (Sep 30, 2026)", f"${liq['total'] / 1e3:.1f}B = cash ${liq['cash'] / 1e3:.1f}B + securities "
                                     f"${liq['marketable_securities'] / 1e3:.2f}B + undrawn facilities ${liq['facility_availability'] / 1e3:.1f}B"),
        ("Debt principal", f"${mat['total'] / 1e3:.1f}B, of which ${mat['2026 (Q4)'] / 1e3:.1f}B due in Q4 2026 and "
                           f"${mat['2027'] / 1e3:.1f}B in 2027"),
        ("Q3 2026", f"revenue ${q['revenue'] / 1e3:.2f}B (+{100 * (q['revenue'] / q['revenue_year_ago'] - 1):.0f}% y/y) · "
                    f"adj. EBITDA ${q['adjusted_ebitda'] / 1e3:.2f}B · net loss ${-q['net_loss'] / 1e3:.2f}B · "
                    f"capex ${q['capex'] / 1e3:.1f}B"),
        ("Interest", f"contractual interest ${q['contractual_interest']:,}M in Q3 vs ${q['contractual_interest_year_ago']:,}M a year "
                     f"earlier; Q4 interest guided ${cw['guidance']['q4_2026_interest_expense_b'][0]:.2f}–"
                     f"{cw['guidance']['q4_2026_interest_expense_b'][1]:.2f}B"),
        ("Backlog", f"${cw['backlog_b']:.1f}B of contracted future revenue"),
    ]
    facts_html = "".join(f"<tr><td>{ui.esc(k)}</td><td>{ui.esc(v)}</td></tr>" for k, v in facts)
    return f"""{ui.section_label('1 · CoreWeave — how likely is a default?')}
<div class="grid2">
  <section class="panel"><div class="panel-h"><span class="ttl">5-year CDS spread, as reported</span>
    <small>filled = several outlets or a named provider · hollow = single unattributed report</small></div>
    <div class="chart" id="ch-cds"></div>
    <p class="note-s">There is no free CDS data feed; these are readings quoted in the news, and some conflict.
    The stock-market estimate on the right updates automatically and is the cross-check.</p></section>
  <section class="panel"><div class="panel-h"><span class="ttl">Default probability, two ways</span></div>
    <div class="pds">{pd_cards}</div>{agree}</section>
</div>
<div class="grid2">
  <section class="panel"><div class="panel-h"><span class="ttl">Debt coming due vs cash on hand</span>
    <small>principal by year · line = total liquidity on Sep 30, 2026</small></div>
    <div class="chart" id="ch-mat"></div></section>
  <section class="panel"><div class="panel-h"><span class="ttl">From the Q3 2026 10-Q</span>
    <small>{link(fl["url"], "10-Q")} · {link(fl["release_url"], "earnings release")}</small></div>
    <table class="data facts">{facts_html}</table></section>
</div>
<section class="panel"><div class="panel-h"><span class="ttl">CoreWeave share price</span><small>daily close</small></div>
  <div class="chart" id="ch-crwv"></div></section>"""

def _anthropic(m, src):
    an, model = src["anthropic"], m["anthropic"]
    steps = model["steps"]
    pts = an["run_rate_b"]
    kind_word = {"filing": "SEC filing", "company": "company", "press": "press"}
    rows = []
    for st, p in zip(steps, pts[1:]):
        dbl = f'{st["doubling_months"]:.1f} mo' if st["doubling_months"] else "–"
        rows.append(f'<tr><td>{ui.esc(st["from"])} → {ui.esc(st["to"])}</td><td class="num">{st["months"]:.1f}</td>'
                    f'<td class="num">${p["value"]:.0f}B</td><td class="num"><b>{100 * st["monthly"]:.1f}%</b></td>'
                    f'<td class="num">{dbl}</td><td class="num">+${st["added_per_month"]:.1f}B</td>'
                    f'<td>{link(p["url"], kind_word[p["kind"]])}</td></tr>')
    w = model["window"]
    qt = an["quarters"]
    cu = an["customers"]
    verdict_tone = {"accelerating": "pos", "steady": "warn", "slowing": "neg"}.get(model["run_rate_trend"], "mut")
    return f"""{ui.section_label('2 · Anthropic revenue — speeding up or slowing down?')}
<section class="panel"><div class="panel-h"><span class="ttl">Run-rate revenue, $B — log scale</span>
  <small>on a log scale a straight line is steady growth; a line that flattens is slowing growth</small></div>
  <div class="chart tall" id="ch-rr"></div>
  <div class="verdict-row"><span class="st t-{verdict_tone}">{ui.esc(model["run_rate_trend"])}</span>
  <span>Over the last 3 months (to {ui.esc(w["end"])}) run-rate grew <b>{100 * w["g3"]:.1f}% a month</b>, against
  <b>{100 * w["g3_prev"]:.1f}% a month</b> in the 3 months before. Comparing 3-month windows smooths out the seasonal
  summer and winter dips the prospectus warns about.</span></div></section>
<section class="panel"><div class="panel-h"><span class="ttl">Growth between each reported data point</span>
  <small>monthly growth compounds; doubling time = how long at that pace to double</small></div>
  <div class="scroll-x"><table class="data steps"><tr><th>Period</th><th class="num">Months</th><th class="num">Reached</th>
  <th class="num">Growth / month</th><th class="num">Doubling</th><th class="num">Added / month</th><th>Source</th></tr>
  {"".join(rows)}</table></div></section>
<div class="grid2">
  <section class="panel"><div class="panel-h"><span class="ttl">Quarterly revenue (GAAP), $B</span>
    <small>{link(qt["source"]["url"], "prospectus")} · label = growth vs prior quarter</small></div>
    <div class="chart" id="ch-q"></div>
    <p class="note-s">Row under the bars: compute cost as a share of revenue — falling means each dollar of revenue
    needs less compute.</p></section>
  <section class="panel"><div class="panel-h"><span class="ttl">Customers and retention</span>
    <small>{link(cu["url"], "prospectus")} · as of {ui.esc(cu["date"])}</small></div>
    <table class="data facts">
      <tr><td>Customers over $100K a year</td><td>{cu["over_100k"]:,}+ (from {cu["over_100k_year_ago"]:,}+ a year earlier)</td></tr>
      <tr><td>Customers over $1M a year</td><td>{cu["over_1m"]:,}+</td></tr>
      <tr><td>Customers over $10M a year</td><td>about {cu["over_10m"]}</td></tr>
      <tr><td>Net revenue retention</td><td>about {100 * cu["net_revenue_retention"]:,.0f}% (existing customers' spend vs a year earlier)</td></tr>
      <tr><td>Run-rate definition</td><td>{ui.esc(an["run_rate_definition"])}</td></tr>
    </table></section>
</div>
<section class="panel"><div class="panel-h"><span class="ttl">Anthropic share price since the IPO</span>
  <small>dashed line = $83 IPO price ({ui.esc(an["ipo"]["date"])})</small></div>
  <div class="chart short" id="ch-ant"></div></section>"""

def _gauges(m, live):
    g = m["gauges"]
    cap = g.get("capex")
    cap_rows = ""
    if cap:
        for r in cap["rows"]:
            share = f'{100 * r["capex"] / r["ocf"]:.0f}%' if r.get("ocf") else "–"
            cap_rows += (f'<tr><td><b>{ui.esc(r["sym"])}</b></td><td>{ui.esc(r["date"])}</td>'
                         f'<td class="num">${r["capex"] / 1e9:.1f}B</td><td class="num">${r["year_ago"] / 1e9:.1f}B</td>'
                         f'<td class="num">{100 * (r["capex"] / r["year_ago"] - 1):+.0f}%</td><td class="num">{share}</td></tr>')
        cap_rows += (f'<tr class="tot"><td><b>Total</b></td><td></td><td class="num">${cap["total"] / 1e9:.0f}B</td>'
                     f'<td class="num">${cap["year_ago"] / 1e9:.0f}B</td><td class="num">{100 * cap["yoy"]:+.0f}%</td>'
                     f'<td class="num">{100 * cap["ocf_share"]:.0f}%</td></tr>' if cap.get("ocf_share") else "")
    return f"""{ui.section_label('3 · The wider AI trade')}
<div class="grid2">
  <section class="panel"><div class="panel-h"><span class="ttl">Semiconductors vs the S&amp;P 500</span>
    <small>both rebased to 100 two years ago</small></div><div class="chart" id="ch-sox"></div></section>
  <section class="panel"><div class="panel-h"><span class="ttl">AI stocks, distance from their highs</span>
    <small>latest close vs the highest close in two years</small></div><div class="chart" id="ch-dd"></div></section>
</div>
<section class="panel"><div class="panel-h"><span class="ttl">Big-5 capital spending, latest quarter</span>
  <small>Yahoo Finance cash-flow data · capex share = capex ÷ operating cash flow (over 100% = borrowing to build)</small></div>
  <div class="scroll-x"><table class="data capex"><tr><th>Company</th><th>Quarter to</th><th class="num">Capex</th>
  <th class="num">Year earlier</th><th class="num">Growth</th><th class="num">Capex share of cash flow</th></tr>
  {cap_rows}</table></div></section>
<section class="panel"><div class="panel-h"><span class="ttl">US high-yield credit spread</span>
  <small>FRED · ICE BofA US High Yield option-adjusted spread, % — broad credit stress beyond AI</small></div>
  <div class="chart short" id="ch-hy"></div></section>"""

def _method(src, live):
    errs = live.get("errors") or []
    fl = live.get("filings") or {}
    new = []
    for sym, rows in fl.items():
        for r in rows or []:
            new.append(f'{ui.esc(sym)} filed a {ui.esc(r["form"])} on {ui.esc(r["date"])} ({link(r["url"], "EDGAR")})')
    new_html = (f'<div class="alert">New results filed since the numbers on this page were entered — update '
                f'<code>tools/ai/sources.json</code>: {"; ".join(new)}</div>') if new else ""
    return new_html + ui.fold(f'{ui.dot("mut")}Method, sources and limits<small>what every number means</small>', f"""
<div class="note-b">
<b>Status rules</b> are rules of thumb written next to each signal; they are not backtested.<br><br>
<b>CDS-implied default probability</b> uses the standard constant-hazard approximation: hazard = spread ÷ (1 − 40% recovery),
probability over T years = 1 − e<sup>−hazard×T</sup>. 1,314 bps → 20% over one year, 67% over five.<br><br>
<b>Stock-implied default probability</b> is a Merton distance-to-default: CoreWeave's market value (share price × 554M shares)
against a default point of debt due within a year plus half of longer-term debt (from the 10-Q), with Bharath &amp; Shumway's
(2008) closed-form volatility approximation and the 1-year Treasury yield as the drift, so it is a market-priced (risk-neutral)
probability like the CDS one.<br><br>
<b>Anthropic run-rate</b> is the company's annualised measure (definition in the table above). Points come from the SEC
prospectus, the company's own funding announcements, and press reports of investor updates; each row links to its source.
Run-rate is noisy month to month, so the trend compares 3-month windows (interpolated on a log scale between points).<br><br>
<b>Sources:</b> SEC EDGAR (CoreWeave 10-Q and earnings release, Anthropic final prospectus), anthropic.com, CNBC, VentureBeat
(Bloomberg report), and news reports of CDS levels (S&amp;P Global Market Intelligence and Bloomberg are cited by some);
prices and quarterly cash flows from Yahoo Finance; credit spreads and the Treasury yield from FRED.<br><br>
<b>Updating:</b> <code>python desk.py run ai</code> refreshes prices, cash flows and spreads, and checks EDGAR for new results
filings. Filing-based numbers live in <code>tools/ai/sources.json</code> with their source links.
{('<br><br><b>Fetch errors in the last refresh:</b> ' + ui.esc('; '.join(errs))) if errs else ''}
</div>""")

def _payload(m, src, live):
    def px(sym, start=None):
        rows = (live.get("prices") or {}).get(sym) or []
        return [[d, round(c, 4)] for d, c in rows if not start or d >= start]
    cds = [{"t": r["date"], "v": r["value"], "filled": r["confidence"] == "high", "tip": f'{r["date"]}: {r["value"]:,.0f} bps — {r["note"]}'}
           for r in src["cds_bps"]["CRWV"]]
    mat = src["coreweave"]["maturities_m"]
    bars = [{"label": k, "value": v / 1e3, "tip": f"${v / 1e3:.1f}B principal due {k}"} for k, v in mat.items() if k != "total"]
    rr = [{"t": r["date"], "v": r["value"], "kind": r["kind"], "tip": f'{r["date"]}: ${r["value"]:.0f}B ({r["kind"]}) — {r["precision"]}'}
          for r in src["anthropic"]["run_rate_b"]]
    qt = src["anthropic"]["quarters"]
    g = m["anthropic"]["qoq"]
    comp = m["anthropic"]["compute_share"]
    qbars = [{"label": l.replace(" 20", "’"), "value": v / 1e3, "top": (f"{100 * gg:+.0f}%" if gg is not None else ""),
              "under": f"{100 * c:.0f}%", "tip": f"{l}: ${v / 1e3:.2f}B revenue; compute {100 * c:.0f}% of revenue"}
             for l, v, gg, c in zip(qt["labels"], qt["revenue_m"], g, comp)]
    dd = []
    for s in ("CRWV", "ORCL", "NVDA", "AVGO", "TSM", "AMD", "MU", "MSFT", "GOOGL", "AMZN", "META", "VRT", "SPY"):
        rows = (live.get("prices") or {}).get(s) or []
        if rows:
            c = [x for _, x in rows]
            dd.append({"label": s, "value": 100 * (c[-1] / max(c) - 1), "tip": f"{s}: {100 * (c[-1] / max(c) - 1):.0f}% from its 2-year high"})
    dd.sort(key=lambda r: r["value"])
    hy = [[d, v] for d, v in ((live.get("fred") or {}).get("BAMLH0A0HYM2") or [])]
    return {"cds": cds, "maturities": bars, "liquidity": src["coreweave"]["liquidity_m"]["total"] / 1e3,
            "crwv": px("CRWV"), "rr": rr, "quarters": qbars, "ant": px("ANT"), "ipo": src["anthropic"]["ipo"]["price"],
            "sox": px("^SOX"), "spy": px("SPY"), "dd": dd, "hy": hy}

def render(data):
    m, src, live = data["model"], data["src"], data["live"]
    c = m["counts"]
    rr = src["anthropic"]["run_rate_b"][-1]
    cds = m["coreweave"].get("cds", {}).get("latest")
    sox = m["gauges"].get("sox", {})
    tiles = ui.tiles([
        ("Signals in danger", f'{c["danger"]} of {sum(c.values())}', "neg", True),
        ("CoreWeave CDS", f'{cds["value"]:,.0f} bps' if cds else "–", "neg"),
        (f'Anthropic run-rate · {m["anthropic"]["run_rate_trend"]}', f'${rr["value"]:.0f}B', "warn"),
        ("Semis from high", f'{100 * sox["drawdown"]:.0f}%' if sox else "–", "neg"),
    ])
    body = f"""<div class="ai">
{tiles}
{ui.section_label('Scorecard — every signal, its rule, and where the number comes from')}
{_scorecard(m)}
{_coreweave(m, src)}
{_anthropic(m, src)}
{_gauges(m, live)}
{_method(src, live)}
<div id="ai-tip" role="tooltip"></div>
</div>
<script>window.AI = {json.dumps(_payload(m, src, live), separators=(",", ":")).replace("</", "<\\/")};</script>"""
    meta = [f'<span class="pill">{ui.dot("pos")}<span>Market data {ui.time_tag(live["fetched"], ago=True)}</span></span>',
            f'<span class="pill">{c["danger"]} danger · {c["watch"]} watch · {c["ok"]} OK</span>']
    return dict(subtitle="Signals for whether the AI trade is healthy or in danger — from SEC filings, company "
                         "announcements and market prices, each number linked to its source.",
                meta=meta, body=body,
                css=(HERE / "page.css").read_text(encoding="utf-8"),
                js=(HERE / "page.js").read_text(encoding="utf-8"))
