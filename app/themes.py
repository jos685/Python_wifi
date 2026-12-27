FRESH_VARS = {
    "paper": "#f6f7f2", "surface": "#ffffff", "ink": "#17251f", "muted": "#68766f",
    "line": "#e5eae4", "glow1": "rgba(31,129,82,.10)", "glow2": "rgba(214,224,191,.26)",
}

THEMES = {
    "fresh":    {"label": "Fresh",        "template": "themes/portal_fresh.html", "swatch": ["#f6f7f2", "#ffffff", "#17251f"]},
    "classic":  {"label": "Classic banner", "template": "themes/portal_classic.html",  "swatch": ["#f4f5f7", "#ffffff", "#1d2433"]},
    "midnight": {"label": "Midnight",     "template": "themes/portal_midnight.html", "swatch": ["#0b1220", "#131c2f", "#e8eef9"]},
    "sunset":   {"label": "Sunset",       "template": "themes/portal_sunset.html",   "swatch": ["#fff1e6", "#ec4899", "#3b1d12"]},
    "minimal":  {"label": "Minimal list", "template": "themes/portal_minimal.html",  "swatch": ["#ffffff", "#f3f4f6", "#111827"]},
}


def get_theme(key: str | None) -> dict:
    return THEMES.get(key or "", THEMES["fresh"])