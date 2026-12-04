"""Render the site: an Overview page plus one page per registered tool.

Each tool's latest data is read from data/<slug>.json. A tool with no data yet, or
one whose renderer fails, gets an explanatory placeholder page instead of breaking
the rest of the site.
"""
import json, traceback
from datetime import datetime, timezone

from . import shell, ui
from .config import DATA_DIR, SITE_DIR, SITE_NAME
from .registry import TOOLS

def _load(tool):
    """A tool may provide load(); otherwise its data is data/<slug>.json."""
    if hasattr(tool, "load"):
        return tool.load()
    path = DATA_DIR / f'{tool.META["slug"]}.json'
    if not path.exists():
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)

def _safe(fn, *args, what=""):
    try:
        return fn(*args), None
    except Exception:
        traceback.print_exc()
        return None, f"{what} failed — see the build log."

def _run_hint(slug):
    return f"Run <code>python desk.py run {ui.esc(slug)}</code> to fetch it, then reload."

def _tool_page(tool, data, summ, nav_html):
    m = tool.META
    if data is None:
        body, err = ui.empty_state("No data yet", _run_hint(m["slug"])), None
        r = {}
    else:
        r, err = _safe(tool.render, data, what=f'{m["name"]} render')
        r = r or {}
        body = r.get("body") or ui.empty_state("This page could not be rendered", ui.esc(err or ""))
    meta = "".join(r.get("meta") or [])
    if summ and summ.get("asof") and not meta:
        meta = f'<span class="pill">{ui.dot("pos")}<span>Data as of {ui.time_tag(summ["asof"], ago=True)}</span></span>'
    return shell.page(nav_html=nav_html, title=m["name"], crumb=m.get("group", ""),
                      subtitle=r.get("subtitle") or ui.esc(m.get("blurb", "")), meta=meta,
                      body=body, css=r.get("css", ""), js=r.get("js", ""))

def _card(tool, summ, data):
    m = tool.META
    head = (f'<div class="tcard-h"><span class="tic">{ui.icon(m.get("icon", "grid"))}</span>'
            f'<b>{ui.esc(m["name"])}</b>{ui.icon("arrow", "ic go")}</div>'
            f'<p>{ui.esc(m.get("blurb", ""))}</p>')
    if data is None or summ is None:
        hint = _run_hint(m["slug"]) if data is None else "Summary unavailable — open the tool for details."
        return (f'<a class="tcard nodata" href="{m["slug"]}.html">{head}'
                f'<div class="tcard-f">{ui.dot("mut")}<span>{hint}</span></div></a>')
    kpis = "".join(
        f'<div class="kpi"><div class="v{" txt" if isinstance(v, str) and not any(c.isdigit() for c in v) else ""}">'
        f'{f"{v:,}" if isinstance(v, int) else ui.esc(v)}</div>'
        f'<div class="l">{ui.dot(t) if t else ""}{ui.esc(l)}</div></div>'
        for l, v, t in summ.get("kpis", []))
    note = f'<div class="note">{summ["note"]}</div>' if summ.get("note") else ""
    foot = (f'<div class="tcard-f">{ui.dot("pos")}<span>Data as of {ui.time_tag(summ.get("asof"), ago=True)}'
            f'{" · " + ui.esc(summ["foot"]) if summ.get("foot") else ""}</span></div>')
    return f'<a class="tcard" href="{m["slug"]}.html">{head}<div class="kpis">{kpis}</div>{note}{foot}</a>'

def _overview(entries, nav_html):
    groups = {}
    for tool, data, summ in entries:
        groups.setdefault(tool.META.get("group", "Tools"), []).append(_card(tool, summ, data))
    body = "".join(f'{ui.section_label(ui.esc(g))}<div class="cards">{"".join(cards)}</div>'
                   for g, cards in groups.items())
    n = len(entries)
    return shell.page(nav_html=nav_html, title="Overview",
                      subtitle=f"{n} tool{'s' if n != 1 else ''} · the latest from each, at a glance",
                      body=body)

def standalone(tool, home):
    """One tool's page as a single file, to host next to pages this site didn't build (e.g.
    the server's Low-9 dashboard). The sidebar lists only this tool, plus `home`:
    (href, label, icon)."""
    data = _load(tool)
    summ = _safe(tool.summary, data, what=f'{tool.META["name"]} summary')[0] if data is not None else None
    built = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return _tool_page(tool, data, summ, shell.nav([(tool.META, summ)], tool.META["slug"], built, home=home))

def build(out_dir=SITE_DIR):
    out_dir.mkdir(parents=True, exist_ok=True)
    built = datetime.now(timezone.utc).isoformat(timespec="seconds")
    entries = []
    for tool in TOOLS:
        data = _load(tool)
        summ = _safe(tool.summary, data, what=f'{tool.META["name"]} summary')[0] if data is not None else None
        entries.append((tool, data, summ))
    nav_meta = [(t.META, s) for t, _, s in entries]

    def write(name, doc):
        (out_dir / name).write_text(doc, encoding="utf-8")
        print(f"  wrote {out_dir / name}  ({len(doc):,} bytes)")

    print(f"Building {SITE_NAME} -> {out_dir}")
    write("index.html", _overview(entries, shell.nav(nav_meta, "index", built)))
    for tool, data, summ in entries:
        slug = tool.META["slug"]
        write(f"{slug}.html", _tool_page(tool, data, summ, shell.nav(nav_meta, slug, built)))
    return out_dir / "index.html"
