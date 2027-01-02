// -- Lock: his lineups side by side, what needs him before kickoff, and who fits. A swap here is a plan: it is kept in
// this browser, listed until the Lineups tab has it, and never written to the sheet
const SLOT = ['QB', 'RB', 'RB', 'WR', 'WR', 'WR', 'TE', 'FLEX', 'DST'], CAP = 50000;
const BAD = { D: 'doubtful', OUT: 'out', IR: 'on injured reserve' };
// want / base: label -> nine keys (what he wants, and what the sheet held when he first changed it)
const swaps = { at: '', want: {}, base: {}, keep: {}, look: {}, was: {}, hist: [] };
const KEPT = ['want', 'base', 'keep', 'look', 'was'];
const lockBox = h('div', { id: 'lock' });
const ofLock = () => shell.week.lock;
const clockNow = () => ofLock().now + (Date.now() - readAt);

const planKey = () => `dfs-plan-${shell.week.season}-${shell.week.week}-${shell.week.slate}`;
const copyPlan = () => JSON.parse(JSON.stringify(Object.fromEntries(KEPT.map((k) => [k, swaps[k]]))));
function savePlan() {
  try { localStorage.setItem(planKey(), JSON.stringify(copyPlan())); } catch (e) { /* private window: the plan lasts until the tab closes */ }
}
function act(change) {
  swaps.hist.push(copyPlan());
  change();
  savePlan(); board.setState({});
}
function undo() {
  Object.assign(swaps, swaps.hist.pop());
  savePlan(); board.setState({});
}

// a player by key: on the charts, else from the week's own list, else only the name he typed
const GONE = new Map();
function at(k) {
  if (k === OPEN) return { n: 'Open spot', sn: 'Open', p: '', t: '', q: '', s: 0, c: 0, own: 0, g: 0, e: 1 };
  if (BY[k]) return BY[k];
  if (!GONE.has(k)) {
    const p = k[0] === 'p' ? byId(k.slice(1)) : null;
    GONE.set(k, p ? { id: p.id, n: p.name, sn: surname(p.name), p: p.pos, t: p.team, q: p.status, s: p.salary || 0, c: p.points || 0, own: p.own.cash, g: p.own.gpp }
      : { n: k.slice(1), sn: k.slice(1), p: '', t: '', q: '', s: 0, c: 0, own: null, g: null, lost: 1 });
  }
  return GONE.get(k);
}
const short = (x) => SN[key(x)] || x.sn;
const held = (l) => l.k.map((id, j) => (id ? 'p' + id : l.n[j] ? '?' + l.n[j] : OPEN));
// a lineup he has planned on keeps its players in the slots the plan was made on, whatever order this read has them in.
// A planned swap counts until either player's game starts; after that it is `late`: the lineup is what it was, until a read says otherwise
const asRow = (l, i) => {
  const want = swaps.want[l.t], sheet = want ? ordered(held(l), swaps.base[l.t] || want, want) : held(l), on = (k) => k !== OPEN && begun(at(k));
  const late = want ? units(sheet, want).filter((u) => u.some((j) => on(sheet[j]) || on(want[j]))) : [], k = want ? [...want] : sheet;
  for (const j of late.flat()) k[j] = sheet[j];
  return { t: l.mark ? `${l.t} ${l.mark}` : l.t, label: l.t, tab: l.tab && held(l.tab), mark: l.mark, cash: l.cash, x: l.x, i, sheet, k, late };
};
const mine = () => ofLock().lineups.map(asRow);
function dropPlan(label) {
  delete swaps.want[label]; delete swaps.base[label];
  for (const id of Object.keys(swaps.was)) if (id.startsWith(label + '|')) delete swaps.was[id];
}
// after every read: a planned swap that has been made is done; one on a lineup he changed otherwise is dropped, and said.
// What counts is the Lineups tab until the first game, then the entries he recorded
function settlePlan() {
  GONE.clear();
  const L = ofLock();
  if (!L) return;
  if (swaps.at !== planKey()) {
    for (const k of KEPT) swaps[k] = {};
    swaps.hist = []; swaps.at = planKey();
    try { const kept = JSON.parse(localStorage.getItem(swaps.at) || '{}'); for (const k of KEPT) if (kept[k] && typeof kept[k] === 'object') swaps[k] = kept[k]; } catch (e) { /* unreadable: start empty */ }
  }
  if (!L.live && !L.entered) return; // the tab could not be read, so these are an older sync's: his plan waits for a real read
  const plans = Object.fromEntries(Object.entries(swaps.want).map(([t, want]) => [t, { base: swaps.base[t] || want, want }]));
  const to = settlePlans(plans, L.lineups.map((l) => ({ t: l.t, k: held(l) })), { rest: L.rest.map((l) => ({ t: l.t, k: held(l) })), live: L.live, entered: L.entered });
  const was = swaps.was, before = JSON.stringify([swaps.want, swaps.base]), names = Object.keys(to.plans);
  swaps.want = Object.fromEntries(names.map((t) => [t, to.plans[t].want])); swaps.base = Object.fromEntries(names.map((t) => [t, to.plans[t].base]));
  swaps.was = Object.fromEntries(names.flatMap((t) => SLOT.map((_, j) => [t + '|' + j, was[to.from[t] + '|' + j]])).filter(([id, k]) => k && swaps.want[id.slice(0, id.lastIndexOf('|'))][id.slice(id.lastIndexOf('|') + 1)] === OPEN));
  if (JSON.stringify([swaps.want, swaps.base]) !== before) swaps.hist = [];
  // in his entries once games start, but on his tab for a lineup he has no entry for
  const onTab = (t) => !L.entered || L.rest.some((l) => l.t === t), told = [];
  for (const tab of [false, true]) {
    const lost = to.lost.filter((t) => onTab(t) === tab), done = to.done.filter((t) => onTab(t) === tab);
    if (lost.length) told.push(`${lost.join(', ')} changed ${tab ? 'on your sheet' : 'in your entries'} where you had planned a swap, so that swap is dropped.`);
    if (done.length) told.push(`${done.join(', ')}: your swap is ${tab ? 'on the sheet' : 'in your entries'}.`);
  }
  swaps.told = told.join(' ');
  if (swaps.told) toast(swaps.told);
  savePlan();
}
const pending = () => Object.keys(swaps.want).length > 0;

const game9 = (x) => ofLock().games[x.t];
const begun = (x) => { const g = !x.e && game9(x); return !!g && g.at <= clockNow(); };
// "4:25" for a game after the slate's first, with the day when it is another one
function later(x) {
  const g = game9(x), first = ofLock().first;
  if (!g || !first || g.at <= first) return '';
  const [day, ...time] = g.t.split(' ');
  return (ofLock().firstAt.startsWith(day) ? '' : day + ' ') + time.join(' ').replace(/ [ap]m$/, '');
}
const wordBy = (x) => { const g = game9(x); return !g ? 'Sync before lock to see.' : g.at - 54e5 > clockNow() ? `You will know by ${g.w}.` : `Inactives were due at ${g.w}. Sync to see.`; };
const spot = (x, j) => (SLOT[j] === 'FLEX' ? FX.includes(x.p) : SLOT[j] === x.p);
const spent = (l) => l.k.reduce((n, k) => n + at(k).s, 0);
const holding = (k) => mine().filter((l) => l.k.includes(k));
const listed = (ls) => (ls.length > 4 ? ls.length + ' of your lineups' : ls.map((l) => l.t).join(', '));
const inKind = (x, l) => { const m = markOf(x); return !!x.id && (l.cash ? m === 'C' : !!m); }; // a GPP lineup uses anyone in his pool
const ownOf = (x, l) => (l.cash ? x.own : x.g);
const exactOwn = (x, l) => ((x.ow || [])[l.cash ? 0 : 1]) ?? (ownOf(x, l) || 0); // a sum of rounded shares can be points off
const canPlay = (x) => !x.q && x.c > 0 && !begun(x) && !x.gone;
// did not practice in the newest report, and no game status to say so
const sat = (x) => !x.q && !!(byId(x.id) || {}).missed;
const poolName = (l) => (l.cash ? 'cash' : 'GPP');

// every change he plans: `putsOf` a lineup is its [slot, player] pairs, or nothing when it has no part in this
function change(ls, putsOf) {
  for (const l of ls) {
    const puts = putsOf(l), id = (j) => l.label + '|' + j;
    if (!puts.length) continue;
    const { k, from } = placed(swaps.want[l.label] || l.sheet, l.sheet, l.late, puts);
    const was = from.map((i) => (i < 0 ? '' : puts.some(([j]) => j === i) ? l.k[i] : swaps.was[id(i)])); // who left each open spot
    // the one who left this spot is in the lineup again: it is then whoever else left at his position
    const gone = SLOT.map((_, j) => swaps.was[id(j)]);
    was.forEach((z, j) => { if (z && k.includes(z)) was[j] = GROUPS.find((g) => g.includes(j)).map((i) => gone[i]).find((y) => y && !k.includes(y) && !was.includes(y)) || ''; });
    was.forEach((z, j) => { if (z) swaps.was[id(j)] = z; else delete swaps.was[id(j)]; });
    swaps.base[l.label] = swaps.base[l.label] || l.sheet;
    swaps.want[l.label] = k;
    if (k.every((z, i) => z === l.sheet[i])) { delete swaps.want[l.label]; delete swaps.base[l.label]; } // back to what the sheet has
  }
}
// the player who can go back into an open spot: the one taken out of it, unless he is in the lineup again or has started
const whoLeft = (l, j) => { const k = swaps.was[l.label + '|' + j]; return k && !l.k.includes(k) && !begun(at(k)) ? k : ''; };
const inFor = (out, to) => (l) => { const j = l.k.indexOf(out); return j < 0 ? [] : [[j, to]]; };
// the card he asked for, under the header; an open spot past the fourth has none, so the top of the page
const toCard = (id) => requestAnimationFrame(() => { const el = $('fix-' + id); if (el) el.scrollIntoView({ block: 'start', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' }); else scrollUp(); });
const scrollUp = () => window.scrollTo({ top: 0, behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
const putIn = (ls, out, to) => () => act(() => { change(ls, inFor(out, to)); delete swaps.look[out]; });
const putAt = (l, j, to) => () => act(() => change([l], () => [[j, to]]));
const takeOut = (ls, k) => () => { act(() => { change(ls, inFor(k, OPEN)); delete swaps.look[k]; delete swaps.keep[k]; }); toCard(Object.keys(swaps.was).find((id) => id.startsWith(ls[0].label + '|') && swaps.was[id] === k)); };
const lookAt = (k) => () => { act(() => { swaps.look[k] = 1; delete swaps.keep[k]; }); toCard(k); };
const leaveIn = (k) => () => act(() => { swaps.keep[k] = 1; delete swaps.look[k]; });
const hisPool = (x) => (markOf(x) === 'C' ? 'cash' : 'GPP'); // which one he is in
const unpool = (x) => () => setPool([[x, '']]);

// the players who fit one spot in every one of these lineups, best projected first
function whoFits(x, ls, j = null) {
  const room = Math.min(...ls.map((l) => x.s + CAP - spent(l))), slot = (l) => (j === null ? l.k.indexOf(key(x)) : j);
  const list = ALL.filter((z) => z.id !== x.id && canPlay(z) && z.s <= room && ls.every((l) => spot(z, slot(l)) && !l.k.includes(key(z)))).sort((a, b) => b.c - a.c);
  // his own pool's best is always among the four
  const top = list.slice(0, 4), pooled = list.find((z) => inKind(z, ls[0]));
  if (pooled && !top.includes(pooled)) top[3] = pooled;
  return { room, list, top };
}
// the lineups that hold him, split where one answer would not do: a FLEX takes more players than an RB spot, and one lineup
// may have the salary for someone better than all of them can share
function bySpot(x, ls) {
  const groups = new Map();
  for (const l of ls) { const s = SLOT[l.k.indexOf(key(x))]; if (!groups.has(s)) groups.set(s, []); groups.get(s).push(l); }
  return [...groups.values()].flatMap((g) => {
    const shared = whoFits(x, g).list[0], own1 = g.map((l) => whoFits(x, [l]).list[0]);
    return g.length > 1 && own1.some((z) => z && (!shared || z.c - shared.c >= 1)) ? g.map((l) => [l]) : [g];
  });
}
// the cheapest way to get a player into one lineup: who he replaces, or what he is short
function wayIn(x, l) {
  if (begun(x)) return { t: 'His game has started' };
  const room = CAP - spent(l), spots = l.k.map((k, j) => ({ k, j, x: at(k) })).filter((z) => spot(x, z.j) && !begun(z.x));
  if (!spots.length) return { t: 'His spots have all started' };
  const ok = spots.filter((z) => x.s <= z.x.s + room).sort((a, b) => !!BAD[b.x.q] - !!BAD[a.x.q] || a.x.c - b.x.c)[0];
  if (!ok) return { t: 'Needs ' + money(x.s - Math.max(...spots.map((z) => z.x.s)) - room) + ' more salary' };
  return { t: ok.x.e ? `Into the open spot, ${x.c.toFixed(1)} points` : `For ${short(ok.x)}, ${sg(x.c - ok.x.c)} points`, go: putAt(l, ok.j, key(x)) };
}

// the player panel's "Your lineups", while he is on Lock
function hisLineups(x) {
  const all = mine(), k = key(x), ls = all.filter((l) => l.k.includes(k)), row = (t, v = '', b = '', go = () => {}) => ({ t, v, b, go });
  if (!all.length) return [row('No lineups yet', '', 'Build me lineups', () => open({ kind: 'run', command: 'dfs lineups suggest' }))];
  if (begun(x)) return [row(ls.length ? 'In ' + listed(ls) : 'In none of your lineups', 'His game has started, so he is locked')];
  if (ls.length) return [row('In ' + listed(ls), '', 'See who fits instead', lookAt(k)), ...ls.map((l) => row(l.t, 'Leaves the spot open', 'Take him out', takeOut([l], k)))];
  if (BAD[x.q]) return [row('In none of your lineups', 'Nothing to do')];
  return all.map((l) => { const w = wayIn(x, l); return row(l.t, w.t, w.go ? 'Swap in' : '', w.go); });
}

// someone the charts do not have opens the plain panel: his lineups belong on it too
const bareplayer = PANELS.player;
PANELS.player = (a) => {
  const sheet = bareplayer(a);
  if (drawable(a) || shell.view !== 'lock' || !ofLock() || !byId(a.id)) return sheet;
  sheet.append(h('section', null, h('h3', null, 'Your lineups'), hisLineups(at('p' + a.id)).map((r) => h('div', { cls: 'acts' }, h('span', null, r.v ? `${r.t}. ${r.v}.` : r.t), r.b ? h('button', { type: 'button', cls: 'chip', on: { click: r.go } }, r.b) : null))));
  return sheet;
};

// he asked whether his swaps are on the sheet: every answer says which are, which are not, or that it could not look
function checkSheet() {
  swaps.told = '';
  toast('Checking your Lineups tab\u2026');
  return load().then(() => {
    if (pool.sending) { toast('A pool change is still saving. Check again in a moment.'); return; }
    const waits = Object.keys(swaps.want);
    if (!ofLock().live) toast('Your Lineups tab could not be read, so nothing was checked. Try again in a moment.');
    else if (waits.length) toast([swaps.told, `${waits.join(', ')}: not on your sheet yet. Put the swap on the Lineups tab, then check again.`].filter(Boolean).join(' '));
  }).catch((e) => toast('Could not read the sheet. ' + e.message));
}
function toSheet() {
  if (!ofLock().sheet) { toast('No sheet is connected to this page. Open this week\u2019s sheet yourself, at the Lineups tab.'); return; }
  window.open(ofLock().sheet, '_blank', 'noopener');
}
async function copyNine(l) {
  const names = l.k.map((k) => (k === OPEN ? '' : at(k).n)).join('\n');
  try { await navigator.clipboard.writeText(names); toast(`${l.label} copied. On the Lineups tab, press its first name cell and paste.`); } catch (e) { toast('This browser did not allow the copy. Type the swaps listed here instead.'); }
}
// DraftKings' entries file, downloaded by him: filed by the server, then recorded
function countdown(L) {
  const now = clockNow(), waves = [...new Set(Object.values(L.games).map((g) => g.at))].sort((a, b) => a - b), next = waves.find((t) => t > now);
  if (!waves.length) return ['No kickoffs yet', 'Sync to read the slate'];
  if (!next) return ['Locked', 'every game has started'];
  const m = Math.ceil((next - now) / 6e4), hrs = Math.floor(m / 60), when = Object.values(L.games).find((g) => g.at === next).t;
  return [hrs >= 24 ? `${Math.floor(hrs / 24)}d ${hrs % 24}h` : hrs ? `${hrs}h ${m % 60}m` : `${m}m`, next === waves[0] ? `to first lock, ${when} ET` : `to the next games, ${when} ET`];
}

// what a GPP lineup stacks: its quarterback, who catches his passes, and who comes back from the other side
function stackOf(l) {
  const xs = l.k.map(at), q = xs[0];
  if (l.cash || !q || q.e || q.lost) return '';
  const n = xs.filter((x) => x !== q && x.t === q.t && ['WR', 'TE'].includes(x.p)).length, back = xs.filter((x) => x.t === q.o && FX.includes(x.p));
  const run = xs.filter((x) => x !== q && x.t === q.t && x.p === 'RB'), from = back.length ? `, ${back.map(short).join(' and ')} coming back` : '';
  if (n) return `${short(q)} with ${n} ${n > 1 ? 'catchers' : 'catcher'}${from}`;
  return (run.length ? `${short(q)} with ${run.map(short).join(' and ')}, no receiver of his` : `${short(q)} has no teammate here`) + from;
}

// before the night the list counts from, it is what the last sync moved by a point or so, and anyone with a status
function lastSync(listed9, all) {
  const seen = new Set(listed9.map((m) => m.id));
  const his = [...new Set([...all.flatMap((l) => l.k), ...ALL.filter((x) => markOf(x)).map(key)])].filter((k) => BY[k] && !seen.has(BY[k].id));
  const steps = NOW ? his.map((k) => { const t = D.replay.t[BY[k].id]; return t && { id: BY[k].id, a: t[0][NOW - 1] || 0, b: t[0][NOW] || 0, in: all.filter((l) => l.k.includes(k)).map((l) => l.label) }; }) : [];
  const fresh = steps.filter((m) => m && Math.abs(m.b - m.a) >= 0.7).sort((a, b) => Math.abs(b.b - b.a) - Math.abs(a.b - a.a)).map((m) => ({ ...m, what: `${m.a.toFixed(1)} to ${m.b.toFixed(1)} points in the last sync`, d: +(m.b - m.a).toFixed(1) }));
  const bad = (m) => !!BAD[at('p' + m.id).q]; // out or doubtful is never pushed off the list by a busy sync
  return [...listed9.filter(bad), ...fresh.slice(0, Math.max(3, 9 - listed9.length)), ...listed9.filter((m) => !bad(m))];
}

// who he can still move once the first games have started: lineups with the same late players share a line
function lateOnes(all, later, begun) {
  const rows = new Map();
  for (const l of all) {
    const left = l.k.map(at).filter((x) => !x.e && later(x) && !begun(x)), key = left.map((x) => x.id).sort().join();
    if (!rows.has(key)) rows.set(key, { left, in: [] });
    rows.get(key).in.push(l.t);
  }
  return [...rows.values()].map(({ left, in: t }) => ({ t: t.length > 1 ? `${t.length} lineups` : t[0], tip: t.join(', '), l: left.map((x) => ({ n: short(x), go: () => board.openPlayer(x) })), none: !left.length, noneT: all.some((l) => l.k.some((k) => k !== OPEN && later(at(k)))) ? 'Nobody' : 'Nobody, it all locks at once' }));
}

function lockValues() {
  const L = ofLock(), all = mine(), LW = lane(), base = { LW, sp: ' ', isLock: true };
  const [big, bigS] = countdown(L), entered = L.entered ? 'What you entered on DraftKings, from the entries you recorded.' : `From your Lineups tab, ${L.readAt}.`;
  if (!all.length) {
    const n = (m) => ALL.filter((x) => markOf(x) === m).length;
    return { ...base, lk: { none: true, some: false, big, bigS, sum: 'No lineups yet', exT: 'Build some, or type your own on the Lineups tab.',
      pools: n('C') + n('G') ? `Your cash pool has ${n('C')} ${n('C') === 1 ? 'player' : 'players'} and your GPP pool has ${n('G')}. Cash lineups use your cash pool, and GPP lineups can use both.` : 'Your pool is empty. Pick players on Build first: the tool builds from your pool only.',
      gB: () => open({ kind: 'run', command: 'dfs lineups suggest' }), gP: () => show('build'), gS: toSheet } };
  }
  const ids = [...new Set(all.flatMap((l) => l.k))].filter((k) => k !== OPEN), sel = board.state.sel;
  const points = (l) => l.k.reduce((n, k) => n + at(k).c, 0), owned = (l) => l.k.reduce((n, k) => n + exactOwn(at(k), l), 0);
  const noOwn = (l) => !l.k.some((k) => k !== OPEN && has(ownOf(at(k), l)));

  // each lineup against the field, on one scale for its kind
  const scale = (cash, what) => {
    const f = L.field[cash ? 'cash' : 'gpp'], b = f && f[what], of = all.filter((l) => l.cash === cash && !l.k.includes(OPEN)).map(what === 'own' ? owned : points);
    if (!b) return null;
    const lo = Math.min(b[0], ...of), hi = Math.max(b[2], ...of), pad = (hi - lo) * 0.12 || 1, P = (v) => +(cl((v - lo + pad) / (hi - lo + 2 * pad)) * 100).toFixed(1);
    return (v, on) => ({ l: P(b[0]), w: +(P(b[2]) - P(b[0])).toFixed(1), m: P(b[1]), v: P(v), o: on ? 1 : 0 });
  };
  const scales = { true: [scale(true, 'points'), scale(true, 'own')], false: [scale(false, 'points'), scale(false, 'own')] };
  const tiles = all.map((l) => {
    const p = points(l), o = owned(l), f = L.field[poolName(l).toLowerCase()], gaps = l.k.filter((k) => k === OPEN).length, off = f ? Math.round(p - f.points[1]) : 0, left = CAP - spent(l), [sp1, so1] = scales[l.cash], full = !gaps;
    return { t: l.t, stk: stackOf(l), bg: at(l.k[0]).t ? `radial-gradient(260px 130px at 14% 0, ${tint(at(l.k[0]).t, 0.44)}, transparent)` : 'none', p: p.toFixed(1),
      d: gaps ? `with ${gaps > 1 ? gaps + ' spots' : 'a spot'} open` : !f ? '' : off ? `about ${Math.abs(off)} ${off < 0 ? 'below' : 'above'} a typical lineup` : 'even with a typical lineup',
      left: left < 0 ? money(-left) + ' over' : left ? money(left) + ' left' : 'Full salary', o: noOwn(l) ? '\u2013' : Math.round(o) + '%',
      hp: !!sp1, bp: sp1 ? sp1(p, full) : {}, ho: !!so1 && !noOwn(l), bo: so1 ? so1(o, full) : {},
      r: l.k.map((k, j) => {
        const x = at(k), bad = BAD[x.q], on = begun(x);
        if (x.e) return { s: SLOT[j], n: 'Open', p: '', c: 'transparent', go: () => toCard(l.label + '|' + j), al: `Fill ${SLOT[j]} in ${l.t}`, tm: '', st: 'Pick a player', sc: 'var(--mb)', nc: 'var(--mb)', bg: 'rgba(255,255,255,.05)', tk: '' };
        return { s: SLOT[j], n: short(x), p: x.lost ? '\u2013' : x.c.toFixed(1), c: ownHue(ownOf(x, l)), go: x.id ? () => board.openPlayer(x) : toSheet, al: `${x.n} in ${l.t}`, tm: on ? '' : later(x),
          st: on ? 'Started' + (bad ? `, was ${bad}` : x.q === 'Q' ? ', was questionable' : '') : x.lost ? 'Not on this slate' : bad ? STATUS[x.q] : x.q === 'Q' ? 'Questionable' : l.sheet[j] !== k ? 'Planned' : sat(x) ? 'Missed practice' : '',
          sc: on ? 'var(--dim)' : bad || x.lost ? 'var(--dn)' : x.q === 'Q' || sat(x) ? 'var(--mb)' : 'var(--dim)', nc: on ? 'var(--dim)' : bad || x.lost ? 'var(--dn)' : 'var(--ink)',
          bg: x.id && sel === key(x) ? 'var(--selr)' : 'transparent', tk: l.sheet[j] !== k ? 'tk1' : '' };
      }) };
  });

  // one card per player who needs him, with who fits instead; an open spot gets one too
  const option = (z, l, go, from) => ({ n: short(z), s: money(z.s), p: z.c.toFixed(1), d: from ? sg(z.c - from.c) : z.c.toFixed(1), ow: has(ownOf(z, l)) ? ownOf(z, l) + '% owned' : 'Ownership not out',
    c: ownHue(ownOf(z, l)), m: [inKind(z, l) ? `In your ${hisPool(z)} pool` : '', sat(z) ? 'missed practice' : ''].filter(Boolean).join(', ').replace(/^m/, 'M'), al: (from ? 'Swap in ' : 'Put in ') + z.n, go });
  const live = ids.filter((k) => !begun(at(k))), need = live.filter((k) => BAD[at(k).q] && !swaps.keep[k]), asked = live.filter((k) => need.includes(k) || swaps.look[k]), fix = [];
  for (const l of all) l.k.forEach((k, j) => {
    if (k !== OPEN) return;
    const gaps = l.k.filter((z) => z === OPEN).length, was = whoLeft(l, j), x = was && at(was), fit = whoFits(at(OPEN), [l], j), pooled = x && inKind(x, l);
    if (!x && l.k.some((z, i) => i < j && z === OPEN && SLOT[i] === SLOT[j])) return; // the same spot twice is one choice, then the next
    if (!x && fix.length > 3) return; // a half-typed tab: the to-do list still names every one
    fix.push({ id: 'fix-' + l.label + '|' + j, n: `${l.t} needs ${SLOT[j] === 'RB' ? 'an' : 'a'} ${SLOT[j]}`, go: () => toCard(l.label + '|' + j), tw: 'rgba(120,134,160,.3)',
      w: (x ? `${x.n} is out of this lineup${pooled ? '' : ` and your ${l.cash ? 'cash ' : ''}pool`}. ` : '') + `You have ${money(fit.room) === 'no salary' ? '$0' : money(Math.max(0, fit.room))}${gaps > 1 ? ` to cover ${gaps === 2 ? 'both' : 'all ' + gaps} open spots.` : ' for the spot.'}`,
      b1: pooled ? `Drop him from ${hisPool(x)} pool` : '', g1: pooled ? unpool(x) : () => {}, b2: x ? 'Put him back' : '', g2: x ? putAt(l, j, was) : () => {},
      note: fit.top.length ? 'Press a player below to fill it' : '', none: fit.top.length ? '' : 'Nobody healthy fits that salary. Free some by swapping another player in this lineup.',
      o: fit.top.map((z) => option(z, l, putAt(l, j, key(z)))) });
  });
  for (const k of asked) {
    const x = at(k), ls = holding(k), groups = bySpot(x, ls);
    for (const group of groups) {
      const fit = whoFits(x, group), l = group[0], out = group.some((z) => !inKind(x, z));
      fix.push({ id: group === groups[0] ? 'fix-' + k : '', n: x.n + (groups.length > 1 ? `, ${SLOT[l.k.indexOf(k)]}` : ''), go: () => board.openPlayer(x), tw: tint(x.t, 0.36),
        w: [BAD[x.q] ? STATUS[x.q] + '.' : x.q === 'Q' ? 'Questionable. ' + wordBy(x) : sat(x) ? 'Missed practice, no game status yet. ' + wordBy(x) : '', `In ${listed(group)}, ${x.c.toFixed(1)} points now.`, out ? `He is not in your ${l.cash ? 'cash ' : ''}pool.` : '',
          `You have ${money(Math.max(0, fit.room))} for his spot${group.length > 1 ? ', and a swap changes ' + (group.length === 2 ? 'both' : 'all ' + group.length) : ''}.`].filter(Boolean).join(' '),
        b1: 'Take him out', g1: takeOut(group, k), b2: groups.length > 1 ? `Leave him in ${groups.length > 2 ? 'all ' + groups.length : 'both'}` : 'Leave him in', g2: leaveIn(k), note: fit.top.length ? 'Or press a player below to swap' : '',
        none: fit.top.length ? '' : 'Nobody healthy fits that salary. Take him out, then free some by swapping another player.', o: fit.top.map((z) => option(z, l, putIn(group, k, key(z)), x)) });
    }
  }

  // the list: what is left, each with its button, then what is already fine in one line
  const todo = [], fine = [], add = (t, v, b, go, c = 'var(--mb)') => todo.push({ t, v, b, go, c }), red = 'var(--dn)';
  // inactives come out 90 minutes before each kickoff: a sync from before then does not know who sits
  const kicks = live.length ? Object.values(L.games).map((g) => g.at).filter((t) => t > clockNow()) : [], out = Math.max(0, ...kicks.map((t) => t - 54e5).filter((t) => t <= clockNow())) > L.synced;
  const stale = L.synced && kicks.length && (out || (Math.min(...kicks) - clockNow() < 216e5 && clockNow() - L.synced > 216e5)); // or hours old on the day
  if (stale) add(`Your last sync was ${L.syncedAt}`, out ? 'Inactives have come out since, so this page does not know who is sitting.' : 'The injuries and projections here are from then.', 'Sync', runIt('dfs sync', { live: true }), red);
  for (const l of all.filter((z) => z.k.includes(OPEN))) {
    const gaps = l.k.map((k, j) => (k === OPEN ? SLOT[j] : '')).filter(Boolean);
    const each = [...new Set(gaps)].map((s) => { const n = gaps.filter((z) => z === s).length; return n > 1 ? `${n === 2 ? 'two' : 'three'} ${s}s` : s; });
    add(`${l.t} has ${gaps.length > 1 ? gaps.length + ' open spots' : 'an open spot'}`, `Pick who fills ${each.join(', ').replace(/, ([^,]*)$/, ' and $1')}.`, 'Show options', () => toCard(l.label + '|' + l.k.indexOf(OPEN)), red);
  }
  for (const k of need) add(`${at(k).n} is ${BAD[at(k).q]}`, `In ${listed(holding(k))}. Pick who replaces him.`, 'Show options', () => toCard(k), red);
  for (const k of ids.filter((z) => at(z).lost)) add(`${at(k).n} is not on this slate`, `In ${listed(holding(k))}. Check the spelling on your Lineups tab.`, 'Open the sheet', toSheet, red);
  if (live.length && !live.some((k) => BAD[at(k).q])) fine.push(live.length < ids.length ? 'nobody still to play is out or doubtful' : 'nobody out or doubtful');
  for (const k of live.filter((z) => (at(z).q === 'Q' || sat(at(z))) && !swaps.keep[z] && !swaps.look[z])) {
    const x = at(k), groups = bySpot(x, holding(k)), best = groups.map((g) => [whoFits(x, g).list[0], g]).filter(([z]) => z);
    const one1 = new Set(best.map(([z]) => z)).size === 1, fits = best.map(([z, g]) => `${short(z)} fits${one1 ? '' : ' ' + listed(g)} (${sg(z.c - x.c)})`);
    add(x.q ? `${x.n} is questionable` : `${x.n} missed practice`, (x.q ? '' : `In ${listed(holding(k))}, with no game status yet. `) + wordBy(x) + (fits.length ? ` If he sits, ${(one1 ? fits.slice(0, 1) : fits).join(', ')}.` : ''), 'Plan a swap', lookAt(k));
  }
  for (const l of all.filter((z) => z.k[7] !== OPEN && !begun(at(z.k[7])))) {
    const f = at(l.k[7]), when = (x) => (game9(x) || { at: 0 }).at;
    const z = l.k.slice(1, 7).map((k, i) => ({ x: at(k), j: i + 1 })).filter((y) => y.x.p === f.p && when(y.x) > when(f) && !begun(y.x)).sort((a, b) => when(b.x) - when(a.x))[0];
    if (z) add(`${l.t}: move ${short(z.x)} to FLEX`, `He plays at ${later(z.x)}. In FLEX, more players could replace him late.`, 'Move him', () => act(() => change([l], () => [[7, key(z.x)], [z.j, key(f)]])));
  }
  if (!todo.some((z) => / to FLEX$/.test(z.t))) fine.push('late games in FLEX where they can be');
  // once games start: the tab and his recorded entries disagree, over players who can still be moved. Which one is right is his to say
  for (const l of all.filter((z) => z.tab)) {
    const free = (k) => k !== OPEN && !begun(at(k)), there = l.sheet.filter((k) => free(k) && !l.tab.includes(k)), here = l.tab.filter((k) => free(k) && !l.sheet.includes(k));
    const flex = samePeople(l.sheet, l.tab) && l.sheet[7] !== l.tab[7] && free(l.sheet[7]) && free(l.tab[7]), names = (ks) => ks.map((k) => at(k).n).join(', ');
    if (flex || (there.length && here.length)) add(`${l.t}: your tab and your entries differ`, `The entries you recorded have ${flex ? `${at(l.sheet[7]).n} in FLEX` : names(there)}, your tab has ${flex ? at(l.tab[7]).n : names(here)}. If your tab is right, make sure DraftKings has it too, then choose your new entries file. If your entries are right, change your tab to match.`, 'Choose file', () => pickFiles());
  }
  const over = all.filter((l) => spent(l) > CAP);
  for (const l of over) {
    const k = l.k.filter((z) => z !== OPEN && !begun(at(z))).sort((a, b) => at(b).s - at(a).s)[0];
    if (k) add(`${l.t} is ${money(spent(l) - CAP)} over the salary cap`, `Start with your most expensive player, ${short(at(k))}.`, 'See who fits', lookAt(k), red);
  }
  if (!over.length) fine.push('every lineup under $50,000');
  const plain9 = all.filter((l) => !l.mark);
  if (plain9.length && !L.entered) add(`${listed(plain9)} ${plain9.length > 1 ? 'are' : 'is'} not marked Cash or GPP`, 'Mark it on your Lineups tab, so it is compared with the right field.', 'Open the sheet', toSheet);
  const named9 = { wind: ['Wind in one of your games', 'no wind to worry about'], pair: ['Two cheap teammates in cash', 'no cheap pair of teammates in cash'] };
  for (const c of L.checks) {
    const text = c.detail.replace(/ \((the Lineups tab|DK Upload)[^)]*\)$/, '');
    if (c.key === 'entries') {
      if (c.ok) fine.push('every entry has a lineup');
      else if (c.ok === null) add('Record your entries', 'After you enter, download your entries file from DraftKings and choose it here.', 'Choose file', () => files.click());
      else add('Some entries have no lineup', text.replace(/^./, (z) => z.toUpperCase()) + '.', 'Open the sheet', toSheet, red);
    } else if (c.ok) fine.push(named9[c.key][1]);
    else if (c.ok === false) { const k = live.find((z) => text.includes(at(z).n)); add(named9[c.key][0], text + '.', k ? 'See who fits' : 'Open the sheet', k ? lookAt(k) : toSheet); }
  }
  // props come once a week, on the first sync on Saturday: before that, last week's are not late
  const propsDue = clockNow() > Math.min(...live.map((k) => (game9(at(k)) || {}).at).filter(has)) - 864e5;
  const behind = shell.week.sources.filter((s) => s.state === 'failed' || (s.state === 'old' && (s.name !== 'odds_props' || propsDue)));
  if (behind.length && L.state !== 'close') add(behind.length > 1 ? `${behind.length} sources did not update` : `${sourceName(behind[0].name)} did not update`, (behind.every((s) => s.at) && behind.length < 4 ? behind.map((s) => `${sourceName(s.name)}: last read ${s.at}.`).join(' ') : 'The numbers from them may be old.'), 'See the data', () => open({ kind: 'health' }));
  const left = todo.length;
  for (const k of live.filter((z) => swaps.keep[z] && (at(z).q || sat(at(z))))) add(`You left ${at(k).n} in`, `${STATUS[at(k).q] || 'Missed practice'}. ${wordBy(at(k))}`, 'Show options', lookAt(k), 'var(--dim)');

  // what to come back for
  const soon = live.map((k) => game9(at(k))).filter((g) => g && g.at - 54e5 > clockNow()).sort((a, b) => a.at - b.at)[0], allOn = !live.length, holes = all.filter((l) => l.k.includes(OPEN)).length;
  const next = allOn ? 'Every one of your players has started. Close the week on Tuesday, once the scores are final.' : soon ? `Nothing left to do now. Come back at ${soon.w}, when inactives come out, and sync.` : 'Nothing left to do now. Inactives are out: sync once more before the games start.';
  const waiting = L.rest.filter((l) => swaps.want[l.t]).map(asRow); // planned on a tab lineup he has no entry for
  const planned = [...all.filter((l) => swaps.want[l.label]), ...waiting].map((l) => {
    const want = swaps.want[l.label], tell = (js) => js.map((j) => (want[j] === OPEN ? `${short(at(l.sheet[j]))} out of ${SLOT[j]}` : `${short(at(want[j]))} at ${SLOT[j]}${l.sheet[j] === OPEN ? '' : ' for ' + short(at(l.sheet[j]))}`)).join(', ');
    const due = want.map((_, j) => j).filter((j) => want[j] !== l.sheet[j] && !l.late.flat().includes(j));
    // past kickoff: he made it, or it is too late. Only his entries can say which
    const gone = l.late.map((u) => { const free = u.map((j) => l.sheet[j]).filter((k) => k !== OPEN && !begun(at(k)) && !u.some((j) => want[j] === k)); return `${tell(u)}: too late to make now. If you made it, choose your new entries file. If not, ${free.length ? `pick someone else for ${free.map((k) => short(at(k))).join(' and ')}` : 'your lineup stands'}.`; }).join(' ');
    return { t: l.t, due: due.length > 0, w: [due.length ? tell(due) + (waiting.includes(l) ? '. It has no entry of its own, so there is nothing to swap on DraftKings' : '') : '', gone].filter(Boolean).join('. '), cp: () => copyNine(l),
      no: () => act(() => dropPlan(l.label)) };
  });
  const dueAny = planned.some((z) => z.due), underway = Object.values(L.games).some((g) => g.at <= clockNow()), byFile = L.entered || !dueAny || underway;
  const cash = all.find((l) => l.cash), lacks = cash ? ALL.filter((x) => x.own >= 30 && !cash.k.includes(key(x)) && !BAD[x.q]).sort((a, b) => b.own - a.own) : [], chalk = lacks.filter((x) => !begun(x));
  const moved = L.since ? L.moved : lastSync(L.moved, all);
  const COLS = LW < 900 ? 2 : LW < 1060 ? (all.length === 4 ? 2 : 3) : 4;
  return { ...base, lk: { none: false, some: true, big, bigS, old: !!stale, syncGo: runIt('dfs sync', { live: true }), exT: entered, un: swaps.hist.length > 0, undo, cols: Math.min(COLS, 4), low: LW < 1060 ? 2 : 3, tall: LW < 1060 ? '1 / 3' : 'auto', lowMid: LW < 1060 ? 'span 1' : 'auto',
    bt: allOn ? 'After lock' : live.length < ids.length ? 'Before the late games' : 'Before lock',
    sum: stale ? (out ? 'Sync first: inactives are out' : `Sync first: last synced ${L.syncedAt}`) : holes && !need.length ? (holes > 1 ? `${holes} lineups have open spots` : `1 lineup has ${all.find((l) => l.k.includes(OPEN)).k.filter((k) => k === OPEN).length > 1 ? 'open spots' : 'an open spot'}`) : need.length ? `${need.length} ${need.length > 1 ? 'players need' : 'player needs'} you` : left ? `${left} ${left > 1 ? 'things' : 'thing'} left to check` : allOn ? 'Everything has started' : soon ? `You are set until ${soon.w}` : 'You are set',
    plan: planned.length > 0, planned, plH: !dueAny ? 'Did you make these swaps?' : L.entered || underway ? 'Not in your entries yet' : 'Not on your Lineups tab yet',
    plT: !dueAny ? 'Their games have started. Choose your new entries file: the page checks off the ones you made.' : L.entered || underway ? 'These swaps are a plan on this page. Make them on DraftKings, then choose your new entries file: the page checks them off.' : 'These swaps are a plan on this page. Put them on your sheet, then come back: the page checks them off.',
    plB: byFile ? 'Choose file' : 'Check the sheet', gS: toSheet, chk: byFile ? () => pickFiles() : checkSheet,
    fix, t: tiles, todo, left: left ? left + ' to do' : 'all done', clear: !left, nxt: next, fine: fine.length ? 'Already fine: ' + fine.join(', ') + '.' : '',
    note: 'The color beside a name is how owned he is: green is nobody, yellow is about 12%, red is half the field. ' + (Object.keys(L.field).length ? `Grey band: the middle half of the field, with a mark at its middle${Object.values(L.field).some((f) => f.rough) ? ', a rough guess until ownership settles' : ''}. White dot: this lineup. ` : 'The middle of the field shows here after a build, or two days before kickoff. ') + (live.some((k) => later(at(k))) ? 'A time beside a player means he plays after the first games. ' : '') + 'Press a player to light him up everywhere.',
    chH: cash && all.filter((l) => l.cash).length > 1 ? `Chalk ${cash.t} lacks` : 'Chalk your cash lineup lacks',
    ch: chalk.slice(0, 8).map((x) => { const w = wayIn(x, cash); return { n: short(x), p: x.p, v: x.own + '%', c: ownHue(x.own), go: () => board.openPlayer(x), s: (x.q === 'Q' ? 'Questionable. ' : '') + w.t, can: !!w.go, sw: w.go || (() => {}) }; }),
    noCh: !chalk.length, noChT: !cash ? 'You have no cash lineup. Mark one Cash on your Lineups tab to compare it with the chalk.' : !D.owned ? 'Ownership is not out yet. It usually comes Wednesday evening.' : lacks.length ? `Too late to add any. You went without ${lacks.slice(0, 4).map((x) => `${short(x)} (${x.own}%)`).join(', ')}${lacks.length > 4 ? ` and ${lacks.length - 4} more` : ''}.` : 'You have all of it.',
    ex: ids.map((k) => ({ x: at(k), n: all.filter((l) => l.k.includes(k)).length })).sort((a, b) => b.n - a.n || (b.x.g || 0) - (a.x.g || 0)).slice(0, 8)
      .map(({ x, n }) => ({ n: short(x), v: `${n} of ${all.length}`, w: n / all.length * 100, f: x.g || 0, fo: has(x.g) ? 1 : 0, go: x.id ? () => board.openPlayer(x) : toSheet })),
    mvH: 'News on your players' + (moved.length > 9 ? `, the top 9 of ${moved.length}` : ''), noMv: !moved.length, mv: moved.slice(0, 9).map((m) => ({ n: short(at('p' + m.id)), what: m.what.replace(/^./, (z) => z.toUpperCase()) + (m.at ? `, ${m.at}` : ''),
      w: m.in.length ? 'In ' + (m.in.length > 4 ? m.in.length + ' lineups' : m.in.join(', ')) : 'In your pool', d: m.d ? sg(m.d) : '', c: m.d > 0 ? 'var(--up)' : 'var(--dn)', go: () => open({ kind: 'player', id: m.id }) })),
    ko: lateOnes(all, later, begun), 
    koT: live.some((k) => later(at(k))) ? 'You can swap each one until his own kickoff. Press one, then \u201cSee who fits instead\u201d.' : ids.some((k) => later(at(k))) ? 'Your late players have all started, so every lineup is final.' : 'Every game starts together, so nothing can be swapped after lock.' } };
}
function drawLock() {
  const box = $('main');
  $('sub').hidden = true;
  if (!ofLock()) {
    box.replaceChildren(h('div', { cls: 'card empty' }, h('b', null, `Nothing synced for Week ${shell.week.week} yet.`), h('span', null, 'Lock needs the slate. Sync first.'),
      h('button', { type: 'button', cls: 'chip', on: { click: () => open({ kind: 'run', command: 'dfs sync' }) } }, 'Sync')));
    return;
  }
  if (lockBox.parentNode !== box) box.replaceChildren(lockBox);
  draw();
}
setInterval(() => { if (shell.view === 'lock' && shell.week && ofLock() && !document.hidden) draw(); }, 20000); // the countdown, and who has started
