"""The Week page's redesign, built beside the page it will replace (`docs/planning/WEEK_PAGE_V3_BUILD.md`).

`dfs week serve` answers it at `/next`; the page at `/` stays the default until the last step. `data` turns
the week's saved files and the sheet read into one JSON payload (`GET /api/week`), `page` is the HTML shell,
and `static/` holds the stylesheet, the script and the two fonts as plain files (no build step, nothing
loaded from outside: all of it is written into the page, under the server's Content-Security-Policy).
"""
