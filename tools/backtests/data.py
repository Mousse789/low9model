"""Read the latest bt result files (data/bt/results/) for display. Never computes results —
it only selects and reshapes what `python -m bt ...` wrote."""
import json
from pathlib import Path

from kit.config import ROOT

RESULTS = ROOT / "data" / "bt" / "results"
SIGNAL_ORDER = ["double_low9", "weekly_low9", "daily_low9", "double_high9", "weekly_high9", "daily_high9"]
LABELS = {
    "double_low9": ("Double 9", "daily and weekly together"), "weekly_low9": ("Weekly 9", "weekly bars"),
    "daily_low9": ("Daily 9", "daily bars"), "double_high9": ("Double 9", "daily and weekly together"),
    "weekly_high9": ("Weekly 9", "weekly bars"), "daily_high9": ("Daily 9", "daily bars"),
}

def _files(tag):
    return sorted(RESULTS.glob(f"*-{tag}*.json"), reverse=True) if RESULTS.exists() else []

def _read(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)

def latest_study():
    """Newest full-history signal study (period starting 1990, no holdout), preferring one that
    covers both low-9 and high-9 and the most universes. Sub-period studies are analyses, not
    the headline."""
    for tag in ("td9-", "low9-"):
        best = None
        for p in _files(tag):
            d = _read(p)
            st = d.get("studies") or []
            if not st or any(s["period"][0] != "1990-01-01" or s.get("holdout_from") for s in st):
                continue
            if best is None or len(st) > len(best["studies"]):
                best, best_name = d, p.name
        if best:
            best["_file"] = best_name
            return best
    return None

def latest_sims():
    """Newest simulation per distinct setup (signal, universe, slots, hold, stop)."""
    seen, out = set(), []
    for p in _files("sim-"):
        d = _read(p)
        s = d["settings"]
        key = (s["signal"], d["universe"], s["slots"], s["hold"], s["stop"])
        if key not in seen:
            seen.add(key)
            d["_file"] = p.name
            out.append(d)
    return sorted(out, key=lambda d: (d["settings"]["signal"] != "daily", d["settings"]["stop"] != "none",
                                      d["settings"]["signal"]))

def latest_prereg(tag="prereg-double9-bear"):
    for p in _files(tag):
        d = _read(p)
        d["_file"] = p.name
        return d
    return None

def compact_signals(study):
    """{universe: {horizon: [row per signal]}} with only what the page draws."""
    out = {}
    for s in study["studies"]:
        u = out.setdefault(s["universe"], {})
        for name in SIGNAL_ORDER:
            st = s["strategies"].get(name)
            if not st:
                continue
            for h, block in st["horizons"].items():
                a = block["all"]
                if not a.get("n"):
                    continue
                u.setdefault(str(h), []).append({
                    "key": name, "label": LABELS[name][0], "sub": LABELS[name][1],
                    "direction": st.get("direction", "long"),
                    "n": a["n"], "dates": a["n_dates"], "win": a["win_rate"], "win_ci": a["win_rate_ci"],
                    "base": a["base_rate"], "edge": a["edge"], "edge_ci": a["edge_ci"],
                    "sd": a["edge_same_day"], "sd_ci": a["edge_same_day_ci"],
                    "net": a["mean_net"], "exc": a["mean_excess"],
                })
    return out
