// -- two or three players side by side, in the one panel: "rattler vs winston" in Find opens it. The better number of each
// line is bright. Salary and ownership are never better or worse, so neither side of those is
const COMPARE = [ // what, its number, how it is written, and which way is better (1 more, -1 less, 0 neither)
  ['Value', (x) => x.v, sg, 1], ['Flex value', (x) => fv(x), sg, 1], ['Points', (x) => x.c, one, 1], ['Salary', (x) => x.s, money, 0], ['Floor', (x) => x.f, one, 1], ['Ceiling', (x) => x.ce, one, 1],
  ['Boom', (x) => x.i[0], pc, 1], ['Bust', (x) => x.i[1], pc, -1], ['Cash own', (x) => x.own, pc, 0], ['GPP own', (x) => x.g, pc, 0], ['Matchup', (x) => x.i[6], soft, -1],
  ['Team points', tot, one, 1], ['Snaps', (x) => x.i[2], pc, 1], ['Carries', (x) => x.i[4], one, 1], ['Targets', (x) => x.i[3], one, 1]
];

// "$800 cheaper and projected 2.1 points more": the trade between the first two, as a fact
function tradeOf(a, b) {
  const [x, y] = a.c >= b.c ? [a, b] : [b, a], d = y.s - x.s, by = (x.c - y.c).toFixed(1);
  const cost = d > 0 ? `costs ${money(d)} less` : d < 0 ? `costs ${money(-d)} more` : 'costs the same';
  return +by ? `${sn(x)} is projected for ${by} more points and ${cost}.` : `Both are projected for ${x.c.toFixed(1)} points, and ${sn(x)} ${cost}.`;
}

PANELS.compare = (at) => {
  const l = at.ids.map((id) => BY['p' + id]).filter(Boolean), ps = new Set(l.map((x) => x.p)), n = l.length;
  if (n < 2) return h('div', { cls: 'sheet' }, h('h2', null, 'Nothing to compare'), h('p', null, 'The last sync no longer has both of them. Press / and type two names.'));
  const flex = ps.size > 1 && l.every((x) => FX.includes(x.p)), ends = l.every((x) => !['RB', 'WR', 'TE'].includes(x.p));
  const lines = COMPARE.filter(([t, f]) => (t === 'Value' ? !flex : t === 'Flex value' ? flex : t === 'Carries' || t === 'Targets' ? !ends : true) && l.some((x) => has(f(x))));
  const top = (x) => {
    const k0 = markOf(x);
    return h('div', { cls: 'vs-who', style: `--tw: ${tint(x.t, 0.42)}` },
      h('button', { type: 'button', cls: 'nml', 'aria-label': 'Open ' + x.n, on: { click: () => open({ kind: 'player', id: x.id }) } }, sn(x)),
      h('small', null, `${x.p} ${x.t}`, x.q ? h('em', { cls: x.q === 'Q' ? 't-warn' : 't-down' }, ' ' + (STATUS[x.q] || x.q)) : null),
      S.week.sheet.closed ? null : h('span', { cls: 'two' }, [['C', 'cash'], ['G', 'GPP']].map(([k, t]) => h('button', { type: 'button', cls: 'cg mini', 'aria-pressed': String(k0 === k),
        'aria-label': `${x.n}${k0 === k ? ', take out of ' : ', add to '}${t} pool`, on: { click: () => setPool([[x, k0 === k ? '' : k]]) } }, k))));
  };
  const why = (x) => (D.why[x.id] || NOBODY).w || [];
  return h('div', { cls: 'sheet vs' },
    h('div', null, h('h2', null, n === 2 ? 'Head to head' : 'Side by side'), h('span', { cls: 'sub' }, n === 2 ? tradeOf(...l) : 'The best number of each line is bright.')),
    h('div', { cls: 'vs-grid', style: `--n: ${n}` }, h('span'), l.map(top),
      lines.flatMap(([t, f, say, way]) => {
        const v = l.map(f), known = v.filter(has), best = way && known.length > 1 && new Set(known.map((z) => say(z))).size > 1 ? (way > 0 ? Math.max(...known) : Math.min(...known)) : null;
        return [h('span', { cls: 'vs-t' }, t), ...v.map((z) => h('span', { cls: best !== null && z === best ? 'vs-v win' : 'vs-v' }, has(z) ? say(z) : '\u2013'))];
      })),
    l.map((x) => h('section', null, h('h3', null, sn(x)), why(x).length
      ? h('ul', null, why(x).slice(0, 4).map(([c, t]) => h('li', { cls: { u: 't-up', d: 't-down', q: 't-warn' }[c] || '' }, h('span', null, t)))) : h('p', null, 'No news on him or his role this week.'))));
};

// the players on each side of a "vs", the first where a name fits more than one; null unless it is a comparison
function versus(text) {
  const sides = plain(text).replace(/^(compare|who is better|whos better|who should i (?:play|start)|should i (?:play|start))\b/, '').split(/\b(?:vs|versus|v|or|and|against)\b/).map((z) => gist(z.trim())).filter((z) => z.length);
  if (sides.length < 2 || sides.length > 3) return null;
  const place = (t) => posOf(t) || Object.keys(S.week.cities).some((c) => c.toLowerCase() === t || cityWords(c).includes(t)); // "dal vs phi" is a game
  if (sides.some((z) => z.every(place))) return null;
  const l = sides.map((z) => people(z, false)[0]);
  return l.every(Boolean) && new Set(l.map((p) => p.id)).size === l.length ? l : null;
}
