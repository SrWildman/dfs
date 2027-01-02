// -- there when he wants them: who gets the ball on a team, and the suggested starting pool. Both open in the one panel
const use = { win: '5', by: 'team', desc: false }; // the window and the order, shared by the panel and More's Usage tab
const WINS = [['3', 'Last three'], ['5', 'Last five'], ['all', 'Season']];
const pct0 = (v) => (has(v) ? Math.round(v) + '%' : '\u2013'), teamUse = (t) => (D && D.usage[t]) || null;
const toTeam = (id) => () => open({ kind: 'team', id });
// redraws whichever of the two is on the screen, without scrolling either
const setUse = (o) => () => { Object.assign(use, o); drawPanel(); redraw(); };
const winSeg = (w) => h('div', { cls: 'seg', role: 'group', 'aria-label': 'Games to count', style: 'width: max-content' },
  h('span', { cls: 'th1', style: `left: ${3 + WINS.findIndex((z) => z[0] === use.win) * w}px; width: ${w}px` }),
  WINS.map(([k, t]) => h('button', { type: 'button', cls: 'hv', 'aria-pressed': String(k === use.win), on: { click: setUse({ win: k }) },
    style: `position: relative; width: ${w}px; height: 30px; font-family: var(--head); font-size: 14px; font-weight: 600; color: var(${k === use.win ? '--ink' : '--dim'})` }, t)));

// his last name, with the start of his first where the team has two of them
const called = (p, l) => {
  const same = l.filter((z) => z !== p && lastName(z.n) === lastName(p.n));
  let n = 1;
  while (n < 4 && same.some((z) => z.n.slice(0, n) === p.n.slice(0, n))) n++;
  return same.length ? p.n.slice(0, n) + '. ' + lastName(p.n) : lastName(p.n);
};

// one list, targets or carries: his share of the team's as a bar, then how many a game, then his snaps
function shareList(t, w, k, what) {
  const l = w.l.filter((p) => p[k][0] >= 2).sort((a, b) => b[k][0] - a[k][0]), top = Math.max(1, ...l.map((p) => p[k][0])), rest = 100 - l.reduce((a, p) => a + p[k][0], 0);
  const team = k === 't' ? w.tgt : w.car, row = (kids, p) => (p && p.id ? h('button', { type: 'button', cls: 'use pick', on: { click: () => open({ kind: 'player', id: p.id }) } }, kids) : h('div', { cls: 'use' }, kids));
  return h('section', null, h('h3', null, `${what}, ${one(team)} a game`),
    h('div', { cls: 'use hd' }, h('span'), h('span'), h('span', null, 'Share'), h('span', null, 'A game'), h('span', null, 'Snaps')),
    l.map((p) => {
      const now = p.id && byId(p.id), q = now && now.status, gone = p.to && (p.to === '-' ? 'no salary' : 'now ' + p.to);
      return row([h('span', null, h('b', null, called(p, w.l), q ? h('em', { cls: q === 'Q' ? 't-warn' : 't-down', title: STATUS[q] }, q) : null), h('small', null, gone ? `${p.p}, ${gone}` : p.g < w.g ? `${p.p}, ${p.g} of ${w.g} games` : p.p)),
        h('i', null, h('i', { style: `width: ${(p[k][0] / top * 100).toFixed(0)}%; background: ${tcol(t)}` })), h('span', null, pct0(p[k][0])), h('span', null, one(p[k][1])), h('span', null, pct0(p.sn))], p);
    }),
    rest >= 1 ? row([h('span', null, 'Everyone else'), h('i'), h('span', null, pct0(rest)), h('span'), h('span')]) : null);
}

PANELS.team = ({ id }) => {
  const u = teamUse(id), g = gid(id), who = upper(S.week.cities[id] || id);
  if (!u) return h('div', { cls: 'sheet' }, h('h2', null, `${id} usage`), h('p', null, 'No usage for this team yet. A full sync reads it.'),
    h('button', { type: 'button', cls: 'go', on: { click: () => open({ kind: 'run', command: 'dfs sync' }) } }, 'Sync'));
  const w = u.w[use.win], sides = g ? G[g] : null, v = sides ? (sides.a === id ? sides.h : sides.a) : '';
  const fact = (t, x) => h('div', null, h('dt', null, t), h('dd', null, x));
  return h('div', { cls: 'sheet team' },
    h('div', null, h('h2', null, `Who gets the ball for ${id}`), h('span', { cls: 'sub' }, [who, v && 'v ' + v].filter(Boolean).join(', '))),
    h('div', null, winSeg(108), h('p', { cls: 'note', style: 'margin-top: 8px' }, 'A game he missed lowers his share.')),
    shareList(id, w, 't', 'Targets'), shareList(id, w, 'c', 'Carries'),
    h('section', null, h('h3', null, 'How they play'), h('dl', null, fact('Plays', one(w.plays)), fact('Pass', pct0(w.pass)), fact('Secs a play', one(w.pace)), fact('Red zone', one(w.rz)))),
    h('section', null, h('h3', null, 'Game by game'), h('table', { cls: 'wks' }, h('thead', null, h('tr', null, ['Wk', 'Opp', 'Plays', 'Pass', 'Secs', 'Red zone'].map((t) => h('th', { scope: 'col' }, t)))),
      h('tbody', null, u.games.map((z) => h('tr', null, [z[0], z[1], z[2], pct0(z[3]), one(z[5]), z[6]].map((t) => h('td', null, has(t) ? String(t) : '\u2013'))))))),
    h('p', { cls: 'note' }, 'Share is his part of the team\u2019s total over these games, including any he missed. A game and Snaps count only the games he played. Plays, Pass and Secs are the average of these games, so they can differ a little from the game\u2019s season numbers. Red zone is trips inside the 20.'),
    g ? h('button', { type: 'button', cls: 'chip', on: { click: () => open({ kind: 'game', id: g }) } }, 'See the game') : null);
};

// -- the suggested starting pool: the same list as the old page's. Nobody he has already picked is on it
const inkOf = document.createElement('canvas').getContext('2d');
const wide = (s, font = '500 13px') => { inkOf.font = font + ' ' + getComputedStyle(document.body).fontFamily; return inkOf.measureText(s).width; };
const suggested = () => (D && !S.week.sheet.closed ? D.start.filter((z) => BY['p' + z.id] && !markOf(z) && !started(BY['p' + z.id])) : []);
// his game is on, so he is locked wherever he is
const started = (x) => !!shell.week.lock && begun(x);
const FOR = { C: 'For cash', G: 'For GPPs' };
// who Add all put there and nothing has changed since
function addedAll() {
  const all = added.read(), same = (k) => BY[k] && markOf(BY[k]) === all[k][0];
  // without the sheet the pool is the last sync's, which says nothing about what he has changed
  // a tab that last read the sheet before Add all, in another tab, does not know of it yet
  const gone = S.week.sheet.read ? Object.keys(all).filter((k) => !same(k) && readAt > all[k][1]) : [];
  if (gone.length) added.edit((now) => { for (const k of gone) delete now[k]; });
  return Object.keys(all).filter(same).map((k) => BY[k]);
}
// who the panel lists: the suggestions as they stand, and anyone he has pressed here, until he is ruled out
function offered(at) {
  const now = S.week.sheet.closed ? [] : D.start.filter((z) => BY['p' + z.id] && (markOf(z) || !started(BY['p' + z.id]))), fresh = new Map(now.map((z) => [z.id, z])), mine = new Set(addedAll().map((x) => x.id));
  const kept = (at.list || []).filter((z) => BY['p' + z.id] && !fresh.has(z.id) && (markOf(z) || ((at.pressed || {})[z.id] && !/D|OUT|IR/.test(BY['p' + z.id].q))));
  // no longer suggested since Add all put him there: he can still be taken back out
  const put = addedAll().filter((x) => !fresh.has(x.id) && !kept.some((z) => z.id === x.id)).map((x) => ({ id: x.id, m: markOf(x), r: [], y: '' }));
  at.list = [...now.filter((z) => !markOf(z) || mine.has(z.id) || (at.list || []).some((o) => o.id === z.id)), ...kept, ...put];
  return at.list;
}
function pressMark(at, z, k) {
  at.pressed = { ...at.pressed, [z.id]: 1 };
  setPool([[z, markOf(z) === k ? '' : k]]);
}
PANELS.start = (at) => {
  const list = offered(at), whole = pool.sending ? [] : addedAll(), left = list.filter((z) => !markOf(z)), shut1 = S.week.sheet.closed;
  const two = (z, x) => h('span', { cls: 'two' }, ['C', 'G'].map((k) => {
    const on = markOf(z) === k, t = k === 'C' ? 'cash' : 'GPP';
    return h('button', { type: 'button', cls: 'cg mini', 'aria-pressed': String(on), 'aria-label': `${x.n}${on ? ', take out of ' : ', add to '}${t} pool`, on: { click: () => pressMark(at, z, k) } }, k);
  }));
  return h('div', { cls: 'sheet start' },
    h('div', null, h('h2', null, 'Suggested starting pool'), h('span', { cls: 'sub' }, 'Players the numbers like who were not in your pool. A place to start: so far this list has done no better than your own picks.')),
    !list.length ? h('p', null, 'Everyone suggested is already in your pool.')
      : shut1 ? h('p', null, S.week.sheet.says)
      : h('div', { cls: 'acts' }, left.length ? h('button', { type: 'button', cls: 'chip', on: { click: () => { $('panel').focus({ preventScroll: true }); at.pressed = { ...at.pressed, ...Object.fromEntries(left.map((z) => [z.id, 1])) }; setPool(left.map((z) => [z, z.m]), true); } } }, left.length === 1 ? 'Add the one left' : `Add all ${left.length}`) : h('p', null, 'All of them are in your pool.'),
        pool.sending ? h('button', { type: 'button', cls: 'chip', disabled: true }, h('span', { role: 'status' }, 'Saving')) : whole.length ? h('button', { type: 'button', cls: 'chip', on: { click: () => { $('panel').focus({ preventScroll: true }); setPool(whole.map((x) => [x, '']), true); } } }, whole.length === 1 ? 'Take him back out' : `Take those ${whole.length} back out`) : null),
    PS.map((p) => {
      const l = list.filter((z) => BY['p' + z.id].p === p);
      return l.length ? h('section', null, h('h3', null, NAME[p]), l.map((z) => {
        const x = BY['p' + z.id];
        return h('div', { cls: 'sug' }, shut1 ? h('span') : two(z, x), h('button', { type: 'button', cls: 'pick', on: { click: () => open({ kind: 'player', id: z.id }) } },
          h('span', null, h('b', null, x.n), h('em', null, `${k1(x.s)}, ${x.c.toFixed(1)} points`)), z.r.length ? h('small', null, `${FOR[z.m]}: ${z.r.join(', ')}`) : null, z.y ? h('small', null, upper(z.y)) : null));
      })) : null;
    }));
};

// -- More's Usage tab: every team on the slate on one line, pressed for the whole team
const UCOLS = [['team', 'Team'], ['plays', 'Plays'], ['pass', 'Pass'], ['pace', 'Secs a play'], ['rz', 'Red zone']];
function usageTab() {
  const ts = Object.keys(D ? D.usage : {}), val = (t) => (use.by === 'team' ? t : D.usage[t].w[use.win][use.by]);
  ts.sort((a, b) => { const x = val(a), y = val(b); return (has(x) && has(y) ? (x < y ? -1 : x > y ? 1 : 0) * (use.desc ? -1 : 1) : has(y) - has(x)) || (a < b ? -1 : 1); });
  // targets over carries, so a block is wide enough for its name; whoever is too small for one goes in with the rest
  const LW = lane(), slim = LW < 1100, room = (LW - (slim ? 258 : 482)) / 100; // pixels for one percent
  const bar = (t, w, k, what) => {
    const all = w.l.filter((p) => p[k][0] >= 2).sort((a, b) => b[k][0] - a[k][0]), few = all.filter((p, i) => i < 6 && p[k][0] * room >= 46);
    const l = few.map((p, i) => {
      const q = (p.id && (byId(p.id) || {}).status) || '', share = Math.round(p[k][0]), name = called(p, w.l), part = p.g < w.g ? `${p.g} of ${w.g} games` : '', away = p.to && p.to !== '-' ? 'now ' + p.to : '';
      const said = [`${name} ${share}`, q, away || part].filter(Boolean);
      const t1 = [[said[0] + (q ? ' ' + q : ''), away || part].filter(Boolean).join(', '), ...(part && !away ? [`${said[0]}${q ? ' ' + q : ''}, ${p.g} of ${w.g}`] : []), said[0] + (q ? ' ' + q : ''), ...(q ? [name + ' ' + q] : []), said[0], name].find((s) => wide(s) + 14 < p[k][0] * room) || name;
      return { w: p[k][0].toFixed(1), t: t1, bg: /D|OUT|IR/.test(q) || away ? 'repeating-linear-gradient(135deg,rgba(255,255,255,.17) 0 5px,rgba(255,255,255,.06) 5px 10px)' : tint(t, [0.44, 0.35, 0.28, 0.22, 0.18, 0.15][i]), c: 'inherit',
        al: [`${p.n}, ${share}% of ${what}`, `${one(p[k][1])} a game`, part, away, STATUS[q]].filter(Boolean).join(', ') };
    });
    const rest = 100 - few.reduce((a, p) => a + p[k][0], 0);
    if (rest >= 1) l.push({ w: Math.min(rest, 100).toFixed(1), bg: 'transparent', c: 'var(--dim)', t: ['Everyone else ' + Math.round(rest), 'Others ' + Math.round(rest), ''].find((s) => !s || wide(s) + 14 < rest * room), al: `Everyone else, ${Math.round(rest)}% of ${what}` });
    return l;
  };
  const at = WINS.findIndex((z) => z[0] === use.win);
  return { uY: ts.length > 0, uN: !ts.length, sync: runIt('dfs sync'), ui: 3 + at * 108, uw: WINS.map(([k, t]) => ({ t, on: k === use.win, fg: k === use.win ? 'var(--ink)' : 'var(--dim)', go: setUse({ win: k }) })),
    ft: slim ? 'Plays and Pass are the average of these games.' : 'Plays, Pass, Secs a play and Red zone are the average of these games. Secs a play: lower is faster. Red zone is trips inside the 20.',
    ug: slim ? '46px 44px 44px 58px' : '52px 52px 52px 90px 74px 58px', uh: (slim ? UCOLS.slice(0, 3) : UCOLS).map(([k, t]) => ({ t: t + (k === use.by ? (use.desc ? ' \u2193' : ' \u2191') : ''), al: k === 'team' ? 'left' : 'right', c: k === use.by ? 'var(--ink)' : 'var(--dim)',
      go: setUse({ by: k, desc: k === use.by ? !use.desc : !['team', 'pace'].includes(k) }) })),
    ur: ts.map((t) => { const w = D.usage[t].w[use.win]; return { t, v: [one(w.plays), pct0(w.pass), one(w.pace), one(w.rz)].slice(0, slim ? 2 : 4).map((z) => ({ t: z })), a: bar(t, w, 't', 'targets'), b: bar(t, w, 'c', 'carries'), tw: S.panel && S.panel.kind === 'team' && S.panel.id === t ? tint(t, 0.4) : 'transparent', al: `${t}, who gets the ball`, go: toTeam(t) }; }) };
}
