"""AI Trade — the fundamentals behind the AI trade, not the share prices that result from them.

Four questions, each answered with a few key numbers from primary sources:
  Demand         is AI revenue growing?          Anthropic and OpenAI run-rate, Anthropic quarterly revenue
  Spending       is the buildout still growing?  Big-5 capex, Nvidia revenue
  Funding        can it be paid for?             capex vs cash flow, CoreWeave and Oracle credit
  Profitability  does AI make money?             Anthropic compute cost per revenue dollar

Data: tools/ai/sources.json (hand-entered filing numbers, each with its source link) and
data/ai.json (quarterly fundamentals fetched by `python desk.py run ai`). Rules: analysis.py.
"""
import json
from pathlib import Path

from kit import ui
from kit.config import DATA_DIR
from . import analysis, fetch, metrics

META = dict(
    slug="ai",
    name="AI Trade",
    group="Macro",
    icon="globe",
    blurb="The fundamentals behind the AI trade: demand, spending, funding and profitability.",
)

HERE = Path(__file__).resolve().parent
SOURCES = HERE / "sources.json"
TONE = {"ok": "pos", "watch": "warn", "danger": "neg"}
WORD = {"ok": "OK", "watch": "Watch", "danger": "Danger"}
QUESTION = {"Demand": "Is AI revenue growing?", "Spending": "Is the buildout still growing?",
            "Funding": "Can it be paid for?", "Profitability": "Does AI make money?"}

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

def fmt(value, kind):
    if value is None:
        return "–"
    return {"bps": f"{value:,.0f} bps", "pct": f"{100 * value:.0f}%", "pct_month": f"{100 * value:.1f}%/mo",
            "x": f"{value:.2f}×"}.get(kind, f"{value:,.1f}")

def link(url, text):
    """A link that opens in a new tab; a non-URL (e.g. "SEC filings: ...") is returned as plain text."""
    return f'<a href="{ui.esc(url)}" target="_blank" rel="noopener">{ui.esc(text)}</a>' if url.startswith("http") else ui.esc(url)

def summary(data):
    m = data["model"]
    c, rr = m["counts"], m["run_rate"]
    by = {s["key"]: s for s in m["signals"]}
    note = [f"Anthropic run-rate ${rr['latest']['value']:.0f}B, growth {rr['trend']}"]
    if m.get("openai"):
        note.append(f"OpenAI ${m['openai']['latest']['value']:.0f}B, {m['openai']['trend']}")
    if "capex" in by:
        note.append(f"Big-5 capex {fmt(by['capex']['value'], 'pct')} y/y")
    if "crwv_cds" in by:
        note.append(f"CoreWeave CDS {fmt(by['crwv_cds']['value'], 'bps')}")
    return dict(kpis=[("Danger", c["danger"], "neg"), ("Watch", c["watch"], "warn"), ("OK", c["ok"], "pos")],
                asof=data["live"]["fetched"], note=ui.esc(" · ".join(note)), badge=c["danger"] or None)

def _scorecard(m):
    rows = []
    for group in analysis.GROUPS:
        sig = [s for s in m["signals"] if s["group"] == group]
        if not sig:
            continue
        rows.append(f'<tr class="grp"><td colspan="3">{ui.esc(group)} <span>— {ui.esc(QUESTION[group])}</span></td></tr>')
        for s in sig:
            stale = "".join(f'<span class="stale">{ui.esc(x["sym"])} reported newer results on {ui.esc(x["date"])} '
                            f'({link(x["url"], x["form"])}), not yet in this data</span>' for x in s.get("stale", []))
            src = link(s["source"], "source")      # a plain-text source (not a URL) is shown as text
            rows.append(
                f'<tr class="s-{s["status"]}"><td class="sn"><b>{ui.esc(s["name"])}</b>'
                f'<small>{ui.esc(s["detail"])} · {ui.esc(s["asof"])} · {src}</small>{stale}</td>'
                f'<td class="sv">{ui.esc(fmt(s["value"], s["fmt"]))}</td>'
                f'<td class="ss"><span class="st t-{TONE[s["status"]]}" title="{ui.esc(s["rule"])}">{WORD[s["status"]]}</span></td></tr>')
    return f'<section class="panel"><table class="data score">{"".join(rows)}</table></section>'

def _payload(m, src):
    an, cw = src["anthropic"], src["coreweave"]
    def rr_points(rows, who):
        return [{"t": r["date"], "v": r["value"], "kind": r["kind"],
                 "tip": f'{who} {r["date"]}: ${r["value"]:g}B ({r["kind"]}) — {r["precision"]}'} for r in rows]
    rr = rr_points(an["run_rate_b"], "Anthropic")
    oai = rr_points(src["openai"]["run_rate_b"], "OpenAI") if src.get("openai") else []
    qt = an["quarters"]
    qbars = [{"label": l.replace(" 20", "’"), "value": v / 1e3, "top": (f"{100 * g:+.0f}%" if g is not None else ""),
              "under": f"{100 * c:.0f}%", "tip": f"{l}: ${v / 1e3:.2f}B revenue, compute {100 * c:.0f}% of revenue"}
             for l, v, g, c in zip(qt["labels"], qt["revenue_m"], m["qoq"], m["compute_share"])]
    fund = [{"label": f'{q["q"][-2:]}’{q["q"][2:4]}', "values": [q["capex"] / 1e9, q["ocf"] / 1e9],
             "tip": f'{q["q"]}: capex ${q["capex"] / 1e9:.0f}B vs operating cash flow ${q["ocf"] / 1e9:.0f}B '
                    f'({100 * q["capex"] / q["ocf"]:.0f}%)'} for q in m.get("funding", [])]
    mat = [{"label": k, "value": v / 1e3, "tip": f"${v / 1e3:.1f}B principal due {k}"}
           for k, v in cw["maturities_m"].items() if k != "total"]
    cds = [{"t": r["date"], "v": r["value"], "filled": r["confidence"] == "high",
            "tip": f'{r["date"]}: {r["value"]:,.0f} bps — {r["note"]}'} for r in src["cds_bps"]["CRWV"]]
    return {"rr": rr, "oai": oai, "quarters": qbars, "funding": fund, "maturities": mat,
            "liquidity": cw["liquidity_m"]["total"] / 1e3, "cds": cds}

def _method(m, src, live):
    new = [f'{ui.esc(sym)} filed a {ui.esc(r["form"])} on {ui.esc(r["date"])} ({link(r["url"], "EDGAR")})'
           for sym, rows in (live.get("filings") or {}).items() for r in rows or []]
    alert = (f'<div class="alert">New results since the filing numbers here were entered — update '
             f'<code>tools/ai/sources.json</code>: {"; ".join(new)}</div>') if new else ""
    rules = "".join(f"<li><b>{ui.esc(s['name'])}:</b> {ui.esc(s['rule'])}</li>" for s in m["signals"])
    errs = live.get("errors") or []
    x = live.get("crosscheck") or {}
    cc = (f"{x['compared']} overlapping values compared, {len(x['mismatches'])} mismatches"
          + (f" ({'; '.join(x['mismatches'][:5])})" if x.get("mismatches") else "")) if x.get("compared") else "not run"
    return alert + ui.fold(f'{ui.dot("mut")}Method, rules and sources<small>what each number means</small>', f"""
<div class="note-b">
<b>Status rules</b> (rules of thumb, not backtested):<ul>{rules}</ul>
<b>Run-rate</b> is annualised revenue. Anthropic: {ui.esc(src["anthropic"]["run_rate_definition"])}
OpenAI: {ui.esc(src["openai"]["basis"]) if src.get("openai") else ""}
Growth is compared over 3-month windows, interpolated on a log scale between reported points, so seasonal dips
don't look like a trend change.<br><br>
<b>CDS-implied default risk</b> = 1 − e<sup>−hazard × years</sup>, hazard = spread ÷ (1 − 40% recovery). There is no free
CDS feed; readings are as quoted in the news (filled dots = several outlets or a named provider).<br><br>
<b>Sources:</b> SEC filings (CoreWeave Q3 2026 10-Q and earnings release; Anthropic's IPO prospectus), Anthropic's
funding announcements, press reports where noted, and the quarterly cash-flow and income statements in SEC filings
(Microsoft, Alphabet, Amazon, Meta, Oracle, Nvidia), derived from year-to-date totals and cross-checked against Yahoo
Finance: {cc}. Refresh with <code>python desk.py run ai</code>.
{('<br><br><b>Fetch errors:</b> ' + ui.esc('; '.join(errs))) if errs else ''}
</div>""".replace("{cc}", ui.esc(cc)))

def render(data):
    m, src, live = data["model"], data["src"], data["live"]
    c, rr = m["counts"], m["run_rate"]
    tones = {"accelerating": "pos", "steady": "warn", "slowing": "neg"}

    def verdict(who, r, basis=""):
        return (f'<div class="verdict-row"><span class="st t-{tones.get(r["trend"], "mut")}">{ui.esc(r["trend"])}</span>'
                f'<span><b>{who}</b>{basis}: <b>{100 * r["g3"]:.1f}% a month</b> over the 3 months to {ui.esc(r["end"])}, vs '
                f'<b>{100 * r["g3_prev"]:.1f}%</b> in the 3 months before.</span></div>')
    oai = m.get("openai")
    gross = src.get("openai", {}).get("gross_comparable")
    ant_then = gross and metrics.value_at([(r["date"], r["value"]) for r in src["anthropic"]["run_rate_b"]], gross["date"])
    verdicts = verdict("Anthropic", rr) + (verdict("OpenAI", oai, " (net of partners)") if oai else "")
    compare = (f'<p class="note-s">Levels are not like for like: OpenAI reports its own share (net), Anthropic a broader '
               f'measure. On the basis investors use to compare the two, OpenAI was about ${gross["value"]:.0f}B in late '
               f'September vs Anthropic\'s ~${ant_then:.0f}B ({link(gross["url"], "CNBC")}). Compare growth rates, not levels.</p>'
               if oai and ant_then else "")
    body = f"""<div class="ai">
{_scorecard(m)}
{ui.section_label('Demand — AI lab run-rate revenue')}
<section class="panel"><div class="panel-h"><span class="ttl">Run-rate, $B — log scale</span>
  <small>straight line = steady growth · flattening = slowing · hollow = press-reported</small></div>
  <div class="chart" id="ch-rr"></div>
  {verdicts}{compare}</section>
<div class="grid2">
  <section class="panel"><div class="panel-h"><span class="ttl">Anthropic quarterly revenue, $B</span>
    <small>label = growth vs prior quarter · row = compute cost % of revenue</small></div>
    <div class="chart" id="ch-q"></div></section>
  <section class="panel"><div class="panel-h"><span class="ttl">Big-5 capex vs operating cash flow, $B</span>
    <small>capex above cash flow = funded by borrowing</small></div>
    <div class="chart" id="ch-fund"></div></section>
</div>
<div class="grid2">
  <section class="panel"><div class="panel-h"><span class="ttl">CoreWeave debt due vs cash on hand, $B</span>
    <small>line = cash + undrawn credit, Sep 30, 2026</small></div>
    <div class="chart" id="ch-mat"></div></section>
  <section class="panel"><div class="panel-h"><span class="ttl">CoreWeave 5-year CDS, bps</span>
    <small>as reported in the news · hollow = unconfirmed</small></div>
    <div class="chart" id="ch-cds"></div></section>
</div>
{_method(m, src, live)}
<div id="ai-tip" role="tooltip"></div>
</div>
<script>window.AI = {json.dumps(_payload(m, src), separators=(",", ":")).replace("</", "<\\/")};</script>"""
    meta = [f'<span class="pill">{c["danger"]} danger · {c["watch"]} watch · {c["ok"]} OK</span>',
            f'<span class="pill">{ui.dot("pos")}<span>Updated {ui.time_tag(live["fetched"], ago=True)}</span></span>']
    return dict(subtitle="Is the AI trade healthy? The fundamentals behind it — demand, spending, funding and "
                         "profitability — not the share prices that result.",
                meta=meta, body=body,
                css=(HERE / "page.css").read_text(encoding="utf-8"),
                js=(HERE / "page.js").read_text(encoding="utf-8"))
