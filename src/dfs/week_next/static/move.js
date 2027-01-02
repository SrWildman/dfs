// -- motion. Only what is on screen moves, and only by `transform` and `opacity`, which the browser hands to the
// graphics chip: moving `left`, `width` or `height` makes it lay the page out again on every frame, for every row.
// The templates always hold where things END UP. `travel` runs after a draw and plays each piece from where it was.
const calm = matchMedia('(prefers-reduced-motion: reduce)'), EASE = 'cubic-bezier(.22,.8,.2,1)';
const at0 = (el) => { const m = new DOMMatrixReadOnly(getComputedStyle(el).transform); return [m.e, m.a]; };
const playing = new Map(); // element -> [its animation, how far it is from its place and how stretched]

// from [left, width] to [left, width], stretching from its left end. `from` is where it RESTED before, measured from the
// same place as `to`; one still on its way starts from as far off that as it had got
function stretch(el, from, to, ms = 280, more = {}) {
  const was = playing.get(el);
  let [l, w] = from;
  if (was) { const [dx, sx] = was[1]; l += dx; w *= sx; was[0].cancel(); playing.delete(el); }
  const dx = l - to[0], sx = to[1] > 0 ? w / to[1] : 1;
  if (Math.abs(dx) < 0.5 && Math.abs(sx - 1) < 0.01) return;
  const mid = more.mid || '', o = { transformOrigin: 'left center' };
  const a = el.animate([{ ...o, transform: `translateX(${dx}px) ${mid} scaleX(${sx})` }, { ...o, transform: `translateX(0px) ${mid} scaleX(1)` }], { duration: ms, easing: EASE });
  playing.set(el, [a, [dx, sx]]);
  a.onfinish = () => { if (playing.get(el)?.[0] === a) playing.delete(el); };
}
const slide = (el, dx, ms) => stretch(el, [dx, 1], [0, 1], ms);
const appear = (el, ms = 180) => el.animate([{ opacity: 0 }, { opacity: 1 }], { duration: ms, easing: 'ease-out' });

// where anything still moving has got to, read before the draw changes what it is moving to
function pause() { for (const [el, p] of playing) { if (el.isConnected) p[1] = at0(el); else playing.delete(el); } }

// a copy of everything that is about to lose its place, exactly as it is on screen now, fades out over the new layout: nothing
// blinks away, and nobody is redrawn in a layout he is not part of
function fade(ids, box) {
  const els = calm.matches ? [] : ids.map((id) => $(id)).filter((e) => e && e.offsetParent);
  if (!els.length) return;
  const at = els[0].offsetParent.getBoundingClientRect(), b = box.getBoundingClientRect();
  const all = h('div', { style: `position:absolute;left:${at.left - b.left + 16}px;top:${at.top - b.top}px;width:${at.width}px;height:${at.height}px` }, els.map((e) => {
    const c = e.cloneNode(true), now = getComputedStyle(e);
    for (const z of [c, ...c.querySelectorAll('[id]')]) z.removeAttribute('id');
    c.className = c.className.replace(/\bm-\w+/, '');
    Object.assign(c.style, { opacity: now.opacity, transform: now.transform, translate: now.translate });
    return c;
  }));
  const layer = h('div', { cls: 'ghosts', 'aria-hidden': 'true', inert: '' }, all);
  box.append(layer);
  layer.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 130, fill: 'forwards' }).onfinish = () => layer.remove();
}

const parts = new WeakMap(); // a row's or a heading's own pieces
function piecesOf(el) {
  let p = parts.get(el);
  if (!p || !p.every((x) => x.isConnected)) { p = [...el.querySelectorAll('[data-mv]')]; parts.set(el, p); }
  return Object.fromEntries(p.map((x) => [x.dataset.mv, x]));
}

let went = null; // the last draw's rows and headings
function travel(v) {
  const was = went, now = { view: v.view, rows: {}, cards: {} };
  for (const w of v.rows || []) if (w.mv) now.rows[w.id.slice(2)] = w;
  for (const c of v.cards || []) if (c.mv) now.cards[c.id] = c;
  went = now;
  if (!was || calm.matches) return;
  const same = was.view === now.view;
  for (const k in now.rows) {
    const w = now.rows[k], o = was.rows[k];
    if (!o || !w.seen || (w.mode !== 'go' && w.mode !== 'fly')) continue;
    const el = $(w.id), p = el && piecesOf(el);
    if (!p || !p.bar) continue;
    const ms = w.mode === 'fly' ? (w.dot ? 220 : 380) : 280, off = o.mv.mx - w.mv.mx, mid = { mid: 'translateY(-50%)' };
    const two = w.mv.b2[1] > 0, had = o.mv.b2[1] > 0, end = o.mv.b[0] + o.mv.b[1] + off;
    // a bar in two parts grows out of the end of the whole one, and folds back into it, with no gap between them
    stretch(p.bar, [o.mv.b[0] + off, o.mv.b[1] + (had && !two ? o.mv.b2[1] : 0)], w.mv.b, ms, mid);
    if (two) stretch(p.bar2, had ? [o.mv.b2[0] + off, o.mv.b2[1]] : [end, 0], w.mv.b2, ms, mid);
    if (w.mode === 'fly' || !p.nums) continue;
    if (same) slide(p.nums, o.mv.nx - w.mv.nx); else appear(p.nums);
  }
  for (const k in now.cards) {
    const c = now.cards[k], o = was.cards[k], el = o && c.seen && $(c.id), p = el && piecesOf(el);
    if (!p) continue;
    if (p.cols) { if (same) slide(p.cols, o.mv.nx - c.mv.nx); else appear(p.cols); }
    const line = $('ln-' + k), card = $('cd-' + k);
    if (card && o.mv.w > c.mv.w) stretch(card, [0, o.mv.w], [0, c.mv.w]); // only its background, and only as it narrows, so the numbers never slide off it
    if (line) slide(line, o.mv.lx - c.mv.lx);
  }
}

// run `change`, then let these elements glide sideways from where they were to where it put them. One that was hidden
// has no place to come from, so it fades in; the highlights behind the tabs change size with their tabs, at once
function glide(list, change) {
  pause();
  const els = [...document.querySelectorAll(list)], from = els.map((e) => (e.offsetWidth ? e.getBoundingClientRect().left : null)), top = $('top');
  top.classList.add('still'); change(); void top.offsetWidth; top.classList.remove('still');
  if (calm.matches) return;
  els.forEach((e, i) => { if (from[i] === null) { if (e.offsetWidth) appear(e); return; } const dx = from[i] - e.getBoundingClientRect().left; if (e.offsetWidth && Math.abs(dx) > 1) slide(e, dx, 260); });
}
