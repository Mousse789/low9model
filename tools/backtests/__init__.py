"""Backtests — results from the bt framework (bt/), shown on the site.

Nothing is computed here: the page reads the newest result files that
`python -m bt study|sim|prereg` wrote to data/bt/results/.
"""
import html, json
from pathlib import Path

from kit import ui
from . import data as D

META = dict(
    slug="backtests",
    name="Backtests",
    group="Research",
    icon="chart",
    blurb="Every signal tested 1990 → today: point-in-time universes, compared with random entry, verified.",
)

HERE = Path(__file__).resolve().parent
UNIVERSE_LABEL = {"cap1b-now": "Over $1B", "sp500-pit": "S&P 500", "liquid-top-n": "Top 1,000 liquid",
                  "liquid-ranks-1001-2000": "Ranks 1,001–2,000"}
REGIME_LABEL = {"sma200": "Below 200-day avg", "sma100": "Below 100-day avg",
                "sma250": "Below 250-day avg", "dd10": "10% off 1-year high"}

def load():
    study = D.latest_study()
    if not study:
        return None
    return {"study": study, "sims": D.latest_sims(), "prereg": D.latest_prereg(),
            "rsi": D.latest_prereg("prereg-rsi-ensembles")}

def _row(study, universe, name, h):
    for s in study["studies"]:
        if s["universe"] == universe and name in s["strategies"]:
            return s["strategies"][name]["horizons"].get(str(h), {}).get("all")
    return None

def _main_universe(study):
    """The universe headline numbers come from: over-$1B when the study has it."""
    have = {s["universe"] for s in study["studies"]}
    return "cap1b-now" if "cap1b-now" in have else "sp500-pit"

MAIN_NOTE = {"cap1b-now": "companies over $1B today", "sp500-pit": "S&P 500, point-in-time"}

def _pts(x):
    return "–" if x is None else f"{100 * x:+.1f}"

def summary(data):
    st, pr = data["study"], data["prereg"]
    u = _main_universe(st)
    dbl, day = _row(st, u, "double_low9", 60), _row(st, u, "daily_low9", 60)
    kpis = [("Double 9 · 60-day edge", f"{_pts(dbl and dbl['edge'])} pts", "acc"),
            ("Daily low-9 · 60-day edge", f"{_pts(day and day['edge'])} pts", "")]
    if pr:
        kpis.append(("Bear-market rule", "supported" if pr["verdict"] == "SUPPORTED" else "not supported",
                     "pos" if pr["verdict"] == "SUPPORTED" else "neg"))
    return dict(kpis=kpis, asof=st["created"], foot=f"snapshot {st['snapshot']}",
                note=f"Edge = win rate minus random entry on the same stocks and days ({MAIN_NOTE[u]}).")

def _seg(key, target, options, current):
    btns = "".join(f'<button data-v="{v}" class="{"on" if v == current else ""}" '
                   f'aria-pressed="{"true" if v == current else "false"}">{ui.esc(l)}</button>' for v, l in options)
    return f'<div class="seg" data-key="{key}" data-target="{target}" role="group">{btns}</div>'

def _prereg_block(pr):
    if not pr:
        return ("", None)
    ok = pr["verdict"] == "SUPPORTED"
    crit = "".join(
        f'<tr><td>{k}</td><td><span class="badge t-{"pos" if c["pass"] else "neg"}">{"pass" if c["pass"] else "fail"}</span></td>'
        f'<td>{ui.esc(c["detail"])}</td></tr>' for k, c in pr["checks"].items())
    rows = {}
    for key, run in pr["runs"].items():
        out = []
        for reg in ("sma200", "sma100", "sma250", "dd10"):
            for side in ("bear", "bull"):
                s = run["strategies"]["double_low9"]["horizons"]["20"]["regimes"][reg][side]
                if s.get("n"):
                    out.append({"label": REGIME_LABEL[reg], "side": "Bear market" if side == "bear" else "Bull market",
                                "n": s["n"], "sd": s["edge_same_day"], "ci": s["edge_same_day_ci"]})
        rows[key] = out
    seg = _seg("u", "prereg", [("E1", "Unseen: ranks 1,001–2,000"), ("sp500", "S&P 500"), ("top1000", "Top 1,000")], "E1")
    reg_name = pr["registration"]
    body = f"""{ui.section_label('Pre-registered test — does the double 9 only work in bear markets?')}
<section class="panel">
  <div class="verdict"><span class="badge t-{'pos' if ok else 'neg'}">{'SUPPORTED' if ok else 'NOT SUPPORTED'}</span>
    <p>Rule, data and pass criteria were written down and committed before this test ran
    (<code>bt/preregistered/{ui.esc(reg_name)}</code>). Primary measure: 20-day same-day edge.</p></div>
  <table class="data crit">{crit}</table>
  <div class="crit-key">E1 = unseen stocks (liquidity ranks 1,001–2,000) · sp500 = S&amp;P 500 point-in-time ·
  top1000 = top 1,000 liquid · numbers are percentage points, 95% range in brackets</div>
</section>
<div class="controls"><span class="lbl">Universe</span>{seg}</div>
<section class="panel"><div class="panel-h"><span class="ttl">Double 9, 20-day same-day edge by market regime</span>
  <small>dot = estimate · line = 95% range · hover for detail</small></div>
  <div class="forest" id="bk-prereg"></div></section>
<p class="explain"><b>Same-day edge</b> compares each signal with every other eligible stock bought on the same
day, so it doesn't count the general rebound after a selloff as skill. The <b>unseen</b> universe
(liquidity ranks 1,001–2,000) was never examined before the test.</p>"""
    return body, {"rows": rows}

RSI_SHORT = {
    "rsi14_below30": ("RSI(14) below 30", "R1 · Wilder's classic", "RSI alone"),
    "rsi2_below10": ("RSI(2) below 10", "R2 · Connors", "RSI alone"),
    "rsi2_below10_uptrend": ("RSI(2) below 10, uptrend", "R3 · Connors with 200-day filter", "RSI alone"),
    "low9_rsi2": ("Low-9 + RSI(2)", "E1 · RSI(2) < 10 within 3 bars", "Low-9 ensembles"),
    "low9_uptrend": ("Low-9 in an uptrend", "E2 · close above 200-day average", "Low-9 ensembles"),
    "low9_rsi2_uptrend": ("Low-9 + RSI(2), uptrend", "E3 · both filters", "Low-9 ensembles"),
    "double9_rsi14": ("Double 9 + RSI(14)", "E4 · RSI(14) < 30", "Low-9 ensembles"),
    "daily_low9": ("Daily low-9", "no filter", "Baselines"),
    "double_low9": ("Double 9", "no filter", "Baselines"),
}
VERDICT_TONE = {"CONFIRMED AND IMPROVES THE LOW-9": "pos", "CONFIRMED": "pos",
                "ADVANCED BUT NOT CONFIRMED": "warn", "NOT ADVANCED": "neg"}

def _rsi_block(pr):
    if not pr:
        return "", None
    runs = pr["runs"]

    def stat(run, name, h="10"):
        return runs[run]["strategies"][name]["horizons"][h]["all"]

    def cell(run, name):
        s = stat(run, name)
        if not s.get("n"):
            return "no signals"
        lo, hi = s["edge_same_day_ci"]
        return f"{100 * s['edge_same_day']:+.1f} <span class=\"muted\">[{100 * lo:+.1f}, {100 * hi:+.1f}]</span>"

    rows = []
    for name, verdict in pr["verdicts"].items():
        label, sub_, _ = RSI_SHORT.get(name, (name, "", ""))
        rows.append(f'<tr><td><b>{ui.esc(label)}</b><small>{ui.esc(sub_)}</small></td>'
                    f'<td class="num">{cell("sp500/dev", name)}</td><td class="num">{cell("sp500/holdout", name)}</td>'
                    f'<td><span class="badge t-{VERDICT_TONE.get(verdict, "mut")}">{ui.esc(verdict.lower())}</span></td></tr>')
    chart = {}
    for period, run in (("dev", "sp500/dev"), ("holdout", "sp500/holdout")):
        out = []
        for name in list(pr["verdicts"]) + ["daily_low9", "double_low9"]:
            s = stat(run, name)
            if not s.get("n"):
                continue
            label, sub_, group = RSI_SHORT.get(name, (name, "", ""))
            out.append({"label": label, "sub": sub_, "group": group, "n": s["n"], "dates": s["n_dates"],
                        "win": s["win_rate"], "base": s["base_rate"], "sd": s["edge_same_day"],
                        "ci": s["edge_same_day_ci"], "level": s.get("level", 0.95)})
        chart[period] = out
    seg = _seg("p", "rsi", [("holdout", "Holdout 2013–2026 · 99%"), ("dev", "Development 1990–2012 · 95%")], "holdout")
    body = f"""{ui.section_label('Pre-registered test — do RSI rules, or RSI added to the low-9, beat random entry?')}
<section class="panel">
  <div class="verdict"><p>Seven candidates from the literature, fixed before any RSI result was seen
  (<code>bt/preregistered/{ui.esc(pr["registration"])}</code>). A candidate advances on 1990–2012 data and must confirm
  on 2013–2026, which was evaluated once, with a stricter 99% range. Measure: 10-day same-day edge, S&amp;P 500.</p></div>
  <div class="scroll-x"><table class="data rsi-verdicts">
  <tr><th>Candidate</th><th class="num">Development (95%)</th><th class="num">Holdout (99%)</th><th>Verdict</th></tr>
  {"".join(rows)}</table></div>
</section>
<div class="controls"><span class="lbl">Period</span>{seg}</div>
<section class="panel"><div class="panel-h"><span class="ttl">10-day same-day edge, percentage points</span>
  <small>dot = estimate · line = range · hover for detail</small></div>
  <div class="forest" id="bk-rsi"></div></section>
<p class="explain">Same-day edge compares each signal with the other S&amp;P 500 stocks bought on the same days.
The baselines show the low-9 without any filter, so you can see whether adding RSI or a trend filter moved it.</p>"""
    return body, chart

def _sims_block(sims):
    if not sims:
        return ""
    sig = {"daily": "Daily low-9", "weekly": "Weekly low-9", "double": "Double 9"}
    rng = lambda vals, f: (f(min(vals)) if min(vals) == max(vals) else f"{f(min(vals))} to {f(max(vals))}")
    p1 = lambda x: f"{100 * x:.1f}%"
    rows, bench = [], None
    for d in sims:
        s, runs = d["settings"], d["runs"]
        setup = (f'{sig[s["signal"]]}, hold {s["hold"]} days'
                 + (", stop below setup low" if s["stop"] == "setup_low" else "")
                 + f'<small>{s["slots"]} slots · {UNIVERSE_LABEL.get(d["universe"], d["universe"])} · '
                   f'{len(runs)} runs</small>')
        rows.append(f'<tr><td>{setup}</td><td class="num">{runs[0]["trades"]:,}</td>'
                    f'<td class="num">{rng([r["win_rate"] for r in runs], p1)}</td>'
                    f'<td class="num">{rng([r["cagr"] for r in runs], p1)}</td>'
                    f'<td class="num">{rng([r["max_drawdown"] for r in runs], p1)}</td></tr>')
        bench = bench or runs[0].get("bench")
    if bench:
        rows.append(f'<tr class="bench"><td>S&amp;P 500 buy-and-hold, dividends reinvested</td><td class="num">–</td>'
                    f'<td class="num">–</td><td class="num">{p1(bench["cagr"])}</td><td class="num">{p1(bench["max_drawdown"])}</td></tr>')
    return f"""{ui.section_label('Trading it — portfolio simulations')}
<section class="panel"><div class="scroll-x"><table class="data sims">
<tr><th>Setup</th><th class="num">Trades</th><th class="num">Win rate</th><th class="num">Annual return</th><th class="num">Max drawdown</th></tr>
{''.join(rows)}</table></div></section>
<p class="explain">$100k, equal-sized slots, 5 bps cost per side, 1990 → today. Ranges span re-runs that differ
only in which stocks are picked when more stocks signal than there are free slots. A capped portfolio
catches the first signals of a selloff and is full by the bottom, where most double 9s cluster —
which is why it earns far less than the per-signal edge above suggests.</p>"""

def _data_block(study):
    sp = next((s for s in study["studies"] if s["universe"] == "sp500-pit"), None)
    cov = sp["coverage_by_year"] if sp else {}
    years = sorted(cov)
    bars = "".join(f'<i style="height:{max(2, 100 * cov[y]):.0f}%" title="{y}: {100 * cov[y]:.0f}% of members have data"></i>'
                   for y in years)
    facts = []
    if sp:
        facts = [(f'{len(sp["symbols_excluded"]):,}', "series excluded as untrustworthy"),
                 (f'{len(sp.get("ticker_mismatch_symbols", [])):,}', "reused tickers dropped"),
                 (f'{sp["symbols_no_data"]:,}', "past members with no data (delisted)"),
                 (f'{sp["cost_bps_per_side"]:g} bps', "cost per side")]
    facts_html = "".join(f"<div><b>{v}</b><span>{l}</span></div>" for v, l in facts)
    first, last = (years[0], years[-1]) if years else ("", "")
    note = ui.fold(f'{ui.dot("mut")}Assumptions and how to reproduce<small>trade rule, data, commands</small>', f"""
<div class="note"><b>Trade rule.</b> A signal is known at a day's close. Entry is the next day's open; exit is the close
a fixed number of trading days later. Returns include dividends and costs. Shorts (high-9) sell at the open, buy back at
the close and pay dividends. <b>Win</b> = return above zero. <b>Random entry</b> = the same trade on every eligible
stock-day; <b>same-day</b> = the same trade on the other eligible stocks that day. Ranges are 95% bootstrap intervals
that resample whole dates, so a day with hundreds of signals counts as one unit of evidence.<br><br>
<b>Data.</b> Free Yahoo daily prices, stored unmodified and fingerprinted. Delisted stocks are mostly missing, so early
S&amp;P 500 years cover only part of the index (chart above) and the liquid universes are survivors only — this flatters
buy-the-dip signals. 1990–1995 S&amp;P membership is approximated by the 1996 list.<br><br>
<b>Reproduce.</b> <code>python -m bt test</code> · <code>python -m bt study td9 --universe both</code> ·
<code>python -m bt sim low9 --signal daily</code> · <code>python -m bt prereg double9-bear</code>.
Results: <code>data/bt/results/{ui.esc(study["_file"])}</code> · snapshot {ui.esc(study["snapshot"])}
({ui.esc(study["snapshot_fingerprint"])}) · code {ui.esc(str(study["code"].get("git_commit")))}
{"(uncommitted changes)" if study["code"].get("bt_dirty") else ""}.</div>""")
    return f"""{ui.section_label('Data quality and coverage')}
<section class="panel"><div class="panel-h"><span class="ttl">S&amp;P 500 members with usable price data, by year</span>
  <small>the rest are delisted names free data doesn't have</small></div>
  <div class="cov">{bars}</div><div class="cov-axis"><span>{first}</span><span>{last}</span></div>
  <div class="facts">{facts_html}</div></section>
{note}"""

def render(data):
    st = data["study"]
    signals = D.compact_signals(st)
    universes = [u for u in ("cap1b-now", "sp500-pit", "liquid-top-n") if u in signals]
    pre_html, pre_data = _prereg_block(data["prereg"])
    rsi_html, rsi_data = _rsi_block(data.get("rsi"))
    payload = {"signals": signals, "defaultH": "20", "defaultU": universes[0] if universes else None,
               "prereg": pre_data, "rsi": rsi_data}
    hseg = _seg("h", "signals", [("5", "5 days"), ("10", "10 days"), ("20", "20 days"), ("60", "60 days")], "20")
    useg = _seg("u", "signals", [(u, UNIVERSE_LABEL[u]) for u in universes], universes[0] if universes else "")
    mseg = _seg("m", "signals", [("edge", "vs random entry"), ("sd", "vs same day")], "edge")
    mu = _main_universe(st)
    dbl = _row(st, mu, "double_low9", 60)
    day = _row(st, mu, "daily_low9", 60)
    tiles = ui.tiles([
        ("Double 9 · 60-day edge", f"{_pts(dbl and dbl['edge'])} pts", "acc", True),
        ("Daily low-9 · 60-day edge", f"{_pts(day and day['edge'])} pts", "mut"),
        (f"Signals measured · {UNIVERSE_LABEL[mu]}", f"{sum(r['n'] for r in signals.get(mu, {}).get('60', [])):,}", ""),
        ("Bear-market rule", ("supported" if data["prereg"]["verdict"] == "SUPPORTED" else "not supported")
         if data["prereg"] else "not run", ("pos" if data["prereg"] and data["prereg"]["verdict"] == "SUPPORTED" else "neg")
         if data["prereg"] else "mut"),
    ])
    bk_json = json.dumps(payload, separators=(",", ":")).replace("</", "<\\/")   # safe inside <script>
    body = f"""<div class="bk">
{tiles}
{ui.section_label('Do TD 9 signals beat random entry?')}
<div class="controls"><span class="lbl">Hold</span>{hseg}<span class="lbl">Universe</span>{useg}<span class="lbl">Compare</span>{mseg}</div>
<section class="panel"><div class="panel-h"><span class="ttl">Edge in win rate, percentage points</span>
  <small>dot = estimate · line = 95% range · hover for detail</small></div>
  <div class="forest" id="bk-signals"></div></section>
<p class="explain"><b>Edge</b> is the signal's win rate minus the win rate of the same trade entered at random —
same universe, same days available, same costs. A line that crosses zero means the data can't tell the signal apart
from chance. Low-9s are measured as buys, high-9s as shorts (a win is a falling price).</p>
{pre_html}
{rsi_html}
{_sims_block(data["sims"])}
{_data_block(st)}
<div id="bk-tip" role="tooltip"></div>
</div>
<script>window.BK = {bk_json};</script>"""
    meta = [f'<span class="pill">{ui.dot("pos")}<span>Results from {ui.time_tag(st["created"], ago=True)}</span></span>',
            f'<span class="pill">snapshot {html.escape(st["snapshot"])} · {html.escape(st["snapshot_fingerprint"][:8])}</span>']
    return dict(subtitle="TD 9 signals tested from 1990 to today with the <code>bt</code> framework — point-in-time "
                         "universes, compared with random entry, every number traceable to its data and code.",
                meta=meta, body=body,
                css=(HERE / "page.css").read_text(encoding="utf-8"),
                js=(HERE / "page.js").read_text(encoding="utf-8"))
