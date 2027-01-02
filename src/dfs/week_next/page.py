"""The new page's HTML: an empty shell with the stylesheet, the fonts and the script written into it. The
script fetches `/api/week` and draws the rest."""

from __future__ import annotations

import base64
import html
from functools import cache
from pathlib import Path

from dfs.week_next import data

STATIC = Path(__file__).parent / "static"
# (family, file, weights, widths): variable fonts, Latin only, SIL Open Font License (the licences sit beside them)
FONTS = (
    ("Archivo", "archivo-latin.woff2", "400 900", "62% 125%"),
    ("Instrument Sans", "instrument-sans-latin.woff2", "400 700", "75% 100%"),
)

# one script, in this order: how things are drawn, the page and its panel, what opens in it, then the start
SCRIPTS = (
    "render.js",
    "move.js",
    "slate.js",
    "find.js",
    "page.js",
    "chat.js",
    "run.js",
    "build.js",
    "plan.js",
    "lock.js",
    "season.js",
    "places.js",
    "extras.js",
    "compare.js",
    "boot.js",
)
TEMPLATES = ("top", "build", "panel", "lock", "close", "more")  # static/view/*.html, drawn by render.js


@cache
def _font_css() -> str:
    faces = []
    for family, name, weight, stretch in FONTS:
        font = base64.b64encode((STATIC / "fonts" / name).read_bytes()).decode()
        faces.append(
            f"@font-face{{font-family:'{family}';font-weight:{weight};font-stretch:{stretch};font-display:block;"
            f"src:url(data:font/woff2;base64,{font}) format('woff2')}}"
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
    label = data.slate_label()
    name = f"Week {week}" + (f", {label}" if label else "")
    views = "".join(
        f'<template id="t-{name}">{(STATIC / "view" / f"{name}.html").read_text()}</template>\n'
        for name in TEMPLATES
    )
    script = "\n".join((STATIC / name).read_text() for name in SCRIPTS)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="referrer" content="no-referrer">
<meta name="dfs-token" content="{html.escape(token)}">
<meta name="dfs-readonly" content="{1 if read_only else 0}">
<link rel="icon" href="data:,">
<title>{name}</title>
<style>{_font_css()}{css}</style>
</head>
<body>
<div id="glow" aria-hidden="true"></div>
<div id="top"><header class="lane">
<h1>{name}</h1>
<nav id="days" aria-label="Week"></nav>
<button type="button" id="health" class="quiet" aria-controls="panel" aria-expanded="false"><i></i><span>Loading</span></button>
<button type="button" id="out" class="quiet" aria-controls="panel" aria-expanded="false">Who is out</button>
<button type="button" id="run-open" class="quiet" aria-controls="panel">Run</button>
<div id="find"><input type="text" id="q" placeholder="Find anything" aria-label="Find a player or a page" autocomplete="off"
 role="combobox" aria-expanded="false" aria-controls="hits" aria-autocomplete="list"><kbd aria-hidden="true">/</kbd>
<div id="hits" role="listbox" aria-label="Players and pages" hidden></div></div>
<button type="button" id="ask-open" class="quiet" aria-controls="panel">Ask Claude</button>
<a id="old" class="quiet" href="#">Old page</a>
</header>
<div id="job" role="status" hidden><b id="job-what"></b><span id="job-more"></span>
<button type="button" id="job-see" class="chip" aria-controls="panel">See output</button>
<button type="button" id="job-stop" class="chip">Stop</button>
<button type="button" id="job-shut" class="chip">Dismiss</button></div>
<div id="sub" class="lane" hidden></div></div>
<main id="main" class="lane"><p class="lead">Reading Week {week}.</p></main>
<aside id="panel" aria-label="Details" tabindex="-1" inert><button type="button" id="back" class="chip" hidden></button>
<button type="button" id="shut" aria-label="Close details">×</button>
<div id="body"></div></aside>
<div id="say" role="status" aria-live="polite"></div>
<div id="toast" role="status" aria-live="polite"></div>
{views}
<script nonce="{nonce}">(() => {{
'use strict';
{script}}})();</script>
</body>
</html>
"""
