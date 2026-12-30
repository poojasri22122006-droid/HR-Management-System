"""UI helpers: inline SVG icons (no icon-font or external request), currency and
small server-rendered SVG charts (so the strict CSP needs no chart JS)."""
from django import template
from django.conf import settings
from django.utils.html import escape
from django.utils.safestring import mark_safe

register = template.Library()

# Feather-style 24x24 stroke icons (MIT-licensed paths), by semantic name.
_ICONS = {
    "grid": "M3 3h7v7H3zM14 3h7v7h-7zM14 14h7v7h-7zM3 14h7v7H3z",
    "target": "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8",
    "flag": "M4 15s1-1 4-1 5 2 8 2 4-1 4-1V3s-1 1-4 1-5-2-8-2-4 1-4 1zM4 22V15",
    "users": "M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8M23 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75",
    "user": "M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2M12 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8",
    "building": "M3 21h18M5 21V7l8-4v18M19 21V11l-6-4M9 9v.01M9 12v.01M9 15v.01M9 18v.01",
    "clock": "M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zM12 6v6l4 2",
    "calendar": "M3 4h18v18H3zM3 10h18M8 2v4M16 2v4",
    "wallet": "M20 12V8H6a2 2 0 0 1 0-4h12v4M4 6v12a2 2 0 0 0 2 2h14v-4M18 12a2 2 0 0 0 0 4h4v-4z",
    "sun": "M12 17a5 5 0 1 0 0-10 5 5 0 0 0 0 10zM12 1v2M12 21v2M4.2 4.2l1.4 1.4M18.4 18.4l1.4 1.4M1 12h2M21 12h2M4.2 19.8l1.4-1.4M18.4 5.6l1.4-1.4",
    "list": "M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01",
    "chart": "M3 3v18h18M7 16l4-4 3 3 5-6",
    "shield": "M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z",
    "heart": "M19 14c1.49-1.46 3-3.21 3-5.5A5.5 5.5 0 0 0 16.5 3 5.5 5.5 0 0 0 12 5.5 5.5 5.5 0 0 0 7.5 3 5.5 5.5 0 0 0 2 8.5c0 2.29 1.51 4.04 3 5.5l7 7z",
    "map-pin": "M20 10c0 6-8 12-8 12s-8-6-8-12a8 8 0 0 1 16 0zM12 13a3 3 0 1 0 0-6 3 3 0 0 0 0 6z",
    "file-text": "M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8zM14 2v6h6M9 13h6M9 17h6",
    "settings": "M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-2.82 1.17V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06A1.65 1.65 0 0 0 4.6 15a1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06A1.65 1.65 0 0 0 9 4.6a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06A1.65 1.65 0 0 0 19.4 9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z",
    "bell": "M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9M13.73 21a2 2 0 0 1-3.46 0",
    "search": "M11 19a8 8 0 1 0 0-16 8 8 0 0 0 0 16zM21 21l-4.35-4.35",
    "file": "M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8zM14 2v6h6M16 13H8M16 17H8M10 9H8",
    "megaphone": "M3 11v2a1 1 0 0 0 1 1h2l5 4V7L6 11H4a1 1 0 0 0-1 1zM15 8a4 4 0 0 1 0 8M11 7l8-4v18l-8-4",
    "check-square": "M9 11l3 3L22 4M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11",
    "sitemap": "M3 3h6v4H3zM15 3h6v4h-6zM9 17h6v4H9zM6 7v4h12V7M12 11v6",
    "logout": "M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9",
    "plus": "M12 5v14M5 12h14",
    "download": "M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3",
    "check": "M20 6L9 17l-5-5",
    "x": "M18 6L6 18M6 6l12 12",
    "edit": "M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7M18.5 2.5a2.12 2.12 0 0 1 3 3L12 15l-4 1 1-4z",
    "trash": "M3 6h18M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2",
    "key": "M21 2l-2 2m-7.6 7.6a5 5 0 1 1-7-7 5 5 0 0 1 7 7zM15 7l3 3M12 10l6 6",
    "mail": "M4 4h16a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2zM22 6l-10 7L2 6",
    "clipboard": "M9 2h6a1 1 0 0 1 1 1v2H8V3a1 1 0 0 1 1-1zM8 4H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V6a2 2 0 0 0-2-2h-2",
    "moon": "M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z",
    "menu": "M3 12h18M3 6h18M3 18h18",
}


@register.simple_tag
def icon(name, size=18, cls=""):
    path = _ICONS.get(name, "")
    return mark_safe(  # nosec - constant SVG path data; cls is escaped
        f'<svg class="icon {escape(cls)}" width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" '
        f'stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" '
        f'aria-hidden="true"><path d="{path}"/></svg>')


@register.filter
def money(value):
    try:
        return f"{settings.CURRENCY_SYMBOL}{value:,.2f}"
    except (TypeError, ValueError):
        return value


@register.simple_tag
def bar_chart(series, height=180, unit=""):
    """Server-rendered SVG bar chart. series: list of (label, value)."""
    series = list(series)
    if not series:
        return mark_safe('<p class="muted">No data.</p>')  # nosec - static markup
    top = max((v for _, v in series), default=0) or 1
    n = len(series)
    gap, bw, pad = 18, 56, 30
    # Pad the canvas to a minimum slot count so a 2-bar chart keeps sane proportions
    # (the SVG viewBox is stretched to the card width, so few wide bars look oversized).
    slots = max(n, 5)
    width = slots * (bw + gap) + pad
    bars = []
    for i, (label, value) in enumerate(series):
        h = int((height - 40) * value / top)
        x = pad / 2 + i * (bw + gap)
        y = height - 24 - h
        bars.append(
            f'<rect x="{x:.0f}" y="{y:.0f}" width="{bw}" height="{h}" rx="6" class="svg-bar"/>'
            f'<text x="{x+bw/2:.0f}" y="{y-6:.0f}" class="svg-val">{value:g}{escape(unit)}</text>'
            f'<text x="{x+bw/2:.0f}" y="{height-6:.0f}" class="svg-lbl">{escape(label)}</text>')
    return mark_safe(  # nosec - numeric geometry; labels/values escaped above
        f'<svg class="svg-chart" viewBox="0 0 {width:.0f} {height}" role="img">{"".join(bars)}</svg>')


@register.simple_tag
def line_chart(series, height=200, unit=""):
    """Server-rendered SVG line chart. series: list of (label, value)."""
    series = list(series)
    if len(series) < 2:
        return bar_chart(series, height, unit)
    top = max((v for _, v in series), default=0) or 1
    width, pad = 560, 34
    step = (width - 2 * pad) / (len(series) - 1)
    pts = []
    for i, (_, v) in enumerate(series):
        x = pad + i * step
        y = height - 28 - (height - 48) * v / top
        pts.append((x, y))
    poly = " ".join(f"{x:.0f},{y:.0f}" for x, y in pts)
    area = f"{pad},{height-28} " + poly + f" {pad+(len(series)-1)*step:.0f},{height-28}"
    dots = "".join(f'<circle cx="{x:.0f}" cy="{y:.0f}" r="3.5" class="svg-dot"/>' for x, y in pts)
    labels = "".join(
        f'<text x="{pad+i*step:.0f}" y="{height-6:.0f}" class="svg-lbl">{escape(lbl)}</text>'
        for i, (lbl, _) in enumerate(series))
    return mark_safe(  # nosec - numeric geometry; labels escaped above
        f'<svg class="svg-chart" viewBox="0 0 {width} {height}" role="img">'
        f'<polygon points="{area}" class="svg-area"/>'
        f'<polyline points="{poly}" class="svg-line"/>{dots}{labels}</svg>')
