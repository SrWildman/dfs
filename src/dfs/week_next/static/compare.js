// -- two or three players side by side, in the one panel: "rattler vs winston" in Find opens it. The better number of each
// line is bright. Salary, ownership and recent snaps are never better or worse, so neither side of those is, and nor is anyone who is out
const COMPARE = [ // what, its number, how it is written, and which way is better (1 more, -1 less, 0 neither)
  ['Value', (x) => x.v, sg, 1], ['Flex value', (x) => fv(x), sg, 1], ['Points', (x) => x.c, one, 1], ['Salary', (x) => x.s, money, 0], ['Floor', (x) => x.f, one, 1], ['Ceiling', (x) => x.ce, one, 1],
  ['Boom', (x) => x.i[0], pc, 1], ['Bust', (x) => x.i[1], pc, -1], ['Cash own', (x) => x.own, pc, 0], ['GPP own', (x) => x.g, pc, 0], ['Matchup', (x) => x.i[6], soft, -1],
  ['Team points', tot, one, 1], ['Snaps', (x) => x.i[2], pc, 0], ['Carries', (x) => x.i[4], one, 1], ['Targets', (x) => x.i[3], one, 1]
];

// "$800 cheaper and projected 2.1 points more": the trade between the first two, as a fact
const be = (x, verb) => (x.p === 'DST' ? verb : verb + 's'); // the 49ers cost, Winston costs
function tradeOf(a, b) {
  const [x, y] = a.c >= b.c ? [a, b] : [b, a], d = y.s - x.s, by = (x.c - y.c).toFixed(1);
  const cost = d > 0 ? `${be(x, 'cost')} ${money(d)} less` : d < 0 ? `${be(x, 'cost')} ${money(-d)} more` : be(x, 'cost') + ' the same';
  return +by ? `${sn(x)} ${x.p === 'DST' ? 'are' : 'is'} projected for ${by} more points and ${cost}.` : `Both are projected for ${x.c.toFixed(1)} points, and ${sn(x)} ${cost}.`;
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
        const v = l.map(f), known = v.filter((z, i) => has(z) && !['OUT', 'IR'].includes(l[i].q)), best = way && known.length > 1 && new Set(known.map((z) => say(z))).size > 1 ? (way > 0 ? Math.max(...known) : Math.min(...known)) : null;
        return [h('span', { cls: 'vs-t' }, t), ...v.map((z, i) => h('span', { cls: best !== null && z === best && !['OUT', 'IR'].includes(l[i].q) ? 'vs-v win' : 'vs-v' }, has(z) ? say(z) : '\u2013'))];
      })),
    l.map((x) => h('section', null, h('h3', null, sn(x)), why(x).length
      ? h('ul', null, why(x).slice(0, 4).map(([c, t]) => h('li', { cls: { u: 't-up', d: 't-down', q: 't-warn' }[c] || '' }, h('span', null, t)))) : h('p', null, x.p === 'DST' ? 'No news on them this week.' : 'No news on him or his role this week.'))));
};

// what he wrote as sides: "a vs b", "a or b", "a, b", "a better than b", and "compare a b" with nothing between them
const CONTEXT = new Set('compare comparison difference start sit play pick take choose better best than more worth cash gpp gpps flex tournament lineup week today sunday which scores score scoring scored projected projection projections project points point pts value upside floor ceiling safe safer higher lower less least stack stacks stacked stacking game games fade healthy home away cheaper monday thursday saturday tonight would rather you spot slot field ownership owned matchup matchups salary price usage news lineups contest contests use using yards easier'.split(' '));
// the teams that are not on this slate have to be known too, or "green bay" is a player called Green
const CLUBS = new Set('arizona cardinals atlanta falcons baltimore ravens buffalo bills carolina panthers chicago bears cincinnati bengals cleveland browns dallas cowboys denver broncos detroit lions green bay packers houston texans indianapolis colts jacksonville jaguars kansas city chiefs las vegas raiders los angeles chargers rams miami dolphins minnesota vikings new england patriots orleans saints york giants jets philadelphia eagles pittsburgh steelers francisco 49ers seattle seahawks tampa buccaneers tennessee titans washington commanders'.split(' '));
const DEFENSE = new Set('dst dsts defense defenses defence def d'.split(' '));
const teamsOf = (z) => { // the teams a side names, whole or in part: two for "new york"
  const t = z.filter((w) => !DEFENSE.has(w)), l = t.length ? Object.keys(S.week.cities).filter((c) => (t.length === 1 && c.toLowerCase() === t[0]) || t.every((w) => plain(S.week.cities[c]).split(' ').includes(w))) : [];
  return l;
};
const lastOf = (p) => plain(surname(p.name)).split(' ').pop();
// everyone one side could mean, the likeliest first: that exact last name by projection, then whoever Find would list
function meant(z) {
  const named = (p) => z.every((w) => best(w, plain(p.name).split(' ')) >= 0.5 || w === p.team.toLowerCase() || posOf(w) === p.pos || initials(p.name) === w || cityWords(p.team).includes(w)) && z.some((w) => best(w, plain(p.name).split(' ')) >= 0.5 || initials(p.name) === w || z.length === 1); // "green bay" is not Greene of Tampa Bay
  const l = people(z, false).filter((p) => named(p) || fits(z.join(''), plain(p.name).replace(/ /g, '')) >= 0.5), own = z.length === 1 ? S.week.players.filter((p) => p.pos !== 'DST' && plain(surname(p.name)) === z[0]).sort((a, b) => (b.points || 0) - (a.points || 0)) : [];
  return own.length ? [...own, ...l.filter((p) => !own.includes(p))].slice(0, own.length) : l.slice(0, 1);
}

// names written one after the other, each in full or by a word only he has; [] when any of it is nobody: "spencer rattler jameis winston"
function inRow(z) {
  const l = [], men = S.week.players.filter((p) => p.pos !== 'DST'), full = (p) => plain(p.name), bare = (p) => plain(p.name.replace(/ (Jr\.|Sr\.|II|III|IV|V)$/, ''));
  for (let i = 0; i < z.length;) {
    let n = Math.min(4, z.length - i), got = [];
    for (; n > 0 && got.length !== 1; n--) {
      const t = z.slice(i, i + n).join(' ');
      got = men.filter((p) => full(p) === t || bare(p) === t || (n === 1 && (full(p).split(' ').includes(t) || (t.length > 2 && initials(p.name) === t))));
      if (!got.length && n === 1 && t.length > 4) got = men.filter((p) => best(t, [lastOf(p)]) >= 0.6);
      if (got.length === 1) { i += n; break; }
    }
    if (got.length !== 1 || l.includes(got[0])) return [];
    l.push(got[0]);
  }
  return l.length > 3 ? [] : l;
}

// {l: the players to compare, also: who else a shared last name could mean, gone: a name nobody here has, past: how many names too many}; null unless
// he asked for a comparison
function versus(text) {
  const said = plain(text.replace(/,/g, ' comma ').replace(/\//g, ' vs ').replace(/[&+]/g, ' and ')), asks = /\b(compare|comparison|difference|start|pick|better)\b/.test(said);
  const cut = said.split(/\b(vs|versus|v|or|and|comma|against|over|than|with|instead of)\b/), sides = [], apart = [];
  for (let i = 0; i < cut.length; i += 2) {
    const z = cut[i].split(' ').filter((w) => w && (w === '49ers' || !/^\d/.test(w)) && !FILLER.has(w) && !CONTEXT.has(w));
    if (!z.length || z.every((w) => posOf(w))) continue; // "which rb is better" and "rb vs wr" name no one
    sides.push(z);
    apart.push([cut[i - 1], cut[i + 1]].some((w) => ['vs', 'versus', 'v', 'or'].includes(w))); // only there is a name nobody has worth a word: "gibbs with a knee injury" is not
  }
  if (sides.length === 1) { // "compare rattler winston", or just "bijan gibbs": a name each
    const row = people(sides[0], false).length ? [] : inRow(sides[0]);
    const two = sides[0].map((w) => teamsOf([w])); // "49ers bears", who do not play each other
    if (two.length === 2 && two.every((z) => z.length === 1) && two[0][0] !== two[1][0] && !matchups(sides[0]).length) {
      const d = two.map(([t]) => S.week.players.find((p) => p.pos === 'DST' && p.team === t)).filter(Boolean);
      return d.length === 2 ? { l: d, also: [], gone: '', past: 0 } : null;
    }
    const l = row.length > 1 ? row : asks ? inside(sides[0]) : [];
    return l.length === 2 || l.length === 3 ? { l, also: [], gone: '', past: 0 } : null;
  }
  if (sides.length < 2) return null;
  const named = sides.map(teamsOf), teams = named.map((z) => (z.length === 1 ? z[0] : '')), dst = sides.some((z) => z.some((w) => DEFENSE.has(w)));
  const game = (a, b) => GK.some((k) => [G[k].a, G[k].h].includes(a) && [G[k].a, G[k].h].includes(b));
  if (named.some((t) => t.length > 1)) return null; // "new york" is two teams
  if (!dst && teams.every(Boolean) && (teams.length > 2 || game(...teams))) return null; // "dal vs phi" is a game
  const l = [], also = [], every = [];
  let gone = '';
  for (const [i, z] of sides.slice(0, 3).entries()) {
    const own = teams[i] && !dst && !teams.every(Boolean) && z.length === 1 ? S.week.players.filter((p) => lastOf(p) === z[0]) : []; // "washington vs odunze" is the man
    const of = own.length ? own : teams[i] ? S.week.players.filter((p) => p.pos === 'DST' && p.team === teams[i]) : meant(z), one1 = of.find((p) => !l.includes(p));
    if (!one1) {
      const away = z.every((w) => CLUBS.has(w) || DEFENSE.has(w)) && !teams[i], near = away || of.length ? [] : inside(z);
      if (near.some((p) => z.includes(lastOf(p)))) return null; // someone here is named in it: Find lists him as it always did
      if (!of.length && apart[i] && !places(gist(z.join(' '))).length && !z.some((w) => MEANS[w])) gone = gone || z.join(' ');
      continue;
    }
    l.push(one1);
    every.push(...of.filter((p) => p !== one1).map((p) => [l.length - 1, p]));
    also.push(...of.filter((p) => p !== one1).slice(0, 2).map((p) => [l.length - 1, p]));
  }
  if (l.length < 2) return l.length && gone ? { l, also: every, gone, past: 0 } : null; // no one to compare him with: everyone by that name
  if (!dst && teams.some(Boolean) && l.some((p, i) => p.pos !== 'DST' && l.some((q, j) => j !== i && q.pos === 'DST' && game(p.team, q.team)))) return null; // his own game
  return { l, also: also.filter(([, p]) => !l.includes(p)), gone, past: Math.max(0, sides.length - 3) };
}
