"""The new page's HTML: an empty shell with the stylesheet, the fonts and the script written into it. The
script fetches `/api/week` and draws the rest."""

from __future__ import annotations

import base64
import html
from functools import cache
from pathlib import Path

STATIC = Path(__file__).parent / "static"
# (family, file, weights, widths): variable fonts, Latin only, SIL Open Font License (the licences sit beside them)
FONTS = (
    ("Archivo", "archivo-latin.woff2", "400 900", "62% 125%"),
    ("Instrument Sans", "instrument-sans-latin.woff2", "400 700", "75% 100%"),
)


@cache
def _font_css() -> str:
    faces = []
    for family, name, weight, stretch in FONTS:
        data = base64.b64encode((STATIC / "fonts" / name).read_bytes()).decode()
        faces.append(
            f"@font-face{{font-family:'{family}';font-weight:{weight};font-stretch:{stretch};font-display:block;"
            f"src:url(data:font/woff2;base64,{data}) format('woff2')}}"
        )
    return "".join(faces)


def policy(nonce: str) -> str:
    """The same policy as the current page, plus the fonts written into this one."""
    return (
        f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'unsafe-inline'; font-src data:; "
        "connect-src 'self'; img-src data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    )


def render(*, week: int, token: str, nonce: str, read_only: bool) -> str:
    css = (STATIC / "page.css").read_text()
    script = (STATIC / "page.js").read_text()
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="referrer" content="no-referrer">
<meta name="dfs-token" content="{html.escape(token)}">
<meta name="dfs-readonly" content="{1 if read_only else 0}">
<link rel="icon" href="data:,">
<title>Week {week}</title>
<style>{_font_css()}{css}</style>
</head>
<body>
<div id="glow" aria-hidden="true"></div>
<div id="top"><header class="lane">
<h1>Week {week}</h1>
<nav id="days" aria-label="Week"></nav>
<button type="button" id="health" class="quiet" aria-controls="panel"><i></i><span>Loading</span></button>
<button type="button" id="out" class="quiet" aria-controls="panel">Who is out</button>
<div id="find"><input type="text" id="q" placeholder="Find a player" aria-label="Find a player" autocomplete="off"
 role="combobox" aria-expanded="false" aria-controls="hits" aria-autocomplete="list"><kbd aria-hidden="true">/</kbd>
<div id="hits" role="listbox" aria-label="Players" hidden></div></div>
<a id="old" class="quiet" href="#">Current page</a>
</header></div>
<main id="main" class="lane"></main>
<aside id="panel" aria-label="Details" inert><button type="button" id="shut" aria-label="Close details">×</button>
<div id="body"></div></aside>
<div id="say" role="status" aria-live="polite"></div>
<script nonce="{nonce}">{script}</script>
</body>
</html>
"""
