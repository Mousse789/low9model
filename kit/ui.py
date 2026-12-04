"""Small HTML building blocks shared by every tool page.

Tones name what a colour means, not the colour itself, so every tool reads the same:
    pos  = bullish / up / good        neg  = bearish / down / bad
    acc  = highlight (the one thing to look at first)
    warn = caution                    mut  = de-emphasised
Pass a tone to any helper below; it becomes a `t-<tone>` class that sets --tone in CSS.
"""
import html

ICONS = {   # 24x24 stroke icons; a tool picks one by name in META["icon"]
    "grid":     '<rect x="3.5" y="3.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.5"/>'
                '<rect x="3.5" y="13.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="13.5" width="7" height="7" rx="1.5"/>',
    "pulse":    '<path d="M3 12h4l3-7 4 14 3-7h4"/>',
    "chart":    '<path d="M4 4v16h16"/><path d="M8 14l3.5-3.5 3 3L19 9"/>',
    "wallet":   '<rect x="3" y="6" width="18" height="14" rx="2.5"/><path d="M3 10h18"/><path d="M16 15h1.5"/>',
    "calendar": '<rect x="3.5" y="5" width="17" height="15.5" rx="2.5"/><path d="M3.5 10h17M8 3v4M16 3v4"/>',
    "globe":    '<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c2.8 3 2.8 14 0 17M12 3.5c-2.8 3-2.8 14 0 17"/>',
    "list":     '<path d="M9 6.5h11M9 12h11M9 17.5h11"/><circle cx="4.75" cy="6.5" r=".9"/><circle cx="4.75" cy="12" r=".9"/>'
                '<circle cx="4.75" cy="17.5" r=".9"/>',
    "scale":    '<path d="M12 4v16M6 20h12M5 8h14"/><path d="M5 8l-2.5 6a2.5 2.5 0 005 0zM19 8l-2.5 6a2.5 2.5 0 005 0z"/>',
    "theme":    '<circle cx="12" cy="12" r="8.5"/><path d="M12 3.5v17a8.5 8.5 0 000-17z" fill="currentColor" stroke="none"/>',
    "menu":     '<path d="M4 7h16M4 12h16M4 17h16"/>',
    "arrow":    '<path d="M5 12h14M13 6l6 6-6 6"/>',
}

def esc(s):
    return html.escape(str(s), quote=True)

def tone(t):
    return f" t-{t}" if t else ""

def icon(name, cls="ic"):
    return (f'<svg class="{cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" '
            f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{ICONS.get(name, ICONS["grid"])}</svg>')

def dot(t=""):
    return f'<span class="dot{tone(t)}"></span>'

def count(v, t=""):
    return f'<span class="count{tone(t)}">{v}</span>'

def time_tag(iso, fmt="datetime", ago=False):
    """A timestamp the page JS re-renders in the site timezone. The text inside is
    the no-JS fallback."""
    if not iso:
        return '<span class="muted">—</span>'
    fallback = esc(str(iso)[:16].replace("T", " "))
    return (f'<time data-ts="{esc(iso)}" data-fmt="{fmt}"{" data-ago" if ago else ""}>'
            f'{fallback}</time>')

def tiles(items):
    """items: (label, value, tone) or (label, value, tone, highlight)."""
    out = []
    for it in items:
        label, value, t = it[:3]
        hl = len(it) > 3 and it[3]
        v = f"{value:,}" if isinstance(value, int) else esc(value)
        txt = " txt" if isinstance(value, str) and not any(ch.isdigit() for ch in value) else ""
        out.append(f'<div class="tile{" hl" if hl else ""}{tone(t)}"><div class="v{txt}">{v}</div>'
                   f'<div class="l">{dot(t) if t else ""}{esc(label)}</div></div>')
    return f'<div class="tiles">{"".join(out)}</div>'

def section_label(text_html, aside_html="", t=""):
    aside = f'<span class="aside">{aside_html}</span>' if aside_html else ""
    return f'<h2 class="sl">{dot(t) if t else ""}<span class="ttl">{text_html}</span>{aside}</h2>'

def panel_head(title_html, t="", n=None, sub="", n_tone=None):
    """Panel header: tone dot, title, count chip (tinted n_tone, default t),
    right-aligned sub-caption."""
    chip = count(n, n_tone or t) if n is not None else ""
    return (f'{dot(t) if t else ""}<span class="ttl">{title_html}</span>{chip}'
            f'{f"<small>{sub}</small>" if sub else ""}')

def panel(head_html, body_html, cls=""):
    return (f'<section class="panel{" " + cls if cls else ""}"><div class="panel-h">{head_html}</div>'
            f'{body_html}</section>')

def fold(summary_html, body_html, cls=""):
    """Collapsed-by-default panel (native <details>)."""
    return (f'<details class="fold{" " + cls if cls else ""}"><summary>{summary_html}</summary>'
            f'<div class="fold-b">{body_html}</div></details>')

def empty_state(title, body_html):
    return f'<div class="empty-state">{icon("list")}<b>{esc(title)}</b><p>{body_html}</p></div>'
