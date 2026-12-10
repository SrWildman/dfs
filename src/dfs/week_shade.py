"""Colour in the Week page's player tables: two things only (expert review, item 17).

- **vs Price**: green above 0, red below.
- **Ownership** (CashOwn and GppOwn): orange from 20% up, never red.

No other number is coloured. Status (Q amber, OUT and D red), the pool squares and the day's one line keep
their own colours (`week_style`). The server's own tables set the classes themselves (`week_top.price_td`,
`week_top.own_class`); `JS` (`window.dfsShade`) does the same for the tables a script draws: the Explorer, the
charts' pick list. A column is known by its header (`KINDS`), so a table needs nothing else.
"""

from __future__ import annotations

import json

PRICE, OWN = "price", "own"
KINDS = {"vs Price": PRICE, "CashOwn": OWN, "GppOwn": OWN, "DU own": OWN, "GPP own": OWN}
OWN_HIGH = 0.20  # ownership reads orange from here

CSS = "td.own20{color:var(--warn)}td.up{color:var(--good)}td.down{color:var(--bad)}"

JS = r"""
(function () {
const KINDS = __KINDS__, HIGH = __HIGH__;
function headName(th) {
  if (th.dataset.key) return th.dataset.key;
  const c = th.cloneNode(true);
  for (const x of c.querySelectorAll('.tchip, .how, .chip, abbr + sup')) x.remove();
  return c.textContent.replace(/[▲▼]/g, '').trim();
}
function num(t) {
  t = String(t || '').trim().replace(/−/g, '-');
  if (!t || t === '-' || t === '–') return null;
  t = t.replace(/[$,%x\s]/g, '').replace(/^\+/, '');
  return /^-?\d*\.?\d+$/.test(t) ? parseFloat(t) : null;
}
function paint(table) {
  if (!table || table.closest('#drawer')) return;
  let cols = null;
  for (const tr of table.rows) {
    const cells = [...tr.cells];
    if (cells.length && cells.every((c) => c.tagName === 'TH')) {
      cols = cells.map((th) => KINDS[headName(th)] || '');
      if (!cols.some(Boolean)) cols = null;
      continue;
    }
    if (!cols || cells.length !== cols.length) continue;
    cells.forEach((td, i) => {
      if (!cols[i]) return;
      const text = td.textContent, x = num(text);
      if (cols[i] === 'price') { td.classList.toggle('up', x > 0); td.classList.toggle('down', x < 0); }
      else td.classList.toggle('own20', x != null && (text.includes('%') ? x / 100 : x) >= HIGH);
    });
  }
}
function all(root) {
  for (const t of (root || document).querySelectorAll('table')) { try { paint(t); } catch (e) {} }
}
window.dfsShade = {table: paint, all, num};
document.addEventListener('DOMContentLoaded', () => all());
})();
""".replace("__KINDS__", json.dumps(KINDS)).replace("__HIGH__", repr(OWN_HIGH))
