// -- the slate as the Build views read it: `setBoard` takes the payload's `board` (week_next/board.py says what each
// short key is) and everything below reads these. Keys are 'p' + Id for a player and 'g:' + away + home for a game.
const PS = ['QB', 'RB', 'WR', 'TE', 'DST'], FX = ['RB', 'WR', 'TE'];
const NAME = { QB: 'Quarterback', RB: 'Running Back', WR: 'Receiver', TE: 'Tight End', DST: 'Defense', FLEX: 'Flex' };
const VIEWNAMES = ['Value', 'Map', 'Ownership', 'Workload', 'Games', 'Stacks', 'Models', 'Table'];
const TILE = { C: 'Cash', G: 'GPP', '': '' }, MARK = { Cash: 'C', GPP: 'G', '': '' }; // one or the other: a GPP lineup uses his cash players too
const NC = 8; // the most number columns a row can show
const NOBODY = { v: [], tg: [], cl: [], wk: [] };

let D = null; // the board itself
let ALL = [], ALLG = [], BY = {}, G = {}, GK = [], KEYS = [], SLOTS = [], NOW = 0, FC = [], FI = {}, SN = {}, TEAM = {};
let boardNo = 0; // changes when the data does, so nothing computed from the last sync is reused

const has = (v) => v !== null && v !== undefined, cl = (v) => Math.max(0, Math.min(1, v));
const minus = (s) => String(s).replace(/-/g, '\u2212');
const sg = (v, d = 1) => {
  if (!has(v)) return '\u2013';
  const s = Math.abs(v).toFixed(d);
  return (v < 0 && Number(s) ? '\u2212' : '+') + s;
};
const money = (v) => (v ? '$' + v.toLocaleString('en-US') : 'no salary'), k1 = (v) => '$' + (v / 1000).toFixed(1) + 'k';
const one = (v) => (has(v) ? minus(Number(v).toFixed(1)) : '\u2013'), pc = (v) => (has(v) ? v + '%' : '\u2013');
const nth = (n) => n + (n % 100 > 10 && n % 100 < 14 ? 'th' : ['th', 'st', 'nd', 'rd'][n % 10] || 'th');
const key = (x) => 'p' + x.id;
const opp = (x) => (has(x.i[3]) || has(x.i[4]) ? (x.i[3] || 0) + (x.i[4] || 0) : null);
const gid = (t) => GK.find((z) => G[z].a === t || G[z].h === t);
const tot = (x) => { const g = G[gid(x.t)]; return !g ? null : g.a === x.t ? g.ia : g.ih; };
const detail = (x) => D.detail[x.id] || NOBODY, tag = (x, t) => detail(x).tg.some((z) => z[0].startsWith(t));
const sn = (x) => SN[key(x)] || x.sn;
const soft = (r) => (!has(r) ? '\u2013' : r <= 16 ? (r === 1 ? 'Softest' : nth(r) + ' softest') : r === 32 ? 'Toughest' : nth(33 - r) + ' toughest');

function setBoard(d, colors) {
  D = d; TEAM = colors; boardNo++;
  ALLG = d.players; ALL = ALLG.filter((x) => !x.gone);
  BY = Object.fromEntries(ALLG.map((x) => [key(x), x]));
  G = d.games; GK = Object.keys(G);
  NOW = d.replay.cap.length - 1;
  KEYS = ALLG.filter((x) => x.k).map(key);
  SLOTS = [...PS, 'FLEX', ...GK.flatMap((z) => [G[z].a, G[z].h])];
  FC = d.columns.flatMap(([g, l]) => l.map((c) => ({ g, k: c[0], t: c[1], f: c[2] })));
  FI = Object.fromEntries(FC.map((c, i) => [c.k, i]));
  // a first initial only where two players share a last name
  SN = {};
  const people = ALL.filter((x) => x.p !== 'DST'), shown = new Map();
  for (const z of people) if (z.k) shown.set(z.sn, [...(shown.get(z.sn) || []), z]);
  for (const x of people) {
    const same = (shown.get(x.sn) || []).filter((z) => z.id !== x.id && z.n !== x.n);
    let n = 1;
    while (n < 4 && same.some((z) => z.n.slice(0, n) === x.n.slice(0, n))) n++;
    SN[key(x)] = same.length ? x.n.slice(0, n) + '. ' + x.sn : x.sn;
  }
}

// -- a name anywhere opens the player. Full names always; a surname alone only where the text is about one team (team '*': the page's short names). Two of a
// team's players with one surname: the one who costs more, which is who the news is about
const NAMES = { no: -1, by: {} };
function namesOf(team) {
  if (NAMES.no !== boardNo) { NAMES.no = boardNo; NAMES.by = {}; }
  if (NAMES.by[team]) return NAMES.by[team];
  const who = new Map(), all = [...shell.week.players].sort((a, b) => a.salary - b.salary);
  for (const p of all) if (p.team === team && p.pos !== 'DST') who.set(surname(p.name), String(p.id));
  if (team === '*') for (const x of ALL) who.set(sn(x), String(x.id)); // a list that uses the page's own short names
  for (const p of all) for (const n of [p.name, p.name.replace(/\.$/, '')]) who.set(n, String(p.id)); // a sentence can end at "Jr"
  const re = [...who.keys()].sort((a, b) => b.length - a.length).map((n) => n.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|');
  return (NAMES.by[team] = { who, re: new RegExp('(?<![\\w-])(' + re + ')(?![\\w-])', 'g') });
}
function linked(text, team = '', self = '', wk = 0) { // `wk` opens him on that past week's game
  if (!text) return [];
  const { who, re } = namesOf(team);
  return text.split(re).filter(Boolean).map((t) => {
    const id = who.get(t);
    return id && id !== self ? h('button', { type: 'button', cls: 'nml', on: { click: (e) => { e.stopPropagation(); open({ kind: 'player', id, wk }, e.currentTarget); } } }, t) : document.createTextNode(t);
  });
}

// every player as he stood at one sync; value keeps today's price line
const atSync = (i) => (i === NOW ? ALL : ALLG.filter((x) => D.replay.t[x.id]).map((x) => {
  const t = D.replay.t[x.id], c = t[0][i] || 0;
  return { ...x, c, v: has(x.v) ? c - x.c + x.v : null, own: t[1][i], g: t[2][i], q: t[3] ? (t[3][i] || '').replace('OUT', 'Out') : x.q, d: i ? c - (t[0][i - 1] || 0) : 0 };
}));
// one line for the flex spot: what a salary buys across RB, WR and TE together
const fv = (x) => (D.flex ? x.c - (D.flex[0] * x.s / 1000 + D.flex[1]) : x.v);

// -- colour: one ramp for every scale, the sheet's own green, yellow and red (`sheet_color_scales`), deeper for a dark page.
// Green is the good end and red the bad one; for ownership, green is hardly owned and red is chalk. A team's own only where a
// thing is a team
const rgb = (c) => [1, 3, 5].map((i) => parseInt(c.slice(i, i + 2), 16));
const teamRgb = (t) => rgb(TEAM[t] || '#8a92a0'), mixed = (v, a, b) => v.map((z) => Math.round(z * a + b)).join(',');
const AT = [0, 0.24, 0.5, 0.72, 1], HOT = ['#57bb8a', '#a5c87a', '#ffd666', '#f4a66a', '#e6685e'];
const ramp = (t) => {
  let i = 0;
  while (i < 3 && t > AT[i + 1]) i++;
  const f = cl((t - AT[i]) / (AT[i + 1] - AT[i])), a = rgb(HOT[i]), b = rgb(HOT[i + 1]);
  return 'rgb(' + a.map((v, j) => Math.round(v + (b[j] - v) * f)).join(',') + ')';
};
// one color for how owned he is, everywhere: green nobody, yellow 12%, red half the field. Not known yet is its own slate grey
const qcol = (q) => (q === 'Q' ? 'var(--mb)' : 'var(--dn)');
const UNSURE = 'rgb(74,81,93)';
const ownAt = (o) => (o < 12 ? o / 24 : o < 30 ? 0.5 + (o - 12) / 18 * 0.22 : 0.72 + cl((o - 30) / 20) * 0.28);
const ownHue = (o) => (has(o) ? ramp(ownAt(o)) : UNSURE);
const shade = (c) => 'rgb(' + c.match(/\d+/g).map((z, i) => Math.round(z * 0.5 + [22, 26, 33][i] * 0.5)).join(',') + ')';
const tint = (t, o) => 'rgba(' + mixed(teamRgb(t), 0.8, 51) + ',' + o + ')', tcol = (t) => 'rgb(' + mixed(teamRgb(t), 0.72, 71) + ')';
const glow = (t, at) => { const v = mixed(teamRgb(t), 0.8, 51); return `radial-gradient(300px 210px at ${at} -30px, rgba(${v},.42), rgba(${v},0))`; };

// -- the sentence's choices
const RNG = [['any price', 0, 99999], ['under $4,000', 0, 3999], ['$4,000 to $4,900', 4000, 4999], ['$5,000 to $5,900', 5000, 5999], ['$6,000 to $6,900', 6000, 6999], ['$7,000 and up', 7000, 99999]];
const POOLS = { everyone: '', 'my pool': 'CGB', 'my cash pool': 'CB', 'my GPP pool': 'GB' };
const ONLY = {
  'players not in my pool': (x, m) => !m,
  'chalk not in my cash pool': (x, m) => x.own >= 30 && !'CB'.includes(m || 'x'),
  'who moved in the last sync': (x) => { const t = D.replay.t[x.id]; return NOW > 0 && !!t && Math.abs((t[0][NOW] || 0) - (t[0][NOW - 1] || 0)) >= 1; },
  'injury questions': (x) => !!x.q || !!(byId(x.id) || {}).missed,
  'likely too high': (x) => tag(x, 'Proj \u25bc'),
  'likely too low': (x) => tag(x, 'Proj \u25b2'),
  'the model\u2019s cash plays': (x) => ['CORE', 'PLAY'].includes(detail(x).cl[0]),
  'the model\u2019s GPP targets': (x) => ['TARGET', 'LEVERAGE'].includes(detail(x).cl[2]),
  'the model\u2019s cash or GPP fades': (x) => detail(x).cl[0] === 'AVOID' || detail(x).cl[2] === 'FADE',
};
// one number from the sheet, as its column says to write it
const fmt = (v, f) => (!has(v) ? '\u2013' : f === 'p' || f === 'P' ? Math.round(v) + '%' : f === '+' ? sg(v) : f === '0' ? Math.round(v) + ''
  : f === 'r' ? nth(Math.round(v)) + ' pct' : f === 'n' ? nth(Math.round(v)) : minus(Number(v).toFixed(+f)));
