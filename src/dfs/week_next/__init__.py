"""The Week page `dfs week serve` opens (docs/WEEK_PAGE.md). The page before it is at `/old`.

`data` turns the week's saved files and the sheet read into one JSON payload (`GET /api/week`), `season` the
season's (`GET /api/season`), `page` is the HTML shell, and `static/` holds the stylesheet, the scripts, the
templates and the two fonts as plain files (no build step, nothing loaded from outside: all of it is written
into the page, under the server's Content-Security-Policy).
"""
