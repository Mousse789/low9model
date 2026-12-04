"""The shell every page shares: sidebar navigation, page header, footer, theme.

Pages are fully self-contained (CSS and JS inlined) so any single file still works
when opened directly, emailed, or hosted on GitHub Pages; links between pages are
relative, so the site/ folder works from disk as well as from a web server.
"""
from .config import SITE_NAME, TIMEZONE, ASSETS
from .ui import esc, icon

BASE_CSS = (ASSETS / "base.css").read_text(encoding="utf-8")
BASE_JS = (ASSETS / "base.js").read_text(encoding="utf-8")

FAVICON = ("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E"
           "%3Crect width='24' height='24' rx='6' fill='%230b0b0b'/%3E%3Cpath d='M6 15l3.5-3.5 3 3L18 9' "
           "fill='none' stroke='white' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'/%3E%3C/svg%3E")

def _link(href, ic, label, on, badge=None):
    b = f'<span class="nb">{badge}</span>' if badge else ""
    cur = ' aria-current="page"' if on else ""
    return (f'<a class="nav-l{" on" if on else ""}" href="{href}"{cur}>{icon(ic)}'
            f'<span class="nt">{esc(label)}</span>{b}</a>')

def nav(entries, active, built_iso, home=("index.html", "Overview", "grid")):
    """entries: [(META, summary-or-None)] in registry order. Groups appear in the
    order their first tool does. `home` is the first link and the brand's target:
    (href, label, icon)."""
    groups = {}
    for meta, summ in entries:
        groups.setdefault(meta.get("group", "Tools"), []).append((meta, summ))
    home_href, home_label, home_icon = home
    links = [_link(home_href, home_icon, home_label, active == "index")]
    for g, items in groups.items():
        links.append(f'<div class="nav-g">{esc(g)}</div>')
        for meta, summ in items:
            links.append(_link(f'{meta["slug"]}.html', meta.get("icon", "grid"), meta["name"],
                               active == meta["slug"], (summ or {}).get("badge")))
    return f"""<aside class="nav" id="nav">
<div class="nav-top">
  <a class="brand" href="{esc(home_href)}"><span class="mark">{icon("chart")}</span>{esc(SITE_NAME)}</a>
  <button class="icon-btn menu-btn" id="menu-btn" aria-label="Menu" aria-expanded="false" aria-controls="nav-links">{icon("menu")}</button>
</div>
<nav class="nav-links" id="nav-links">{"".join(links)}</nav>
<div class="nav-foot">
  <button class="ghost-btn" id="theme-btn">{icon("theme")}<span>Theme</span></button>
  <div class="built">Built <time data-ts="{esc(built_iso)}" data-fmt="datetime">{esc(built_iso[:16].replace("T", " "))}</time></div>
</div>
</aside>"""

def page(*, nav_html, title, body, crumb="", subtitle="", meta="", css="", js=""):
    crumb_html = f'<div class="crumb">{esc(crumb)}</div>' if crumb else ""
    sub_html = f'<p>{subtitle}</p>' if subtitle else ""
    meta_html = f'<div class="meta">{meta}</div>' if meta else ""
    tool_js = f"<script>{js}</script>" if js else ""
    return f"""<!DOCTYPE html>
<html lang="en" data-tz="{TIMEZONE}"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)} · {esc(SITE_NAME)}</title>
<link rel="icon" href="{FAVICON}">
<script>try{{var t=localStorage.getItem("theme");if(t)document.documentElement.dataset.theme=t}}catch(e){{}}</script>
<style>{BASE_CSS}
{css}</style></head>
<body><div class="app">
{nav_html}
<main class="main"><div class="main-in">
<header class="ph">{crumb_html}<h1>{esc(title)}</h1>{sub_html}{meta_html}</header>
{body}
<footer class="foot">{esc(SITE_NAME)} · personal research tools · not financial advice</footer>
</div></main>
</div>
<script>{BASE_JS}</script>{tool_js}
</body></html>"""
