"""Low-9 / High-9 page, rendered inside the shared site shell (kit/shell.py).

Layout, top to bottom, all open on load:
    tiles -> P/E filter -> one-line performance headline -> ★ double-9 lists (low then high)
    -> LOW 9: fresh weekly + fresh daily -> HIGH 9: fresh weekly + fresh daily.
Only three things are folded: each side's "already extended" list, the full backtest
table, and the how-to-read note — each with its count or win rate on the summary line.

Extended setups older than EXT_MAX_WEEKLY weeks / EXT_MAX_DAILY days past their 9 are
dropped from the page as stale; the fold's summary reports how many were dropped.

Colour uses the site's shared tones and means one thing: pos (green) = low side,
expecting up; neg (red) = high side, expecting down; acc (violet) = daily+weekly
confluence. Solid badge = fresh 9, outline = extended.

Daily+weekly confluence ("double 9"): the same side signalling on BOTH timeframes.
A 1-2 bar discrepancy is allowed — one timeframe must have completed its 9, the other
must be at 7 or better. Tier "both" = both completed (the true double 9).

Optional P/E enrichment: if hit rows carry a "pe" field, a P/E column and interactive
sliders are rendered — low-9 tables keep value names (P/E <= threshold), high-9 tables
keep expensive names (P/E >= threshold). Names with no trailing earnings are always
shown and flagged.
"""
import html
from pathlib import Path

from kit import ui
from tools.backtests import data as bt_results

HERE = Path(__file__).resolve().parent
CSS = (HERE / "page.css").read_text(encoding="utf-8")
JS = (HERE / "page.js").read_text(encoding="utf-8")

CONF_NEAR = 7
CONF_H = [5, 10, 20, 60]
TONE = {"low": "pos", "high": "neg"}

# An "extended" setup is one whose 9 completed N bars ago and still hasn't reversed.
# Past these limits the signal is stale and is dropped from the page entirely
# (the count of what was dropped is still shown, so nothing disappears silently).
EXT_MAX_DAILY = 10    # trading days past the 9
EXT_MAX_WEEKLY = 4    # weeks past the 9

def prune_stale(rows, field):
    """Returns (kept, n_dropped) for an extended list."""
    lim = 9 + (EXT_MAX_WEEKLY if field.startswith("weekly") else EXT_MAX_DAILY)
    kept = [h for h in rows if h.get(field, 0) <= lim]
    return kept, len(rows) - len(kept)

# ---------- confluence ----------
def conf_tier(h, side):
    """'both' = daily and weekly both >= 9; 'near' = one >= 9, other 7-8; else None."""
    d, w = h.get(f"daily_{side}"), h.get(f"weekly_{side}")
    if not isinstance(d, int) or not isinstance(w, int):
        return None
    if d >= 9 and w >= 9:
        return "both"
    if min(d, w) >= CONF_NEAR and max(d, w) >= 9:
        return "near"
    return None

def conf_rows(C, side):
    """One row per confluent ticker. The same name appears in several buckets as
    separate copies and only the weekly-low copies carry a score — prefer those."""
    best = {}
    for rows in C.values():
        for r in rows:
            if not conf_tier(r, side):
                continue
            cur = best.get(r["sym"])
            if cur is None or (isinstance(r.get("score"), (int, float))
                               and not isinstance(cur.get("score"), (int, float))):
                best[r["sym"]] = r
    return list(best.values())

def _cnum(v):
    return f"9+{v - 9}" if v > 9 else str(v)

def conf_chip(h, side):
    t = conf_tier(h, side)
    if not t:
        return ""
    d, w = h[f"daily_{side}"], h[f"weekly_{side}"]
    title = (f"{side}-9 on both timeframes — daily {d}, weekly {w}"
             + (" (both completed)" if t == "both" else " (one within 1-2 bars)"))
    return (f'<span class="cchip{" solid" if t == "both" else ""}" title="{title}">'
            f'D{_cnum(d)}·W{_cnum(w)}</span>')

# ---------- table rows ----------
def count_label(field, v):
    unit = "w" if field.startswith("weekly") else "d"
    if v > 9:
        return f'9&thinsp;<span class="plus">+{v - 9}{unit}</span>'
    return str(v)

def _pe_cell(h):
    pe, fwd = h.get("pe"), h.get("fwd_pe")
    if isinstance(pe, (int, float)):
        return f'<td class="pe" data-has="1">{pe:g}</td>'
    hint = f'<span class="fwd">fwd {fwd:g}</span>' if isinstance(fwd, (int, float)) else ""
    return (f'<td class="pe" data-has="0"><span class="na" title="no trailing (TTM) earnings">n/a</span>'
            f'<span class="flag">no earnings</span>{hint}</td>')

def _sort_conf_first(rows, side, field):
    """Confluence first, then the model score where score.py supplied one,
    then raw setup count."""
    rank = {"both": 0, "near": 1, None: 2}
    return sorted(rows, key=lambda h: (rank[conf_tier(h, side)],
                                       -(h.get("score") or 0),
                                       -h.get(field, 0)))

def has_scores(rows):
    return any(isinstance(h.get("score"), (int, float)) for h in rows)

SCORE_TONE = {"high": "pos", "medium": "warn", "low": "mut"}

def _score_cell(h, scored):
    """0-100 model confidence from score.py (weekly low-9 rows only)."""
    if not scored:
        return ""
    s = h.get("score")
    if not isinstance(s, (int, float)):
        return '<td class="cf"><span class="dash">–</span></td>'
    t = SCORE_TONE.get((h.get("tier") or "").lower(), "mut")
    facts = ", ".join(h.get("factors") or [])
    title = f"model confidence {s}/100 ({h.get('tier') or '?'})" + (f" · {facts}" if facts else "")
    return f'<td class="cf"><span class="spill t-{t}" title="{html.escape(title)}">{s}</span></td>'

def _row_open(h, side):
    t = conf_tier(h, side)
    pe = h.get("pe")
    pe_attr = f"{pe:g}" if isinstance(pe, (int, float)) else ""
    noearn = "0" if isinstance(pe, (int, float)) else "1"
    rcls = f" {'conf2' if t == 'both' else 'conf'}" if t else ""
    return f'<tr class="row {side}{rcls}" data-pe="{pe_attr}" data-noearn="{noearn}">'

def _tail(rows, mx, cols=6):
    out = []
    if len(rows) > mx:
        out.append(f'<tr class="more"><td colspan="{cols}" class="empty">… +{len(rows)-mx} more</td></tr>')
    out.append(f'<tr class="emptyrow" style="display:none"><td colspan="{cols}" class="empty">'
               f'No names match the P/E filter</td></tr>')
    return out

def _cells(h):
    return (f'<td class="nm">{html.escape(h["name"])}</td>'
            f'<td class="sc">{html.escape(h["sector"])}</td>'
            f'<td class="pr">${h["price"]:,.2f}</td>'
            f'{_pe_cell(h)}')

def rows_html(rows, field, side, kind, mx=25):
    if not rows:
        return '<tr><td colspan="6" class="empty">None today</td></tr>'
    scored = has_scores(rows)
    cols = 7 if scored else 6
    rows = _sort_conf_first(rows, side, field)
    bcls = f"badge t-{TONE[side]}" + ("" if kind == "fresh" else " out")
    out = []
    for h in rows[:mx]:
        out.append(
            _row_open(h, side)
            + _score_cell(h, scored)
            + f'<td class="tk">{html.escape(h["sym"])}{conf_chip(h, side)}</td>'
            + _cells(h)
            + f'<td class="ct"><span class="{bcls}">{count_label(field, h[field])}</span></td></tr>')
    return "\n".join(out + _tail(rows, mx, cols))

def conf_rows_html(rows, side, mx=30):
    """Rows for the ★ double-9 list — badge carries both counts."""
    if not rows:
        return '<tr><td colspan="6" class="empty">None today</td></tr>'
    scored = has_scores(rows)
    cols = 7 if scored else 6
    rows = _sort_conf_first(rows, side, f"weekly_{side}")
    out = []
    for h in rows[:mx]:
        t = conf_tier(h, side)
        if not t:
            continue
        d, w = h[f"daily_{side}"], h[f"weekly_{side}"]
        # the ★ list is the headline: never let the P/E slider empty it
        out.append(
            _row_open(h, side).replace('<tr class="row', '<tr data-nofilter="1" class="row')
            + _score_cell(h, scored)
            + f'<td class="tk">{html.escape(h["sym"])}</td>'
            + _cells(h)
            + f'<td class="ct"><span class="badge t-acc{"" if t == "both" else " out"}">'
            f'D{_cnum(d)}·W{_cnum(w)}</span></td></tr>')
    return "\n".join(out + _tail(rows, mx, cols))

# ---------- blocks ----------
def section(title, sub, rows, field, side, kind, cnt=None):
    head = ui.panel_head(title, TONE[side], len(rows) if cnt is None else cnt, sub)
    return ui.panel(head, f'<table class="data">{rows_html(rows, field, side, kind)}</table>')

def conf_section(title, sub, rows, side):
    both = sum(1 for h in rows if conf_tier(h, side) == "both")
    n = f'{len(rows)}{f" · {both} true double 9" if both else ""}'
    head = ui.panel_head(title, TONE[side], n, sub, n_tone="acc")
    return ui.panel(head, f'<table class="data">{conf_rows_html(rows, side)}</table>', cls="hl")

# ---------- performance: verified numbers from the bt framework ----------
BT_ROWS = [("low", "Low 9 — did price go up? (measured as a buy)",
            [("double_low9", "★★ Double 9 — daily + weekly"), ("weekly_low9", "Weekly 9"), ("daily_low9", "Daily 9")]),
           ("high", "High 9 — did price go down? (measured as a short)",
            [("double_high9", "★★ Double 9 — daily + weekly"), ("weekly_high9", "Weekly 9"), ("daily_high9", "Daily 9")])]
BT_UNIVERSES = [("cap1b-now", "Over $1B"), ("liquid-top-n", "Top 1,000 liquid"), ("sp500-pit", "S&P 500")]

def _main_universe(study):
    have = {s["universe"] for s in study["studies"]}
    return "cap1b-now" if "cap1b-now" in have else "sp500-pit"

def _bt_stat(study, universe, name, h):
    for s in study["studies"]:
        if s["universe"] == universe and name in s["strategies"]:
            a = s["strategies"][name]["horizons"].get(str(h), {}).get("all")
            return a if a and a.get("n") else None
    return None

def bt_perf_table(study):
    """One table per universe (toggle), low then high, horizons as columns. Each cell: win
    rate, the random-entry rate beside it, and the edge's evidence class."""
    def cell(a):
        if not a:
            return '<td class="pv"><span class="dash">–</span></td>'
        lo, hi = a["edge_ci"]
        cls = "gp" if lo > 0 else ("gn" if hi < 0 else "gx")
        tip = (f'{a["n"]:,} signals on {a["n_dates"]:,} days · edge {100 * a["edge"]:+.1f} pts '
               f'(95% {100 * lo:+.1f} to {100 * hi:+.1f}) · average trade {100 * a["mean_net"]:+.2f}%')
        return (f'<td class="pv {cls}" title="{tip}">{100 * a["win_rate"]:.1f}%'
                f'<span class="pn">vs {100 * a["base_rate"]:.1f}% random · {100 * a["edge"]:+.1f}</span></td>')
    head = ('<tr><td class="pl"></td><td class="ph">1 week<br><i>5d</i></td><td class="ph">2 weeks<br><i>10d</i></td>'
            '<td class="ph">1 month<br><i>20d</i></td><td class="ph">3 months<br><i>60d</i></td></tr>')
    present = [(u, l) for u, l in BT_UNIVERSES if any(s["universe"] == u for s in study["studies"])]
    tables = []
    for k, (u, _) in enumerate(present):
        body = ""
        for side, title, rows in BT_ROWS:
            if not any(_bt_stat(study, u, n, 60) for n, _ in rows):
                continue
            tone = "pos" if side == "low" else "neg"
            body += f'<tr class="grp t-{tone}"><td class="pl" colspan="5">{ui.dot(tone)} {title}</td></tr>'
            for name, label in rows:
                body += (f'<tr class="{"vv" if name.startswith("double") else "base"}"><td class="pl">{label}</td>'
                         + "".join(cell(_bt_stat(study, u, name, h)) for h in CONF_H) + "</tr>")
        tables.append(f'<div class="bt-u" data-u="{u}"{"" if k == 0 else " hidden"}><div class="scroll-x">'
                      f'<table class="perf">{head}{body}</table></div></div>')
    seg = "".join(f'<button data-v="{u}" class="{"on" if k == 0 else ""}">{ui.esc(l)}</button>'
                  for k, (u, l) in enumerate(present))
    period = study["studies"][0]["period"]
    note = ('<div class="pnote">Win rate after the signal, next to the win rate of the same trade entered at random on '
            'the same stocks and days. <span class="k-gp">Green</span> = clear edge, <span class="k-gn">red</span> = '
            "clearly worse than random, grey = can't be told apart from chance (its 95% range crosses zero). Tested "
            f'{ui.esc(period[0][:4])}–{ui.esc(period[1][:4])} with the <code>bt</code> framework: point-in-time '
            'universes, entry at the next open, costs included. Hover a cell for detail; the '
            '<a href="backtests.html">Backtests</a> page has the full analysis.</div>')
    return (f'<div class="bt-seg"><div class="seg" id="bt-useg" role="group">{seg}</div></div>'
            + "".join(tables) + note)

def bt_parts(study, universe=None, h=60):
    universe = universe or _main_universe(study)
    parts = []
    for name, label in (("double_low9", "double 9"), ("daily_low9", "daily")):
        a = _bt_stat(study, universe, name, h)
        if a:
            parts.append(f'{label} {100 * a["win_rate"]:.1f}% vs {100 * a["base_rate"]:.1f}% random')
    return parts

def bt_headline(study):
    parts = bt_parts(study)
    if not parts:
        return '<b class="hl">Backtest</b>'
    where = "companies over $1B" if _main_universe(study) == "cap1b-now" else "S&amp;P 500"
    return (f'<b class="hl">Low 9 over 3 months</b> <span class="hl2">— ' + " · ".join(parts)
            + f" ({where}, 1990 → now)</span>")

def bt_high_caveat(study):
    a = _bt_stat(study, _main_universe(study), "daily_high9", 60)
    if not a:
        return ""
    return (f'<span class="caveat">as a short over 3 months: {100 * a["win_rate"]:.1f}% win vs '
            f'{100 * a["base_rate"]:.1f}% random</span>')

# ---------- fallback: the scanner's own quick 2-year estimate (unverified) ----------
def perf_table(P):
    """Merged backtest: confluence tiers + single-timeframe baselines, per side.

    Columns are trading-day horizons. Weekly-setup rows use the nearest weekly
    horizon (4w under 1 month, 12w under 3 months) and are blank at 1-2 weeks,
    which weekly bars simply don't resolve.
    """
    def cell(key):
        s = P.get(key)
        if not s:
            return '<td class="pv"><span class="dash">–</span></td>'
        wr = s["win_rate"]
        cls = "gp" if wr >= 55 else ("gn" if wr < 45 else "gm")
        med = f' · median {s["med_ret"]:+}%' if "med_ret" in s else ""
        return (f'<td class="pv {cls}" title="{s["n"]} past signals{med}">{wr}%'
                f'<span class="pn">{s["avg_ret"]:+}% avg · n={s["n"]:,}</span></td>')
    def drow(label, prefix, cls=""):
        return f'<tr class="{cls}"><td class="pl">{label}</td>' + "".join(cell(f"{prefix}_{h}") for h in CONF_H) + "</tr>"
    def wrow(label, prefix, cls=""):
        cells = ['<td class="pv"><span class="dash">–</span></td>'] * 2
        cells.append(cell(f"{prefix}_4"))
        cells.append(cell(f"{prefix}_12"))
        return f'<tr class="{cls}"><td class="pl">{label}</td>' + "".join(cells) + "</tr>"
    head = ('<tr><td class="pl"></td><td class="ph">1 week<br><i>5d</i></td><td class="ph">2 weeks<br><i>10d</i></td>'
            '<td class="ph">1 month<br><i>20d</i></td><td class="ph">3 months<br><i>60d</i></td></tr>')
    low = (f'<tr class="grp t-pos"><td class="pl" colspan="5">{ui.dot("pos")} Low 9 — did price go up?</td></tr>'
           + drow("★★ Double 9 — daily 9 + weekly 9", "conf_buy_both", "vv")
           + drow("★ 9 + near — other timeframe 7–8", "conf_buy_near", "vv")
           + wrow("Weekly 9 alone", "weekly_buy", "base")
           + drow("Daily 9 alone", "daily_buy", "base"))
    high = (f'<tr class="grp t-neg"><td class="pl" colspan="5">{ui.dot("neg")} High 9 — did price go down?</td></tr>'
            + drow("★★ Double 9 — daily 9 + weekly 9", "conf_sell_both", "vv")
            + drow("★ 9 + near — other timeframe 7–8", "conf_sell_near", "vv")
            + wrow("Weekly 9 alone", "weekly_sell", "base")
            + drow("Daily 9 alone", "daily_sell", "base"))
    note = ('<div class="pnote"><b>Quick 2-year estimate from the scanner — not verified.</b> Run '
            '<code>python -m bt study td9</code> for tested numbers. Win rate = how often price moved the expected '
            'way; the number under it is the raw average move. There is no random-entry comparison, so it overstates '
            'the edge in a rising market.</div>')
    return f'<div class="scroll-x"><table class="perf">{head}{low}{high}</table></div>{note}'

def perf_parts(P):
    """Every low-side 3-month baseline, not just the flattering one — on some
    universes weekly-9-alone beats the double 9."""
    b, w, d = P.get("conf_buy_both_60"), P.get("weekly_buy_12"), P.get("daily_buy_60")
    parts = []
    if b: parts.append(f'double 9: {b["win_rate"]}%')
    if w: parts.append(f'weekly alone: {w["win_rate"]}%')
    if d: parts.append(f'daily alone: {d["win_rate"]}%')
    return parts

def perf_headline(P):
    """One line that survives the fold."""
    parts = perf_parts(P)
    if not parts:
        return '<b class="hl">Backtest</b>'
    return (f'<b class="hl">Low 9 over 3 months</b> <span class="hl2">— '
            + " · ".join(parts) + " went up</span>")

def high_caveat(P):
    """Shown beside the high-9 heading — the side is fully visible, but the backtest
    result travels with it rather than being buried in the note."""
    s = P.get("conf_sell_both_60") or P.get("daily_sell_60")
    if s:
        return f'<span class="caveat">backtest: {s["win_rate"]}% at 3 months — weakest side</span>'
    return ""

# ---------- controls ----------
CONTROLS = """<div class="toolbar l9-filter">
<div class="cg">
  <div class="cl"><span class="dot t-pos"></span><span>Low 9 (bottoms) — keep value names, P/E ≤ <b id="lowv">25</b></span></div>
  <input type="range" id="lowr" min="0" max="80" step="1" value="25" aria-label="Low-9 maximum P/E">
</div>
<div class="cg">
  <div class="cl"><span class="dot t-neg"></span><span>High 9 (tops) — keep expensive names, P/E ≥ <b id="highv">40</b></span></div>
  <input type="range" id="highr" min="0" max="120" step="1" value="40" aria-label="High-9 minimum P/E">
</div>
<label class="tg"><input type="checkbox" id="showall"> Show all (ignore P/E)</label>
<span id="matchinfo" class="mi"></span>
</div>"""

# ---------- tool interface ----------
def summary(data):
    """Headline numbers for the Overview card and the sidebar badge."""
    C, P = data["cls"], data.get("perf", {})
    lc, hc = conf_rows(C, "low"), conf_rows(C, "high")
    n = lambda k: len(C.get(k, []))
    study = bt_results.latest_study()
    parts = bt_parts(study) if study else perf_parts(P)
    return dict(
        kpis=[("Low double 9", len(lc), "acc"),
              ("Weekly low 9", n("weekly_low_9"), "pos"),
              ("Daily low 9", n("daily_low_9"), "pos"),
              ("High double 9", len(hc), "neg")],
        note=ui.esc("Low 9 over 3 months — " + " · ".join(parts)) if parts else "",
        asof=data.get("asof"),
        foot=f'{data.get("scanned", 0):,} scanned',
        badge=(len(lc) + len(hc)) or None,
    )

def render(data):
    C = data["cls"]; P = data.get("perf", {})
    has_pe = any("pe" in r for rows in C.values() for r in rows)
    n = lambda k: len(C.get(k, []))
    low_conf, high_conf = conf_rows(C, "low"), conf_rows(C, "high")

    tiles = ui.tiles([
        ("★ Low double 9", len(low_conf), "acc", True),
        ("Fresh weekly low-9", n("weekly_low_9"), "pos"),
        ("Fresh daily low-9", n("daily_low_9"), "pos"),
        ("★ High double 9", len(high_conf), "neg"),
    ])

    # --- ★ double 9, both sides, at the very top ---
    hero = ""
    if low_conf or high_conf:
        hero = ui.section_label('<span class="star">★</span> Daily + weekly — the same 9 on both timeframes')
        if low_conf:
            hero += conf_section("Low 9 on daily <i>and</i> weekly",
                                 "strongest bottom confirmation — always shown, the P/E slider does not apply here",
                                 low_conf, "low")
        if high_conf:
            hero += conf_section("High 9 on daily <i>and</i> weekly",
                                 "strongest top confirmation — always shown, the P/E slider does not apply here",
                                 high_conf, "high")

    # --- fresh signals: open, both sides ---
    def side_block(side, wk_title, dy_title, wk_sub, dy_sub, ext_label):
        fresh = (section(wk_title, wk_sub, C.get(f"weekly_{side}_9", []), f"weekly_{side}", side, "fresh")
                 + section(dy_title, dy_sub, C.get(f"daily_{side}_9", []), f"daily_{side}", side, "fresh"))
        wk_ext, wk_drop = prune_stale(C.get(f"weekly_{side}_ext", []), f"weekly_{side}")
        dy_ext, dy_drop = prune_stale(C.get(f"daily_{side}_ext", []), f"daily_{side}")
        dropped = wk_drop + dy_drop
        stale = (f'<span class="stale">{dropped} dropped as stale</span>' if dropped else "")
        ext = ui.fold(
            f'{ui.dot(TONE[side])}{ext_label}{ui.count(len(wk_ext) + len(dy_ext), TONE[side])}{stale}'
            f'<small>the 9 completed and price kept going — hidden past '
            f'{EXT_MAX_WEEKLY}w / {EXT_MAX_DAILY}d</small>',
            section("Weekly extended", "badge shows weeks since the 9", wk_ext, f"weekly_{side}", side, "ext")
            + section("Daily extended", "badge shows days since the 9", dy_ext, f"daily_{side}", side, "ext"))
        return fresh + ext

    low_block = side_block("low",
                           "Fresh weekly low-9", "Fresh daily low-9",
                           "9 weekly closes below the close 4 weeks earlier",
                           "9 daily closes below the close 4 days earlier",
                           "Low 9 already extended")
    high_block = side_block("high",
                            "Fresh weekly high-9", "Fresh daily high-9",
                            "9 weekly closes above the close 4 weeks earlier",
                            "9 daily closes above the close 4 days earlier",
                            "High 9 already extended")

    study = bt_results.latest_study()
    if study:
        perf_fold = ui.fold(f'{ui.dot("acc")}{bt_headline(study)}'
                            f'<small>open for the tested numbers — both sides, all horizons</small>',
                            bt_perf_table(study), cls="perffold")
        caveat = bt_high_caveat(study)
    else:
        perf_fold = ui.fold(f'{ui.dot("acc")}{perf_headline(P)}'
                            f'<small>quick scanner estimate — not verified</small>',
                            perf_table(P), cls="perffold")
        caveat = high_caveat(P)

    any_scored = any(isinstance(r.get("score"), (int, float)) for rows in C.values() for r in rows)
    base = data.get("model_base_win")
    score_note = ("<b>Confidence score (weekly low-9 only):</b> the coloured 0–100 pill on the left of each row is the "
                  "model's estimate of the chance this name's price is higher 8 weeks out, learned from ~2y of history "
                  "(it rewards a deeper drop, bigger cap, calmer stock, stronger sector). "
                  '<span class="spill t-pos">≥78</span> high · <span class="spill t-warn">65–77</span> medium · '
                  '<span class="spill t-mut">&lt;65</span> low. '
                  + (f"Baseline for all weekly low-9s ≈ {base}%. " if base else "")
                  + "Hover a pill for the factors behind it. Rows without a score (daily-only signals) show "
                    "<span class='na'>–</span> — the model only scores weekly low-9s.<br><br>") if any_scored else ""
    pe_note = ("<b>P/E filter:</b> the sliders keep only reasonably-valued names in the low-9 lists and only "
               "richly-valued names in the high-9 lists. P/E is trailing (TTM). Names with no trailing earnings "
               "show <span class='na'>n/a</span> and are always displayed and flagged — never hidden. ") if has_pe else ""
    note_fold = ui.fold(
        f'{ui.dot("mut")}How to read this<small>definitions, badges, caveats</small>',
        f'<div class="note">{score_note}{pe_note}A <b>low 9</b> completes after 9 straight bars each closing <b>below</b> the '
        'close 4 bars earlier (TD Buy Setup) — downtrend exhaustion, a possible bottom. A <b>high 9</b> completes '
        'after 9 straight bars each closing <b>above</b> the close 4 bars earlier (TD Sell Setup) — uptrend '
        'exhaustion, a possible top. A count only starts after a price flip (DeMark’s rule) — the same definition '
        'the backtests use. Weekly counts include the current week as of today’s close, as a weekly chart shows '
        'it, so mid-week they can still change by Friday. Weekly signals are stronger and slower than daily.<br><br>'
        '<b>Colour:</b> <span class="k t-pos">green</span> = low side, expecting up · '
        '<span class="k t-neg">red</span> = high side, expecting down · '
        '<span class="k t-acc">violet</span> = the same 9 on both timeframes. A solid badge is a fresh 9; an outlined '
        'badge means the 9 completed N bars ago and price kept going (<b>9 +N</b>).<br><br>'
        '<b>★ Double 9:</b> the chip reads <b>D<i>daily</i>·W<i>weekly</i></b> (e.g. <span class="k t-acc">D9·W8</span>). '
        'A 1–2 bar discrepancy is allowed: one timeframe has completed its 9, the other is at 7 or better. '
        'Solid chip = both completed. These names are tinted violet and sorted to the top of every table.<br><br>'
        f'Scanned {data["scanned"]:,} names, {data["errors"]} fetch errors. '
        f'Approaching 7–8: low {n("daily_low_near")}d/{n("weekly_low_near")}w, '
        f'high {n("daily_high_near")}d/{n("weekly_high_near")}w.<br><br>'
        'Technical screen for research only — <b>not financial advice</b>. Signals fail often; do your own analysis.'
        '</div>')

    body = f"""<div class="l9">
{tiles}
{CONTROLS if has_pe else ""}
{perf_fold}
{hero}
{ui.section_label("Low 9 — potential bottoms (bounce up)", t="pos")}
{low_block}
{ui.section_label("High 9 — potential tops (reverse / drop)", caveat, t="neg")}
{high_block}
{note_fold}
</div>"""
    meta = [f'<span class="pill">{ui.dot("pos")}<span>Data as of {ui.time_tag(data.get("asof"), ago=True)}</span></span>',
            f'<span class="pill">{data["scanned"]:,} scanned · {html.escape(data.get("universe", ""))}</span>']
    return dict(
        subtitle="TD Sequential setups (九转序列) — 9 straight closes beyond the close 4 bars earlier, "
                 "daily and weekly. Backtested 1990 → now with the <code>bt</code> framework.",
        meta=meta, body=body, css=CSS, js=JS)
