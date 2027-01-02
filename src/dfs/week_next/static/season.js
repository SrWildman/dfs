// -- Close and More: what each week did, the money, the contest record, the leagues. `/api/season` is read the first
// time one of them opens, and again when a command has changed the files
const past = { data: null, stamp: null, asking: false, wrong: '', w: 0, open: {}, all: false, tab: 'Builds', yr: true, draft: {}, was: {}, sent: {}, bad: {}, saving: false };
const seasonBox = h('div', { id: 'season' });
const WORDS = ['None', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine'];
const usd = (v, d = 2) => (!has(v) ? '\u2013' : (v < 0 && +Math.abs(v).toFixed(d) ? '\u2212$' : '+$') + Math.abs(v).toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d }));
const cash2 = (v) => '$' + Math.abs(v).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const share = (v) => (has(v) ? Math.round(v * 100) + '%' : '\u2013'), upDown = (v) => (v > 0 ? 'var(--up)' : v < 0 ? 'var(--dn)' : 'var(--dim)');
const plural = (n, w) => `${n} ${n === 1 ? w : w === 'entry' ? 'entries' : w + 's'}`, lower = (s) => s.charAt(0).toLowerCase() + s.slice(1), upper = (s) => s.charAt(0).toUpperCase() + s.slice(1);
const lastName = (n) => n.replace(/ (Jr\.|Sr\.|II|III|IV|V)$/, '').split(' ').slice(1).join(' ') || n;
const nothing = () => {}, pts1 = (v) => (has(v) ? v.toFixed(1).replace('-', '\u2212') : '\u2013');
// a bar from the middle line: where it starts, how wide, which corners are round
const fromMid = (v, max) => {
  const w = Math.min(50, Math.abs(v) / (max || 1) * 50);
  return { l: (v >= 0 ? 50 : 50 - w).toFixed(1), w: (v ? Math.max(w, 0.6) : 0).toFixed(1), r: v >= 0 ? '0 3px 3px 0' : '3px 0 0 3px' };
};
const redraw = () => { if (shell.view === 'close' || shell.view === 'more') drawSeason(); };
const set1 = (o) => { Object.assign(past, o); redraw(); markPlace(); };
const go1 = (view, o) => () => { Object.assign(past, o); if (shell.view === view) { redraw(); markPlace(); window.scrollTo(0, 0); } else show(view); };
const runIt = (command, values) => () => open({ kind: 'run', command, values });

async function readSeason() {
  if (past.asking) return;
  past.asking = true; past.wrong = '';
  const stamp = shell.week.stamp;
  try { past.data = shell.season = await get('/api/season'); past.stamp = stamp; }
  catch (e) { past.wrong = e.lost ? 'The page lost its server.' : e.message; past.stamp = stamp; } // not again on its own: he has a button
  past.asking = false;
  redraw();
}

const HUE = { Red: ['#e2553d', 'rgba(226,85,61,.34)'], Blue: ['#3f8cff', 'rgba(63,140,255,.34)'], Black: ['#b9a7e6', 'rgba(150,130,200,.26)'] };
function colorWars(w) {
  const W = past.data.wars, R = W.weeks[w], ks = Object.keys(W.best), names = { Red: 'Red', Blue: 'Blue', Black: 'Black', ...W.names }, weeks = Object.keys(W.weeks);
  const rank = (r) => [...ks].sort((a, b) => r[b] - r[a]), of = (c) => weeks.map((k) => W.weeks[k][c]), toggle1 = (id) => () => set1({ open: { ...past.open, [id]: !past.open[id] } });
  const cards = R ? rank(R).map((c, i) => {
    const nine = (W.nines[w] || []).find((z) => z.c === c), id = `war${w}${c}`, on = !!past.open[id];
    return { t: names[c], c: HUE[c][0], bg: `radial-gradient(340px 150px at 10% 0, ${HUE[c][1]}, transparent)`, p: R[c].toFixed(1), d: i ? '\u2212' + (R[rank(R)[0]] - R[c]).toFixed(1) : 'Won the week',
      wd: Math.min(100, R[c] / 180 * 100).toFixed(1), fin: nine && has(nine.fin) ? `Beat ${share(nine.fin)} of the contest` : '', has: !!nine,
      top: nine ? nine.l.slice(0, 3).map((q) => q[0] + (has(q[2]) ? ' ' + q[2].toFixed(1) : '')).join(', ') : 'Only the score is saved for this week.',
      b: on ? 'Hide the players' : 'See all nine', go: toggle1(id), l: on && nine ? nine.l.map((q) => ({ n: q[0], t: q[1], p: pts1(q[2]) })) : [] };
  }) : [];
  const wins = Object.fromEntries(ks.map((c) => [c, weeks.filter((k) => rank(W.weeks[k])[0] === c).length]));
  const st = weeks.length ? [...ks].sort((a, b) => wins[b] - wins[a]).map((c) => ({ t: names[c], c: HUE[c][0], w: wins[c], a: (of(c).reduce((a, v) => a + v, 0) / weeks.length).toFixed(1), b: Math.max(...of(c)).toFixed(1),
    dots: weeks.map((k) => ({ o: rank(W.weeks[k])[0] === c ? 1 : 0.16, t: `Week ${k}: ${W.weeks[k][c].toFixed(1)}`, c: HUE[c][0], go: () => set1({ w: +k }) })) })) : [];
  const nineOf = (c) => W.best[c].map((id) => BY['p' + id]).filter(Boolean), shown = past.open.best;
  return { has: !!R, none: !R, cards, st, n: plural(weeks.length, 'week'), noSt: !weeks.length,
    noneT: !W.read ? 'Your Results tab could not be read, so there are no scores to show. Reload the page once the sheet is back.' : w >= shell.week.week && !past.data.weeks[w] ? 'Scores show up here once you type them on your Results tab.'
      : 'No Color Wars scores for this week. They come from your Results tab: type all three there and they show up here.',
    nx: ks.map((c) => { const l = nineOf(c), on = shown === c; return { t: names[c], c: HUE[c][0], p: l.length ? l.reduce((a, x) => a + x.c, 0).toFixed(1) : '\u2013', sub: l.length ? 'projected' : 'no nine fits', on, bg: on ? HUE[c][1] : 'rgba(10,13,18,.5)', go: () => set1({ open: { ...past.open, best: on ? '' : c } }) }; }),
    nl: shown ? nineOf(shown).map((x) => ({ n: x.n + (x.q ? `, ${STATUS[x.q].toLowerCase()}` : ''), p: x.p, t: x.t, s: money(x.s), v: x.c.toFixed(1), tw: tint(x.t, 0.26), go: () => board.openPlayer(x) })) : [], nOpen: !!shown };
}

// the other moves a trade needs: "(you add A (free agent); you drop B)" as ", and you add A and drop B"
function alsoDo(text) {
  const all = (text.match(/ \((you (?:add|drop) .*)\)$/) || ['', ''])[1].split('; ').filter(Boolean).map((z) => z.replace(/^you /, '').replace(' (free agent)', ''));
  return all.length ? `, and you ${all.join(' and ').replace(/\.$/, '')}` : ''; // the line ends with its own full stop
}
const REASONS = { projection: 'Projection', news: 'News', source: 'A source', gut: 'Gut', price: 'Price', correlation: 'Stack', ownership: 'Ownership' };
const KINDLY = { cash: 'Cash games', small_gpp: 'Single-entry GPPs', fun: 'Other GPPs and small contests', free: 'Free', other: 'Everything else' };
// one saved decision in words: what he chose, and what the tool had
function decision(d) {
  const where = (d.s ? ` at ${d.s}` : '') + (d.l ? ` in ${d.l}` : '');
  if (d.n) return { t: `${d.n}${where}`, v: d.o && d.o !== d.n ? `The tool had ${d.o}.` : 'The tool had him too.' };
  return { t: `${d.a === 'fade' ? 'Left out' : d.a ? upper(d.a) + ':' : 'Decided on'} ${d.o || 'a spot'}${d.l ? ` in ${d.l}` : ''}`, v: '' };
}
async function saveReason(id, reason) {
  try { await post('/api/reason', { id, reason }); const d = past.data.mine.find((z) => z.id === id); if (d) d.reason = reason; redraw(); }
  catch (e) { toast('Not saved. ' + e.message); }
}

function closeValues() {
  const C0 = past.data, here = shell.week.week, LW = lane(), tight1 = !!shell.panel, top = () => window.scrollTo(0, 0);
  const played = Object.keys(C0.weeks).map(Number), closed = (w) => !!C0.weeks[w] && (w < here || C0.weeks[w].closed), lastW = played.filter(closed).pop() || 0;
  past.home = shell.week.now === 'close' ? here : lastW || here;
  if (!past.w || past.w > here) past.w = past.home;
  const w = past.w, W = C0.weeks[w], open1 = !closed(w), tot = played.reduce((a, k) => a + C0.weeks[k].net, 0), mx = Math.max(1, ...played.map((k) => Math.abs(C0.weeks[k].net)));
  const pick = (k) => () => set1({ w: k, all: false });
  const strip = Array.from({ length: here }, (_, i) => i + 1).map((k) => {
    const z = C0.weeks[k], v = z ? z.net : 0, x = Math.abs(v) / mx * 36, on = k === w, dash = !closed(k);
    return { t: k, go: pick(k), on, m: dash || !z ? '' : usd(v, 0), my: (v >= 0 ? (50 - x) * 1.5 - 20 : (50 + x) * 1.5 + 2).toFixed(0), mc: on ? 'var(--ink)' : 'var(--dim)',
      al: `Week ${k}, ${dash ? (k === here ? 'not closed yet' : 'no entries') : usd(v)}`, h: Math.max(x, 2).toFixed(1), y: (v >= 0 ? 50 - x : 50).toFixed(1), c: dash ? 'transparent' : v >= 0 ? 'var(--up)' : 'var(--dn)',
      o: on ? 1 : 0.5, bd: dash ? '1px dashed #7d8694' : 'none', bg: on ? 'rgba(255,255,255,.07)' : 'transparent', fg: on ? 'var(--ink)' : 'var(--dim)', r: v >= 0 ? '3px 3px 0 0' : '0 0 3px 3px' };
  });
  const asks = open1 && w === here ? C0.mine : [], words1 = (d) => decision({ n: (d.chosen || {}).name, o: (d.default_at_time || {}).name, s: d.slot, l: d.lineup, a: d.answer });
  const base = { strip, nw: strip.length, tot: usd(tot), w17: open1, closed: !open1, wk: here, cw: colorWars(w), toLock: () => show('lock'), files: () => pickFiles(),
    dc: asks.map((d) => ({ ...words1(d), v: words1(d).v + ' Why did you go your own way?', p: Object.entries(REASONS).map(([k, t]) => ({ t, on: d.reason === k, bg: d.reason === k ? 'var(--ink)' : 'var(--chip)', fg: d.reason === k ? '#12151b' : 'var(--nm)', go: () => saveReason(d.id, d.reason === k ? '' : k) })) })) };
  const root = { LW, sp: ' ', g2: tight1 ? 'minmax(0, 1fr)' : 'repeat(2, minmax(0, 1fr))', cc: LW < 900 ? 1 : tight1 || LW < 1240 ? 2 : 3 };
  if (open1) {
    const none = w < here, over = shell.week.now === 'close';
    return { ...root, cz: { ...base, big: `Week ${w}`, s1: none ? 'no entries' : over ? 'ready to close' : 'still to play', head: none ? `No entries from Week ${w}` : over ? 'The games are over. Close the week.' : 'Nothing to close yet',
      sub: none ? 'Your saved DraftKings history has nothing from it.' : over ? 'Three steps, and this page fills itself in.' : 'Three steps on Tuesday, and this page fills itself in.', hasOne: false, hasDc: asks.length > 0, due: true, wait: !none && !over,
      steps: none ? [{ n: '1', t: 'Played that week? Download your contest history', v: 'DraftKings puts every week you played in one file. Skip this if you sat the week out.', b: '', go: nothing },
        { n: '2', t: 'Choose the file here', v: 'It is kept with your other downloads.', b: 'Choose files', go: () => pickFiles('dfs contests update') },
        { n: '3', t: 'Read it in', v: 'Adds the contests you entered, and this week fills itself in.', b: 'Read it in', go: runIt('dfs contests update') }] : [{ n: '1', t: 'Download two things from DraftKings', v: 'Your contest history, and the standings of each contest over $1. The tool never logs in for you.', b: '', go: nothing },
        { n: '2', t: 'Choose the files here', v: 'They are matched to your entries by contest.', b: 'Choose files', go: base.files },
        { n: '3', t: 'Close the week', v: 'Scores everything, fills your Bankroll and Results tabs, and rebuilds this page. About 45 minutes.', b: 'Close the week', go: runIt('dfs week close', { research: true }) }] } };
  }
  const C = W.c, du = C.filter((c) => c.k === 'Double-up'), dl = du.filter((c) => has(c.line)), cashed = du.filter((c) => c.won).length, gp = C.filter((c) => c.k === 'GPP'), paid9 = C.filter((c) => c.won).length, gw = gp.filter((c) => c.won).length, bare = C.filter((c) => c.can && !has(c.line)).length, recent = here - w <= 2; // DraftKings keeps standings for about two weeks
  const scores = [...new Set(du.map((c) => c.p))].filter(has), lo = Math.min(...dl.map((c) => c.line)), hi = Math.max(...dl.map((c) => c.line)), cap = (n) => WORDS[n] || String(n), few = (n) => lower(cap(n));
  const won1 = (n, all, what, did, not) => (all === 2 && n !== 1 ? `${n ? 'Both' : 'Neither'} of your ${what}s ${did}` : n === all ? (all === 1 ? `Your ${what} ${did}` : `All ${few(all)} ${what}s ${did}`) : n ? `${cap(n)} of your ${few(all)} ${what}s ${did}` : all === 1 ? `Your ${what} ${not}` : `None of your ${few(all)} ${what}s ${did}`);
  const head = du.length ? won1(cashed, du.length, 'double-up', 'cashed', 'missed') : gp.length ? won1(gw, gp.length, gp.length === 1 ? 'GPP entry' : 'GPP entrie', 'paid', 'missed') : C.length ? won1(paid9, C.length, 'contest', 'paid', 'missed') : 'No contests over $1 this week';
  const scored1 = !scores.length ? '' : scores.length === 1 ? `You scored ${scores[0].toFixed(1)}. ` : `Your lineups scored ${Math.min(...scores).toFixed(1)} to ${Math.max(...scores).toFixed(1)}. `;
  const sub = dl.length ? `${scored1}The cash ${hi - lo > 0.05 ? `lines ran from ${lo.toFixed(1)} to ${hi.toFixed(1)}` : `line was ${lo.toFixed(1)}`}${has(W.pct) ? `, and you beat ${share(W.pct)} of those players.` : '.'}`
    : du.length ? `${scored1}No cash line is saved for this week.` : 'You played no double-ups, so there is no cash line to measure against.';
  const M = Math.max(25, ...C.filter((c) => has(c.line) && has(c.p)).map((c) => Math.abs(c.p - c.line))), shown = past.all ? C : C.slice(0, 12);
  const KS = { 'Double-up': 'Double-ups', GPP: 'GPPs', '50/50': '50/50s', Multiplier: 'Multipliers', Showdown: 'Showdowns' };
  const rows = shown.map((c, i) => {
    const m = has(c.line) && has(c.p) ? c.p - c.line : null;
    return { hd: i === 0 || shown[i - 1].k !== c.k, k: KS[c.k] || c.k, n: c.n.replace(new RegExp(`\\$${c.fee}(?![\\d.,KkM])\\s*`), ''), fee: '$' + c.fee, ...fromMid(m || 0, M), c: m === null ? 'transparent' : c.won ? 'var(--up)' : 'var(--dn)', m: m === null ? '\u2013' : sg(m),
      no: m !== null ? '' : c.can ? 'No line saved' : 'Not measured', p: has(c.p) ? c.p.toFixed(1) : '\u2013', pap: share(c.pap), fin: share(c.fin), yes: m !== null, net: usd(c.net), nc: upDown(c.net) };
  });
  const dec = W.dec.map((d) => {
    const x = shell.week.players.find((z) => z.name === d.n); // anyone on this slate, projected or not
    return { n: d.n, p: d.p, a: (d.a * 100).toFixed(1), b: (d.b * 100).toFixed(1), c: d.w === 'cash' ? 'var(--up)' : d.w === 'no' ? 'var(--dim)' : 'var(--mb)',
      t: { cash: 'You had him', gpp: 'Only in your GPPs', pool: 'You passed on him', no: 'Not in your lineups' }[d.w], at: share(d.a), bt: share(d.b), can: !!x, go: x ? () => open({ kind: 'player', id: x.id, wk: w }) : nothing, no: !x };
  });
  const om = Math.max(10, ...W.ov.map((o) => Math.abs(o.d))), list = (l) => l.map((q) => q[0] + (has(q[1]) ? ' ' + pts1(q[1]) : '')).join(', ');
  const ov = W.ov.map((o, i) => { const id = `ov${w}-${i}`, op = !!past.open[id]; return { t: (o.k === 'cash' ? 'Cash' : 'GPP') + (W.ov.filter((z) => z.k === o.k).length > 1 ? ' ' + (W.ov.slice(0, i).filter((z) => z.k === o.k).length + 1) : ''), ...fromMid(o.d, om), c: o.d >= 0 ? 'var(--up)' : 'var(--dn)', d: sg(o.d), dc: upDown(o.d), s: o.i.length + ' changed', op, go: () => set1({ open: { ...past.open, [id]: !op } }), i: op ? list(o.i) : '', o: op ? list(o.o) : '' }; });
  const every9 = played.map((k) => C0.weeks[k].ov).filter((l) => l.length), deltas = every9.flat().map((o) => o.d), vs = { weeks: every9.length, overrides: deltas.length, gain: deltas.filter((v) => v > 0).reduce((a, v) => a + v, 0), loss: deltas.filter((v) => v < 0).reduce((a, v) => a + v, 0) }, gained = vs.gain + vs.loss;
  const P = (v) => cl((v - 80) / 190) * 100, shape = (s) => s.replace(/^no QB stack/i, 'No quarterback stack').replace(/^([A-Z]{2,3}) QB/, '$1 quarterback').replace(' + 2+ WR/TE', ' with two or more of his catchers').replace(' + 1 WR/TE', ' with one of his catchers').replace(', bring-back', '. One player from the other team');
  const won = W.won.map((z) => { const id = 'won' + w + z.f, op = !!past.open[id], me = z.me;
    return { f: z.f, w: z.w.toFixed(1), l: P(z.l).toFixed(1), lw: (P(z.w) - P(z.l)).toFixed(1), m: has(me) ? P(me).toFixed(1) : 0, mo: has(me) ? 1 : 0, lt: z.l.toFixed(1) + (z.mix ? '. The winner counts your $1 contests too' : ''), mt: has(me) ? 'Your best ' + me.toFixed(1) : 'You had none', hm: true, sh: upper(shape(z.sh)) || 'Shape not saved',
      b: op ? 'Hide the winner' : 'See the winning lineup', go: () => set1({ open: { ...past.open, [id]: !op } }), nm: op ? z.names.join(', ') : '' }; });
  const groups = Object.entries(W.g).filter(([, v]) => v).sort((a, b) => Math.abs(b[1]) - Math.abs(a[1])), on1 = du.filter((c) => has(c.pap));
  const DAY = { thu: 'Thursday', fri: 'Friday', sat: 'Saturday', mon: 'Monday' }, away = Object.entries(W.gs).map(([k, v]) => [`The ${DAY[k] || k} slate`, v]), rest9 = groups.length ? W.net - [...groups, ...away].reduce((a, q) => a + q[1], 0) : 0;
  if (groups.length) groups.push(...away.filter((q) => q[1]), ...(Math.abs(rest9) > 0.02 ? [['Added since the close', rest9]] : []));
  const one1 = [groups.length ? groups.map(([k, v], i) => (i ? lower(KINDLY[k] || k) : KINDLY[k] || k) + ' ' + usd(v)).join(', ') + '.' : '', on1.length && has(W.pct) ? `On paper your cash lineup beat ${share(on1.reduce((a, c) => a + c.pap, 0) / on1.length)} of the field.` : ''].filter(Boolean).join(' ');
  const mon = groups.map(([k, v]) => ({ t: KINDLY[k] || k, v: usd(v), c: upDown(v), ...fromMid(v, Math.max(20, ...groups.map((z) => Math.abs(z[1])))) }));
  const typed = C0.bank ? C0.bank.cur.filter((q) => String(q[0]).split(' ')[0] === String(w)).map((q) => q[1]).filter(has) : [], bt = typed.length ? typed.reduce((a, v) => a + v, 0) : null, off = has(bt) ? bt - W.net : 0;
  const by = Object.fromEntries(C0.scorecards.map((s) => [s.model, s])), pr = C0.proj.find((q) => q[0] === w), eg = C0.edge[w], projS = by['Projection (CalPts vs TFFB)'] || {}, beat = /better (\d+) of (\d+)/.exec(projS.baseline || '');
  const says = (s, yes) => (s && s.status === 'Proven' ? { s: yes, c: 'var(--up)' } : { s: 'Not proven', c: 'var(--dim)' });
  const num = [{ t: 'Projected points', ...says(projS, 'Beats TFFB'), v: (pr ? `Ours missed by ${pr[1].toFixed(1)} points a player, TFFB\u2019s by ${pr[2].toFixed(1)}.` : beat ? 'How far off each was this week was not saved.' : 'No week has been scored player by player yet.') + (beat ? ` Ours has been closer than TFFB in ${beat[1]} of ${beat[2]} weeks.` : ''), a: 'About level with Sleeper and FantasyPros, so a big gap to both is worth a look.' },
    ...(C0.cash && C0.cash.n ? [{ t: 'Your cash chance', s: C0.cash.n < 100 ? 'Too few to call' : 'Not proven', c: 'var(--dim)', v: `Shown ${share(C0.cash.shown)} on average, cashed ${share(C0.cash.cashed)} (${plural(C0.cash.n, 'build')}).`, a: 'Read it as a range for now, not a number.' }] : []),
    { t: 'Ownership', ...says(by['Ownership (GPP, cash)'], 'Beats TFFB'), v: 'For GPPs, about as close as TFFB\u2019s. For cash, no better than a simple curve.', a: 'Use it for who is popular, not for exact shares.' },
    { t: 'Your lineup on paper', s: 'Not proven', c: 'var(--dim)', v: eg && has(eg[0]) && has(eg[1]) ? `Projected ${sg(eg[0])} against the field, scored ${sg(eg[1])}.` : 'No standings saved for this week.', a: 'It says how you built, not how you will finish.' }];
  const nextW = Array.from({ length: here }, (_, i) => i + 1).find((k) => k > w && (k === here || closed(k))), isNext = nextW === here && !closed(here);
  return { ...root, cz: { ...base, big: usd(W.net), s1: `Week ${w}, ${plural(W.n, 'entry')} for $${W.fee.toFixed(0)}`, head, sub, one: one1, hasOne: !!one1, rows, more: C.length > 12 && !past.all, moreT: 'Show all ' + C.length, goM: () => set1({ all: true }), noRows: !C.length,
    noRowsT: W.h[0] + W.h[1] + W.h[2] ? 'Only head-to-heads this week, so there is no cash line to measure.' : 'Every contest this week cost $1 or less, so there is nothing to measure. Color Wars is below.',
    hasH: W.h[0] + W.h[1] + W.h[2] > 0, h2: `Head-to-heads: won ${W.h[0]}, lost ${W.h[1]}${W.h[2] ? ', tied ' + W.h[2] : ''}, ${usd(W.h[3])}`, small: W.small ? (W.small === 1 ? '1 entry' : W.small + ' entries') + ' of $1 or less left out here. Their money is in the total.' : '',
    need: bare > 0 && recent, needT: plural(bare, 'entry') + (bare === 1 ? ' has' : ' have') + ' no cash line.', late: bare > 0 && !recent, lateT: plural(bare, 'entry') + (bare === 1 ? ' has' : ' have') + ' no cash line, and DraftKings keeps standings for only about two weeks.',
    dec, hasD: dec.length > 0, decT: `You had ${W.dec.filter((d) => d.w === 'cash').length} of the ${dec.length}`, sw: W.sw.filter((z) => z.s < 0).slice(0, 2).map((z) => ({ t: `You played ${z.a} (${z.ap.toFixed(1)}), not ${z.b} (${z.bp.toFixed(1)})`, d: sg(z.s), n: 'in ' + plural(z.n, 'contest') })),
    ov, hasO: ov.length > 0, ovT: ov.length ? sg(W.ov.reduce((a, o) => a + o.d, 0) / ov.length) + ' a lineup' : '', ovS: vs.overrides ? `Season: your changes gained ${vs.gain.toFixed(0)} points and lost ${Math.abs(vs.loss).toFixed(0)}, about ${sg(gained / vs.overrides)} a lineup. ${cap(vs.weeks)} ${vs.weeks === 1 ? 'week is' : 'weeks are'} too few to call.` : '',
    won, hasW: won.length > 0, hasPl: !!W.pool, pl: W.pool ? `${W.pool[1]} of your ${W.pool[0]} pool players beat their projection (${share(W.pool[1] / W.pool[0])}).${W.pool[2] ? ` You left out ${W.pool[2]} of the tool\u2019s favorites, and ${W.pool[3]} of them did.` : ''}` : '', num, mon, hasMon: mon.length > 0, noMon: !mon.length, monT: `${usd(W.net)} in all. The split by contest type is saved when a week is closed.`, bkN: has(bt) && Math.abs(off) > 0.02, bkT: `Your Bankroll tab has ${usd(bt)}, ${cash2(off)} ${off > 0 ? 'more' : 'less'} than DraftKings\u2019 history. Check what you typed for Week ${w}.`,
    toBank: go1('more', { tab: 'Bankroll' }), toCon: go1('more', { tab: 'Contests' }), toGl: go1('more', { tab: 'Glossary' }),
    ex: W.ex.map((q) => ({ n: q.n, m: (q.m * 100).toFixed(0), f: Math.min(99.5, q.f * 100).toFixed(1), mt: share(q.m) })), hasE: W.ex.length > 0,
    dc: W.dc.map((d) => ({ ...decision(d), v: [decision(d).v, d.in && (d.in === d.o ? 'You went back to him in the end.' : `You played ${d.in} in the end.`), d.r ? 'Your reason: ' + lower(REASONS[d.r] || d.r) + '.' : 'No reason saved.'].filter(Boolean).join(' '), p: [] })), hasDc: W.dc.length > 0,
    hasNx: !!nextW, nxT: isNext ? `Week ${here} is next` : 'Next closed week', nxB: isNext ? 'Go to Lock' : `Week ${nextW}`, nxG: isNext ? () => show('lock') : () => { pick(nextW)(); top(); } } };
}

// -- More: eight tabs, each one thing he goes looking for
const TABFONT = '600 14.5px "Instrument Sans",';
const MTABS = ['Builds', 'Contests', 'Bankroll', 'Leagues', 'Usage', 'Sources', 'Glossary', 'Run'];
const RULES = [['Always use', 'Bijan Robinson', 'In every lineup. Start with "cash:" or "gpp:" for one kind.'], ['Never use', 'cash: Flournoy', 'Left out of every lineup.'], ['Adjust', 'Nabers +2', 'Your own number for a player: +2, \u221215% or 24.'],
  ['Ownership', 'Jeanty 60%', 'Your own guess at how popular he will be.'], ['Max exposure', 'Jeanty 50%', 'The most lineups one player can be in.'], ['Stack rules', 'NYG: no bring-back', 'Who goes with each quarterback.'], ['Build rules', 'min unique 2', 'How different the lineups must be.'], ['Builds wanted', 'gpp 10', 'How many of each kind to make.']];
// his own plan for the week's GPPs (2026-12-30)
const PLAN = [['3 Hundos at $10', 'Single entry, 100 players, 10% rake. One lineup in each.', '$30'], ['One 3-max at $3 to $5', 'Under 3,000 entries, best at 1,000 to 1,500. All three lineups.', '$9 to $15'], ['Small single entries, if you want', '100 to 1,000 entries, like a $5 Huddle. One lineup in each.', 'Optional']];
const KNOWN = { 'SE GPP': 'Single-entry GPP', H2H: 'Head-to-head', 'N-max, max not in name': 'Other multi-entry', '3-max/5-max': '3-max and 5-max', 'Other Classic GPP': 'Other GPP' };
const GLOSS = [['Value', 'How many points he projects above what his salary usually buys at his position.', 'The plain measure of a good price'], ['Points (CalPts)', 'Your projection sources, corrected by how each one has done this season.', 'Closer than TFFB most weeks. About level with Sleeper and FantasyPros.'],
  ['Cash own, GPP own', 'The share of lineups expected to have him, in double-ups and in tournaments.', 'GPP about as good as TFFB\u2019s. Cash no better than a simple curve.'], ['Range', 'A bad day to a good one: he lands below it one time in five, above it about one in seven.', 'Modeled from past misses'],
  ['Boom', 'The chance he scores four points or more per $1,000 of salary.', 'Modeled from past misses'], ['Bust', 'The chance he scores under two points per $1,000 of salary.', 'Modeled from past misses'], ['Pace score', 'One game\u2019s pace and scoring setup, 1 to 5, from TFFB.', 'Context, not in any projection'],
  ['Flex value', 'One salary line for RB, WR and TE together, so you can compare them for FLEX.', 'New, not tested on results yet'], ['Top 1%', 'How often a lineup with this stack lands in the best 1% of simulated GPPs. Average is 1%.', 'Not proven'], ['Expected', 'Where your lineup\u2019s projected points ranked in that contest before the games.', 'Arithmetic'],
  ['WOPR', 'His share of the team\u2019s targets and air yards in one number. Above 0.5 is a lead receiver.', 'Describes the past, not a projection'], ['EPA', 'How much a play changes the points a team should score. Zero is an average play.', 'Describes the past, not a projection'],
  ['Average without ESPN', 'The plain average of TFFB, Sleeper and FantasyPros.', 'Arithmetic'],
  ['Leverage', 'Where his ceiling ranks at his position, less where his ownership does. Plus means a good ceiling few people have.', 'Not proven'], ['Usage against price', 'His workload against what players at his salary usually get. Zero is normal for the price, +1 is clearly more work, +2 is rare.', 'Not proven']];
const SIGNALS = [[/^R6 /, ''], [' (any R6 signal)', ''], ['Proj \u25bc', 'Projection likely too high'], ['Proj \u25b2', 'Projection likely too low'], ['USAGE\u2193', 'Usage falling'], ['USAGE\u2191', 'Usage rising'], ['FADE\u2193', 'Fade'], ['INJ+ confirmed', 'Helped by an injury'], ['Props \u25b2 ', 'Props higher '], ['Props \u25bc ', 'Props lower ']];
const SHELF = [['DraftKings salaries', ['draftkings']], ['TFFB projections', ['projections']], ['FantasyPros, ESPN and Sleeper projections', ['fantasypros', 'espn', 'sleeper']], ['Odds', ['nfl_odds']], ['Player props', ['odds_props']], ['Injuries and depth charts', ['nflverse_injuries', 'nflverse_depth']],
  ['Usage, snaps, play by play', ['usage', 'usage_weeks', 'snaps', 'pbp', 'ffopportunity']], ['Matchups, schedule and pace scores', ['tffb_gps', 'sos_qb', 'sos_rb', 'sos_wr', 'sos_te', 'sos_dst', 'nflverse_games', 'team_weeks', 'player_log']], ['Weather', ['weather']], ['Everything put together', ['edge']]];
const ERRANDS = [['Every week', [['Sync', 'Salaries, projections, odds, injuries.', 'dfs sync'], ['Build me lineups', 'Cash and GPP lineups from your pool.', 'dfs lineups suggest'], ['Record my entries', 'Reads the entries file you download from DraftKings.', 'dfs entries record'], ['Start the next week', 'Makes the new week from a copy of your sheet. Needs the copy\u2019s link.', 'dfs week new']]],
  ['Sunday', [['Final sync', 'The last sync before lock. Safe after games start.', 'dfs sync', { live: true }], ['Late swap', 'Rechecks every lineup with the latest injuries.', 'dfs lineups late-swap', { refresh_injuries: true }]]],
  ['Tuesday', [['Close the week', 'Scores the week and rebuilds Close.', 'dfs week close', { research: true }], ['I fixed a bet', 'Reads your Bankroll tab again. Nothing is rescored.', 'dfs week close', { money_only: true, research: false }]]],
  ['Season-long', [['Season sync', 'All four leagues.', 'dfs season sync'], ['Check my lineups', 'Anyone out, on a bye or questionable.', 'dfs season check'], ['Find me trades', 'The best ideas in each league.', 'dfs season trades', { all_leagues: true }]]]];

// rules he typed and has not saved yet, kept in this browser so a reload does not lose them
const draftKey = () => `dfs-rules-${shell.week.season}-${shell.week.week}-${shell.week.slate}`;
function keepDraft() {
  try { if (Object.keys(past.draft).length) localStorage.setItem(draftKey(), JSON.stringify({ draft: past.draft, was: past.was, sent: past.sent })); else localStorage.removeItem(draftKey()); } catch (e) { /* private window: it lasts as long as the page */ }
}
function findDraft() {
  if (past.found) return;
  past.found = true;
  try { const kept = JSON.parse(localStorage.getItem(draftKey())); if (kept) { past.draft = { ...kept.draft, ...past.draft }; past.was = { ...kept.was, ...past.was }; past.sent = { ...kept.sent, ...past.sent }; } } catch (e) { /* unreadable: start from the sheet */ }
  settled();
}

// a line the sheet already has, saved just before a reload, is no draft: the next edit starts from what the sheet says
const settled = () => { const B = shell.week.builds.rules || {}; for (const t of Object.keys(past.draft)) if (past.draft[t] === B[t]) { delete past.draft[t]; delete past.was[t]; } keepDraft(); };
async function saveRules() {
  if (past.saving) return;
  const B = shell.week.builds;
  settled();
  const todo = Object.entries(past.draft).filter(([k, v]) => v !== B.rules[k]);
  if (!todo.length) { toast('Nothing has changed.'); return; }
  past.saving = true; past.bad = {}; redraw();
  const mine1 = { ...past.sent };
  past.sent = Object.fromEntries(todo); keepDraft();
  for (const [label, text] of todo) {
    try {
      const write = (was) => post('/api/rules', { label, was, text });
      // the sheet holds what an earlier save here put there, whose answer a reload lost: that is not his change
      const r = await write(past.was[label]).catch((e) => { const at = ((e.body || {}).current || {})[label]; if (has(at) && at === mine1[label]) return write(at); throw e; });
      B.rules[label] = past.was[label] = r.text; if (past.draft[label] === text) delete past.draft[label];
    } catch (e) {
      if (leaving) { past.saving = false; return; } // he is leaving the page: the sheet did not refuse it
      const now = e.body && e.body.current; // he changed it on the sheet: show that, and keep what he typed here
      if (now && has(now[label])) { B.rules[label] = past.was[label] = now[label]; past.bad[label] = `Your sheet now says "${now[label] || 'nothing'}". Save again to replace it.`; } else past.bad[label] = e.message;
    }
  }
  past.saving = false; past.sent = {}; keepDraft(); redraw();
  toast(Object.keys(past.bad).length ? 'Some rules were not saved.' : 'Saved on your Suggested tab. Your next build uses them.');
}

function buildsTab(C0) {
  findDraft();
  const B = shell.week.builds, L = B.last, pools = (k) => ALL.filter((x) => markOf(x) === k).length, c = pools('C'), g = pools('G');
  const nine = (k, names) => k.map((id, i) => (id && BY['p' + id]) || { n: names[i], sn: names[i], lost: 1 }), nm = (x) => (x.lost ? x.n : sn(x));
  const all = L ? L.l.map((z) => ({ ...z, x: nine(z.k, z.names) })) : [];
  const builds = all.map((z, i) => {
    const like = all.slice(0, i).find((q) => q.names[0] === z.names[0] && q.cash === z.cash), d = like ? z.names.filter((n) => !like.names.includes(n)).length : 0;
    return { t: z.t, v: like ? `${nm(z.x[0])} again, ${plural(d, 'player')} different from ${like.t}` : z.cash ? 'Highest points from your cash pool' : `${nm(z.x[0])} at quarterback`, p: has(z.p) ? z.p.toFixed(1) : '\u2013', n: z.x.map(nm).join(', ') };
  });
  const gone = (x) => x.lost || BAD[x.q], T = B.cash, tc = T ? nine(T.k, T.names).map((x, i) => {
    const call1 = x.lost ? '' : detail(x).cl[0], out = gone(x);
    return { s: (T.slots[i] || '').replace(/(RB|WR)\d/, '$1'), n: nm(x), c: x.lost ? 'Not on this slate' : BAD[x.q] ? upper(BAD[x.q]) : { CORE: 'Core play', PLAY: 'Play', AVOID: 'Fade' }[call1] || 'Neutral', cc: out ? 'var(--dn)' : call1 === 'CORE' ? 'var(--up)' : call1 === 'AVOID' ? 'var(--mb)' : 'var(--dim)',
      p: x.lost ? '\u2013' : x.c.toFixed(1), v: x.lost ? '' : money(x.s), go: x.lost ? runIt('dfs lineups suggest') : () => board.openPlayer(x) };
  }) : [];
  const likely = (kind) => {
    const l = B.field[kind], pk = kind === 'cash' ? 'C' : 'GC'; // a GPP may use anyone in his pool
    if (!l) return { has: false, none: true, l: [] };
    const rows = l.map(([s, id, n, o]) => { const x = BY['p' + id]; return { s, n: x ? sn(x) : n, o: o + '%', w: Math.min(100, o), sl: x ? x.s : 0, on: !!x && pk.includes(markOf(x) || '-'), m: [x && STATUS[x.q], x && pk.includes(markOf(x) || '-') ? 'In your pool' : ''].filter(Boolean).join(', '), c: x ? ownHue(o) : 'var(--dim)', go: x ? () => board.openPlayer(x) : nothing }; });
    const sum = rows.reduce((a, q) => a + q.sl, 0), inn = rows.filter((q) => q.on).length;
    return { has: true, none: false, l: rows, s: money(sum), o: l.reduce((a, q) => a + q[3], 0) + '%', p: inn ? `${upper(lower(WORDS[inn] || inn))} of these nine ${inn === 1 ? 'is' : 'are'}` : 'None of these nine are' };
  };
  const ro = shell.week.sheet.closed, unsaved = (t) => !ro && !past.saving && !!B.rules && has(past.draft[t]) && past.draft[t] !== B.rules[t], rules = RULES.map(([t, ph, v]) => ({ t, ph: 'For example: ' + ph, v: past.bad[t] || (unsaved(t) ? `Not saved yet. Your sheet has ${B.rules[t] ? `\u201c${B.rules[t]}\u201d` : 'nothing here'}.` : v), vc: past.bad[t] || unsaved(t) ? 'var(--mb)' : 'var(--dim)', val: !ro && has(past.draft[t]) ? past.draft[t] : B.rules ? B.rules[t] : '', inp: (e) => { if (!has(past.draft[t])) past.was[t] = B.rules[t]; past.draft[t] = e.target.value; delete past.bad[t]; keepDraft(); redraw(); } }));
  const onL = ((shell.week.lock || {}).lineups || []).length > 0;
  return { bdN: !L, bdY: !!L, onL, bdT: onL ? 'The tool has not built this week' : 'No lineups for this week yet', tcY: !!T, np: c + g ? `Your cash pool has ${plural(c, 'player')} and your GPP pool has ${g}. The tool builds from those players only.` : 'Your pool is empty. Pick players on Build first: the tool builds from your pool only.', builds, bAt: L ? `round ${L.round}, built ${L.at}` : '',
    tc, build: runIt('dfs lineups suggest'), rules, hasR: !!B.rules, noR: !B.rules, noRT: shell.week.sheet.read ? 'Your sheet has no rules box yet. Run the setup once and it shows up here.' : 'Your sheet could not be read, so your rules cannot be shown or changed here.', noRB: shell.week.sheet.read ? 'Set it up' : 'Open the sheet',
    fixR: shell.week.sheet.read ? runIt('dfs setup suggested-controls') : toSheet, save: saveRules, saveT: past.saving ? 'Saving' : 'Save rules', saveOk: !ro, saveNo: ro, fc: likely('cash'), fg: likely('gpp'), toLock: () => show('lock'), toBuild: () => show('build') };
}

function contestsTab(C0) {
  const RM = 90, R = C0.record, line = (r) => {
    const q = past.yr ? r.s : r.a, v = q.roi, se = q.se, at1 = (z) => (cl((z + RM) / (2 * RM)) * 100).toFixed(1), sure = has(v) && has(se) && Math.abs(v) > 2 * se && q.weeks >= 5 && q.n >= 30;
    return { t: KNOWN[r.f] || r.f, n: q.n, rk: has(r.rake) ? Math.round(r.rake * 100) + '%' : '\u2013', ...fromMid(has(v) ? Math.max(-RM, Math.min(RM, v)) : 0, RM), c: !has(v) ? 'transparent' : sure ? (v > 0 ? 'var(--up)' : 'var(--dn)') : '#7d8694',
      a: has(se) && has(v) ? at1(v - 2 * se) : 50, aw: has(se) && has(v) ? (at1(v + 2 * se) - at1(v - 2 * se)).toFixed(1) : 0, v: has(v) ? (v > 0 ? '+' : v < 0 ? '\u2212' : '') + Math.abs(v).toFixed(0) + '%' : '\u2013', m: q.n ? usd(q.net, 0) : '\u2013', mc: sure ? upDown(q.net) : 'var(--nm)',
      w2: !q.n ? 'None this season' : sure ? (v > 0 ? 'Winning' : Math.abs(v) > 3 * se ? 'Losing, more than bad luck' : 'Losing, probably not just luck') : q.weeks < 5 || q.n < 30 ? 'Too few to say' : 'Could be luck' };
  };
  const inn = !!(ofLock() && ofLock().entered), h2 = R.h2h;
  // how the best lineups differ from the rest, and how his own score does against one opponent
  const as = (v, k) => (k === 'money' ? money(Math.round(v)) : Math.round(v * 100) + '%'), wn = C0.wins.rows.map(([t, a, b, k]) => ({ t, a: as(a, k), b: as(b, k), bar: k !== 'money', d: k === 'money' ? '' : sg(Math.round(a * 100) - Math.round(b * 100), 0), aw: k === 'money' ? 0 : Math.min(100, a * 100 / (k === 'sum' ? 2 : 1)).toFixed(0), bw: k === 'money' ? 0 : Math.min(100, b * 100 / (k === 'sum' ? 2 : 1)).toFixed(0) }));
  const hb = C0.wins.bands.map(([t, n, v]) => ({ t, n, v: Math.round(v * 100) + '%', w: (v * 100).toFixed(0), c: v >= 0.5 ? 'var(--up)' : 'var(--dn)' }));
  return { wn, hasWn: wn.length > 0, wnT: `${C0.wins.contests} large GPPs you entered`, hb, hasHb: hb.length > 0, ct: R.ct.map(line).filter((r) => r.n).sort((a, b) => b.n - a.n), sz: R.sz.map(line), yrT: past.yr ? 'This season' : 'Since ' + R.since, yrB: past.yr ? `Show since ${R.since}` : 'Show this season', yrG: () => set1({ yr: !past.yr }),
    plan: PLAN.map(([t, v, m]) => ({ t, v, m })), wk: shell.week.week, recT: inn ? 'Your entries are recorded. Entered more? Download the file again.' : 'No entries recorded yet. After you enter on DraftKings, download your entries file.', rec: () => files.click(),
    hasDuel: h2.regular.games + h2.other.games > 0, hr: `${h2.regular.wins} and ${h2.regular.losses}`, hrc: h2.regular.wins < h2.regular.losses ? 'var(--dn)' : 'var(--ink)', ho: `${h2.other.wins} and ${h2.other.losses}`, avoid: () => askClaude('Which head-to-head regulars should I avoid, and what is my record against each?') };
}

function bankTab(C0) {
  const B = C0.bank;
  if (!B) return { hasB: false, noB: true };
  const cur = B.cur, N = cur.length, v0 = (v) => v || 0, sum = (k) => cur.reduce((a, q) => a + v0(q[k]), 0), run = (f) => { let t = 0; return cur.map((q) => (t += f(q))); };
  const LN = [['All together', (q) => v0(q[1]) + v0(q[2]) + v0(q[3]), '#f2f5fa', 3.5], ['DFS', (q) => v0(q[1]), '#ff8f88', 2.5], ['Betting', (q) => v0(q[2]), '#7ddba9', 2.5], ['Promos, other', (q) => v0(q[3]), '#8a93a1', 2.5]].map(([t, f, c, w]) => ({ t, c, w, r: run(f) }));
  const every = LN.flatMap((l) => l.r), top1 = Math.max(20, ...every), low1 = Math.min(-20, ...every), step = [25, 50, 100, 200, 250, 500, 1000].find((s) => (top1 - low1) / s <= 5) || 2000, HI = top1 * 1.08 + 10, LO = low1 * 1.08 - 10, BH = 300, y = (v) => (HI - v) / (HI - LO) * BH;
  const ticks = [];
  for (let v = Math.ceil(LO / step) * step; v <= HI; v += step) ticks.push(v);
  const X = (i) => i * 100 + 50, thin = 'vector-effect="non-scaling-stroke"', line = (v, a, w) => `<path d="M0 ${y(v).toFixed(1)}H${N * 100}" stroke="#ffffff" stroke-opacity="${a}" stroke-width="${w}" ${thin}/>`;
  const chart = 'url("data:image/svg+xml,' + encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${N * 100} ${BH}" preserveAspectRatio="none">${ticks.filter((v) => v).map((v) => line(v, 0.07, 1)).join('')}${line(0, 0.9, 2)}${[...LN].reverse().map((l) =>
    `<path d="${l.r.map((v, i) => (i ? 'L' : 'M') + X(i) + ' ' + y(v).toFixed(1)).join('')}" fill="none" stroke="${l.c}" stroke-width="${l.w}" stroke-linejoin="round" stroke-linecap="round" ${thin}/>`).join('')}</svg>`) + '")';
  // the four names at the right edge, pushed apart where the lines end close together
  const ends = LN.map((l) => ({ t: l.t, c: l.c, y: y(l.r[N - 1]) - 18, v: usd(l.r[N - 1], 0) })).sort((a, b) => a.y - b.y);
  ends.forEach((e, i) => { if (i) e.y = Math.max(e.y, ends[i - 1].y + 38); });
  const over = Math.max(0, ends[ends.length - 1].y + 36 - BH);
  const added = cur.map((q, i) => (i && has(q[4]) && has(cur[i - 1][4]) ? q[4] - cur[i - 1][4] - v0(q[1]) - v0(q[2]) - v0(q[3]) : null)), won = sum(1) + sum(2) + sum(3), cell = (v) => (Math.abs(v0(v)) < 0.5 ? '\u2013' : (v > 0 ? '+' : '\u2212') + Math.abs(v).toFixed(0));
  const btab = [['DFS', (q) => q[1], usd(sum(1)), '#ff8f88'], ['Betting', (q) => q[2], usd(sum(2)), '#7ddba9'], ['Promos, other', (q) => q[3], usd(sum(3)), '#8a93a1'], ['Money added', (q, i) => added[i], '', 'transparent'], ['Balance', (q) => q[4], has(B.bankroll) ? cash2(B.bankroll) : '\u2013', 'transparent']]
    .map(([t, f, s, c], k) => ({ t, s, c, bw: k === 4 ? 650 : 400, l: cur.map((q, i) => { const v = f(q, i); return { v: k === 4 ? (has(v) ? v.toFixed(0) : '\u2013') : has(v) ? cell(v) : '\u2013', c: k === 4 ? 'var(--ink)' : !has(v) || Math.abs(v) < 0.5 ? 'var(--mut)' : k === 0 ? upDown(v) : 'var(--nm)' }; }) }));
  const wk = cur.map((q, i) => { const [n, day] = String(q[0]).split(' '); return { t: day || n, i: i + 2, al: day ? `Open Week ${n} (${day} slate)` : `Open Week ${n}`, go: go1('close', { w: Math.min(+n, shell.week.week), all: false }) }; });
  const dfs = sum(1), rest = sum(2) + sum(3), yrs = C0.record.yr, ym = Math.max(50, ...yrs.map((q) => Math.abs(q[1]))), did = (v, what) => `${what} ${v >= 0 ? 'made' : 'lost'} ${cash2(v)}.`, known = has(B.budget) && has(B.cost) && B.budget > 0;
  return { hasB: true, noB: false, NC: N, NE: N + 2, NL: N + 2, now: has(B.bankroll) ? cash2(B.bankroll) : '\u2013', up: `${won >= 0 ? 'Up' : 'Down'} ${cash2(won)} on the season`, why: did(dfs, 'DFS') + ' ' + did(rest, 'Betting and promos'), chart, btab, wk, ends: ends.map((e) => ({ ...e, y: (e.y - over).toFixed(0) })), tk: ticks.map((v) => ({ t: v ? usd(v, 0) : '$0', y: (y(v) - 9).toFixed(0) })),
    hasBu: known, noBu: !known, sp: known ? cash2(B.cost) : '', bu: known ? '$' + B.budget.toFixed(0) : '', pw: known ? Math.min(100, B.cost / B.budget * 100).toFixed(1) : 0, wkT: known ? `Your Bankroll tab has ${cash2(B.cost)} spent so far. ${has(B.budget_left) ? (B.budget_left < 0 ? `That is ${cash2(B.budget_left)} over your weekly budget` : `${cash2(B.budget_left)} of your weekly budget is left`) : ''}${has(B.budget_left) ? '.' : ''}${has(B.season_left) ? ` You have ${share(B.season_left)} of your season budget left.` : ''} Your GPP plan takes $39 to $45 of it.` : '',
    toCon: () => { set1({ tab: 'Contests' }); window.scrollTo(0, 0); }, toSheet, yr: yrs.map(([t, v, fee, n]) => ({ t, v: usd(v, 0), c: upDown(v), ...fromMid(v, ym), n: `${n} entries, $${Math.round(fee).toLocaleString('en-US')} in` })) };
}

function leaguesTab(C0) {
  const L = C0.leagues, sync1 = runIt('dfs season sync');
  if (!L) return { hasL: false, noL: true, lgS: sync1 };
  const days = L.at ? Math.floor((Date.now() - Date.parse(L.at)) / 864e5) : 0, when = L.at ? new Date(L.at).toLocaleDateString('en-US', { month: 'long', day: 'numeric' }) : '', old = days > 8, wks = Math.round(days / 7);
  const clean = (s) => s.replace(/^SWAP /, '').replace(/^LOOK /, '').replace(' (ESPN)', '').replace(/^([^:]*: [^:]*): check/, '$1, so check').replace(' -> start ', '. Start ');
  const lg = L.l.map((q) => {
    const pk = q.pickup, id = q.trade, bid = pk[2] ? pk[2].split(';')[0].replace(' to win', '').replace(/\$(\d+)-(\d+)/, (z, a, b) => (a === b ? '$' + a : `$${a} to $${b}`)).replace(/ \(.*/, '') : '', out = shell.week.players.filter((x) => BAD[x.status] && (id[0] + ' ' + (id[1] || '')).includes(x.name)); // the whole slate: the board drops a player who is out
    return { t: q.t, team: q.team, od: upper(q.odds.replace(/, last man/, '. Last man')), nd: q.needs ? 'Weakest at ' + q.needs.replace(/ -([\d.]+)\/wk \(#(\d+)\)/, ', $1 points a week short (ranked $2)') : '', al: q.alerts.map((a) => ({ c: a.startsWith('SWAP') ? 'var(--dn)' : 'var(--mb)', t: clean(a) })), fine: !q.alerts.length && !old,
      pu: pk[0] ? upper(pk[0]) : 'None worth it', pv: bid ? 'Bid ' + bid : '', tr: id.length > 2 ? `${upper(id[0])}, get ${id[1].replace(/^get /, '').replace(/ \(you (add|drop).*$/, '')}, ${id[2]}${alsoDo(id[1])}` : 'None worth it', bad: out.map((x) => `${x.name} is ${BAD[x.status]} this week.`).join(' ') };
  });
  return { hasL: true, noL: false, lg, lgS: sync1, ageT: old ? (wks > 1 ? `${upper(lower(WORDS[wks] || String(wks)))} weeks old.` : 'Over a week old.') : 'Up to date.', ageC: old ? 'var(--mb)' : 'var(--up)', ageV: old ? `Your leagues last synced on ${when}, so treat everything below as out of date.` : `Your leagues last synced on ${when}.` };
}

function sourcesTab(C0) {
  const have = Object.fromEntries(shell.week.sources.map((s) => [s.name, s])), un = C0.unmatched.filter(Boolean), odds = C0.odds, looked = [], ok = [];
  const say1 = { failed: 'Failed', old: 'Not updated', pending: 'Not published yet' }, rest = shell.week.sources.filter((s) => !SHELF.some(([, l]) => l.includes(s.name))).map((s) => [sourceName(s.name), [s.name]]);
  for (const [t, names] of [...SHELF, ...rest]) {
    const l = names.map((n) => have[n]).filter(Boolean), wrong = l.filter((s) => s.state !== 'ok'), last1 = l.find((s) => s.at);
    if (!l.length) continue;
    if (!wrong.length) { ok.push({ c: 'var(--up)', t, s: last1 ? last1.at : '', v: '', b: '', go: nothing }); continue; }
    const s = wrong[0], props = s.name === 'odds_props', which = l.length > 1 ? wrong.map((z) => sourceName(z.name)).join(', ') + '. ' : '';
    looked.push({ c: s.state === 'failed' ? 'var(--dn)' : 'var(--mb)', t, s: props && s.state !== 'failed' ? `Last pulled ${s.at}` : say1[s.state] + (s.state === 'old' ? ` since ${s.at}` : ''),
      v: props && s.state !== 'failed' ? `They come once a week, on your first sync on Saturday.${odds && has(odds.remaining) ? ` ${odds.remaining} credits left.` : ''}` : which + ((s.state === 'failed' && s.at ? `What you see is from ${s.at}. ` : '') + s.error || (s.state === 'pending' ? 'It fills in on a later sync.' : 'The numbers from it may be out of date.')), b: props ? 'Pull now' : 'Sync again', go: runIt('dfs sync', props ? { props: true } : undefined) });
  }
  if (un.length) looked.push({ c: 'var(--mb)', t: 'FantasyPros names', s: `${un.length} not matched`, v: `${un.join(', ')}. ${un.length === 1 ? 'That player\u2019s' : 'Their'} points use the other sources.`, b: 'Ask Claude', go: () => askClaude(`These players have no FantasyPros match: ${un.join(', ')}. Are they missing from FantasyPros, or is it a name we should fix?`) });
  const n = looked.length;
  return { src: [...looked, ...ok], srcB: runIt('dfs sync'), srcT: n ? `${lower(WORDS[n] || String(n))} to look at, the rest are fine` : ok.length ? 'all up to date' : '', noSrc: !n && !ok.length };
}

function glossaryTab(C0) {
  const top1 = Math.max(3, ...C0.sig.map((q) => Math.abs(q[2] || 0))), proven = C0.sig.filter((q) => q[3] === 'Proven').length;
  return { where: PLACES.map(([t, l]) => ({ t, l: l.map(([n, v, , go]) => ({ n, v, go })) })), gl: GLOSS.map(([t, v, s]) => ({ t, v, s })), hasSig: C0.sig.length > 0, sigs: C0.sig.map(([t, n, v]) => ({ t: SIGNALS.reduce((s, [a, b]) => s.replace(a, b), t), n, ...fromMid(v || 0, top1), c: '#8a93a1', v: sg(v) })),
    sigT: (proven ? `${WORDS[proven] || proven} of these ${proven === 1 ? 'is' : 'are'} proven.` : 'None of these is proven, so none of them changes a projection.') + ' Use them as a reason to look closer.' + (C0.sigWeek ? ` Scored through Week ${C0.sigWeek}.` : '') };
}

const runTab = () => ({ run: ERRANDS.map(([h1, l]) => ({ h: h1, l: l.map(([t, v, command, values]) => ({ t, v, go: runIt(command, values) })) })), allRun: () => open({ kind: 'run' }),
  old: shell.week.more.map((g) => ({ t: g.title, l: g.links.map((l) => ({ t: l.label, u: current(l.view) })) })) });
const TABS = { Builds: buildsTab, Contests: contestsTab, Bankroll: bankTab, Leagues: leaguesTab, Usage: usageTab, Sources: sourcesTab, Glossary: glossaryTab, Run: runTab };

function moreValues() {
  const t = past.tab, LW = lane(), tight1 = !!shell.panel, pad = LW < 900 ? 18 : 32;
  let l = 3;
  const tabs = MTABS.map((k) => { const w = Math.ceil(wide(k, TABFONT)) + pad, z = { t: k, w, l, on: k === t, fg: k === t ? 'var(--ink)' : 'var(--dim)', go: () => { set1({ tab: k }); if (window.scrollY > 60) window.scrollTo(0, 0); } }; l += w; return z; });
  return { LW, sp: ' ', g2: tight1 ? 'minmax(0, 1fr)' : 'repeat(2, minmax(0, 1fr))', tabs, at: tabs.find((z) => z.on), mz: { ...Object.fromEntries(MTABS.map((k) => [k, k === t])), ...TABS[t](past.data) } };
}

function drawSeason() {
  const box = $('main');
  $('sub').hidden = true;
  if (past.stamp !== shell.week.stamp) readSeason();
  if (!past.data) {
    box.replaceChildren(h('div', { cls: 'card empty' }, past.wrong ? [h('b', null, 'Your season could not be read.'), h('span', null, past.wrong), h('button', { type: 'button', cls: 'chip', on: { click: readSeason } }, 'Try again')] : [h('b', null, 'Reading your season'), h('span', null, 'A couple of seconds the first time.')]));
    return;
  }
  if (seasonBox.parentNode !== box) box.replaceChildren(seasonBox);
  const close = shell.view === 'close';
  closeBox.hidden = !close; moreBox.hidden = close;
  staleBox.hidden = !past.wrong;
  if (past.wrong) staleBox.replaceChildren(h('span', null, `Your season could not be read again, so these are the numbers from before. ${past.wrong}`), h('button', { type: 'button', cls: 'chip', on: { click: readSeason } }, 'Try again'));
  if (close) fill('close', closeBox, closeValues()); else fill('more', moreBox, moreValues());
}
const closeBox = h('div'), moreBox = h('div'), staleBox = h('div', { cls: 'card stale', role: 'status', hidden: true });
seasonBox.append(staleBox, closeBox, moreBox);
