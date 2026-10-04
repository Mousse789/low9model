"""Independent re-implementation of a full bt study, for the accuracy audit.

Written separately from bt.bars / bt.signals / bt.universe / bt.study / bt.ensemble and
importing none of them: it reads the raw snapshot files itself, parses them, builds the
S&P 500 membership intervals, counts TD setups, computes RSI and SMA, applies the trade
rule and aggregates outcomes per date. The only shared input is the list of series the
validator excluded (check.json) — that decision is audited separately.

Agreement with bt on every (strategy, horizon, date) cell, over the whole universe, is
evidence the production pipeline computes what its specification says.
"""
import csv, gzip, hashlib, io, json
from datetime import date, datetime, timezone
from pathlib import Path

COST = 5 / 1e4
HORIZONS = (5, 10, 20, 60)
MAX_GAP = 5
STALE = 10
START = date(1990, 1, 1).toordinal()
DATA_START = date(1989, 1, 3).toordinal()
REUSE_DAYS = 31

def _day(ts, off):
    return datetime.fromtimestamp(ts + off, tz=timezone.utc).date().toordinal()

def read_series(snap_dir, sym, manifest):
    """-> dict(d, o, c, div{index: amount}) following the documented parsing rules."""
    meta = manifest["symbols"][sym]
    raw = gzip.decompress((snap_dir / "raw" / f"{sym}.json.gz").read_bytes())
    if hashlib.sha256(raw).hexdigest() != meta["sha256"]:
        raise ValueError(f"{sym}: hash mismatch")
    r = json.loads(raw)["chart"]["result"][0]
    off = r["meta"].get("gmtoffset", -18000)
    q = r["indicators"]["quote"][0]
    keep = {}
    for k, t in enumerate(r.get("timestamp") or []):
        o, h, l, c = q["open"][k], q["high"][k], q["low"][k], q["close"][k]
        if o is None or h is None or l is None or c is None or o <= 0 or h <= 0 or l <= 0 or c <= 0:
            continue
        keep[_day(t, off)] = (o, c, q["volume"][k] or 0)  # a later duplicate replaces an earlier one
    period = (r["meta"].get("currentTradingPeriod") or {}).get("regular") or {}
    if keep and period.get("end") and meta.get("fetched"):
        last = max(keep)
        if last == _day(period["end"], off) and datetime.fromisoformat(meta["fetched"]).timestamp() < period["end"]:
            del keep[last]
    days = sorted(keep)
    s = {"d": days, "o": [keep[x][0] for x in days], "c": [keep[x][1] for x in days],
         "v": [float(keep[x][2]) for x in days], "div": {}}
    for ev in sorted((r.get("events") or {}).get("dividends", {}).values(), key=lambda e: e["date"]):
        dd = _day(ev["date"], off)
        j = next((k for k, x in enumerate(days) if x >= dd), len(days))
        if 0 < j < len(days):
            s["div"][j] = s["div"].get(j, 0.0) + float(ev["amount"])
    return s

def membership(snap_dir):
    """{ticker: [(start, end)]} from the point-in-time CSV; first-row members start at -inf."""
    rows = []
    with open(snap_dir / "universe" / "sp500_history.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            rows.append((date.fromisoformat(r["date"]).toordinal(), {t.strip() for t in r["tickers"].split(",") if t.strip()}))
    rows.sort(key=lambda x: x[0])
    first_day = rows[0][0]
    spans, opened, prev = {}, {}, set()
    for k, (d, ts) in enumerate(rows):
        for t in ts:
            if t not in prev:
                opened[t] = d if k else float("-inf")
        for t in prev:
            if t not in ts:
                spans.setdefault(t, []).append((opened.pop(t), d))
        prev = ts
    for t, s in opened.items():
        spans.setdefault(t, []).append((s, float("inf")))
    return spans, first_day

def td_counts(closes, buy=True):
    out, cnt = [], 0
    for i, x in enumerate(closes):
        if i < 5:
            out.append(0); cnt = 0; continue
        cond = x < closes[i - 4] if buy else x > closes[i - 4]
        if not cond:
            cnt = 0
        elif cnt > 0:
            cnt += 1
        else:
            prev_cond = closes[i - 1] > closes[i - 5] if buy else closes[i - 1] < closes[i - 5]
            cnt = 1 if prev_cond else 0
        out.append(cnt)
    return out

def weekly_provisional(days, closes, week_ends):
    """Weekly TD buy count as of each bar: completed weeks are the closes on calendar
    week-end bars; the current bar's close stands in for the unfinished week."""
    W, Wc, out = [], [], []
    for d, x in zip(days, closes):
        if len(W) >= 5 and x < W[-4]:
            cnt = Wc[-1] + 1 if Wc[-1] > 0 else (1 if W[-1] > W[-5] else 0)
        else:
            cnt = 0
        out.append(cnt)
        if d in week_ends:
            W.append(x); Wc.append(cnt)
    return out

def rsi_values(closes, n):
    out = [None] * len(closes)
    ag = al = None
    g_sum = l_sum = 0.0
    for i in range(1, len(closes)):
        ch = closes[i] - closes[i - 1]
        g, l = max(ch, 0.0), max(-ch, 0.0)
        if i <= n:
            g_sum += g; l_sum += l
            if i == n:
                ag, al = g_sum / n, l_sum / n
        else:
            ag = (ag * (n - 1) + g) / n
            al = (al * (n - 1) + l) / n
        if ag is not None:
            out[i] = 50.0 if ag == 0 and al == 0 else 100.0 if al == 0 else 100 - 100 / (1 + ag / al)
    return out

def sma_values(closes, n):
    out, run = [None] * len(closes), 0.0
    for i, x in enumerate(closes):
        run += x
        if i >= n:
            run -= closes[i - n]
        if i >= n - 1:
            out[i] = run / n
    return out

def rising(flags):
    out, was = [], False
    for f in flags:
        out.append(f and not was)
        was = f
    return out

def reproduce(snap_dir, excluded, progress=None):
    """Study of daily_low9, double_low9 and rsi2_below10_uptrend on the S&P 500, 1990 → end."""
    snap_dir = Path(snap_dir)
    manifest = json.loads((snap_dir / "manifest.json").read_text(encoding="utf-8"))
    cal = read_series(snap_dir, "^GSPC", manifest)["d"]
    cal_idx = {d: i for i, d in enumerate(cal)}
    week_ends = {cal[i] for i in range(len(cal) - 1)
                 if date.fromordinal(cal[i + 1]).isocalendar()[:2] != date.fromordinal(cal[i]).isocalendar()[:2]}
    if date.fromordinal(cal[-1]).weekday() == 4:
        week_ends.add(cal[-1])
    stale = cal[-1 - STALE]
    end = cal[-1]
    spans, first_day = membership(snap_dir)
    names = ("daily_low9", "double_low9", "rsi2_below10_uptrend")
    sig = {n: {h: {} for h in HORIZONS} for n in names}
    base = {h: {} for h in HORIZONS}

    def add(table, d, net):
        g = table.get(d)
        if g is None:
            g = table[d] = [0, 0, 0.0]
        g[0] += 1; g[1] += net > 0; g[2] += net

    tickers = sorted(spans)
    for k, sym in enumerate(tickers, 1):
        if manifest["symbols"].get(sym, {}).get("status") != "ok" or sym in excluded:
            continue
        s = read_series(snap_dir, sym, manifest)
        d, o, c = s["d"], s["o"], s["c"]
        n = len(d)
        if not n:
            continue
        # membership with the reused-ticker rule
        kept = [(a, b) for a, b in spans[sym] if d[0] <= max(a, first_day, DATA_START) + REUSE_DAYS]
        member = [any(a <= x < b for a, b in kept) for x in d]
        daily = td_counts(c)
        weekly = weekly_provisional(d, c, week_ends)
        rsi2 = rsi_values(c, 2)
        sma200 = sma_values(c, 200)
        fires = {
            "daily_low9": [x == 9 for x in daily],
            "double_low9": rising([daily[i] >= 9 and weekly[i] >= 9 for i in range(n)]),
            "rsi2_below10_uptrend": rising([rsi2[i] is not None and rsi2[i] < 10 and sma200[i] is not None
                                            and c[i] > sma200[i] for i in range(n)]),
        }
        cum, run = [], 0.0
        for i in range(n):
            run += s["div"].get(i, 0.0); cum.append(run)
        ended = d[-1] < stale
        for i in range(n):
            if not member[i] or d[i] < START or d[i] > end:
                continue
            e = i + 1
            if e >= n or d[i] not in cal_idx or d[e] not in cal_idx or cal_idx[d[e]] - cal_idx[d[i]] > MAX_GAP:
                continue
            for h in HORIZONS:
                x = i + h
                if x >= n:
                    if not ended:
                        continue
                    x = n - 1
                net = (c[x] * (1 - COST) + cum[x] - cum[e]) / (o[e] * (1 + COST)) - 1
                add(base[h], d[i], net)
                for nm in names:
                    if fires[nm][i]:
                        add(sig[nm][h], d[i], net)
        if progress and k % 200 == 0:
            progress(k, len(tickers))
    return sig, base

def liquid_ranking(snap_dir, symbols, months, n=1000, lookback=63):
    """Independent top-n by trailing average dollar volume, ranked on each listed month's last
    trading day (per symbol: its last bar in that month) and applied to the next month.
    months: [(year, month)] of the month the ranking APPLIES to. -> {(y, m): set(symbols)}"""
    manifest = json.loads((Path(snap_dir) / "manifest.json").read_text(encoding="utf-8"))
    want = {}
    for y, m in months:
        py, pm = (y, m - 1) if m > 1 else (y - 1, 12)
        want[(py, pm)] = (y, m)
    scores = {k: [] for k in months}
    for sym in symbols:
        s = read_series(Path(snap_dir), sym, manifest)
        d, c, v = s["d"], s["c"], s["v"]
        last_in_month = {}
        for i, x in enumerate(d):
            dt = date.fromordinal(x)
            last_in_month[(dt.year, dt.month)] = i
        for ym, target in want.items():
            i = last_in_month.get(ym)
            if i is None or i + 1 < lookback:
                continue
            dv = sum(c[j] * v[j] for j in range(i - lookback + 1, i + 1)) / lookback
            scores[target].append((dv, sym))
    return {k: {s for _, s in sorted(v, reverse=True)[:n]} for k, v in scores.items()}

def compare(bt_groups, repro_groups):
    """-> (cells compared, list of mismatch descriptions) for one {day: [n, w, s, ...]} table."""
    problems = []
    days = set(bt_groups) | set(repro_groups)
    for d in sorted(days):
        a, b = bt_groups.get(d), repro_groups.get(d)
        if a is None or b is None:
            problems.append(f"{date.fromordinal(d)}: present only in {'repro' if a is None else 'bt'}")
        elif a[0] != b[0] or a[1] != b[1] or abs(a[2] - b[2]) > 1e-9 * max(1, a[0]):
            problems.append(f"{date.fromordinal(d)}: bt {a[:3]} vs repro {b}")
    return len(days), problems
