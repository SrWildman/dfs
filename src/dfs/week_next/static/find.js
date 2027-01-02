// -- Find, however he puts it: typos, other words for the same thing, whole questions. Pure, so node can test it
// letters only, no accents, hyphens as spaces
const plain = (s) => s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/[-\u2010-\u2015]/g, ' ').replace(/[^a-z0-9 ]/g, '').replace(/ +/g, ' ').trim();
// words that only carry the question
const FILLER = new Set('the a an my me show where wheres is are was i do does did go to find see open page view of for in on with what whats how please want get give who whos look at and there can take how much many have all most about it its our vs versus against should your this that now any some tell need if or has have between playing which am'.split(' '));
const NICK = { bucs: 'buccaneers', niners: '49ers', pats: 'patriots', jags: 'jaguars', vikes: 'vikings', philly: 'philadelphia', indy: 'indianapolis', cards: 'cardinals' };
// what he typed, with a price written short ($5.5k) spelled out, as plain words
const heard = (text) => plain(text.replace(/\//g, ' ').replace(/(\d+(?:\.\d+)?) ?k\b/gi, (_, n) => String(Math.round(n * 1000))))
  .replace(/\b(\d{4,5}) (?:to |and )?(\d{4,5})\b/g, '$1to$2')
  .replace(/\b(over under|o u)\b/g, 'totals').replace(/\bhow did (i|my|we)\b.*\bdo\b.*/, 'last week').replace(/^((?!.*chalk).*)\bdont have\b/, '$1not in my pool')
  .replace(/\b(bucs|niners|pats|jags|vikes|philly|indy|cards)\b/g, (w) => NICK[w]).replace(/\bno more than\b/g, 'upto').replace(/\b(less than|cheaper than|lower than|below)\b/g, 'under').replace(/\b(more than|higher than|at least|above)\b/g, 'over').replace(/\b(up to|at most)\b/g, 'upto')
  .replace(/\b(\d{4,5}) (or less|or under|and under|max)\b/g, 'upto $1').replace(/\b(\d{4,5}) (or more|or over|and up|and over)\b/g, 'over $1');
const gist = (q) => { const all = q.split(' ').filter(Boolean), kept = all.filter((w) => !FILLER.has(w)); return kept.length ? kept : all; };
const stem = (w) => (w === 'news' ? w : w.length > 4 ? w.replace(/(ies|ing|ed|es|s)$/, (e) => (e === 'ies' ? 'y' : '')) : w.length > 3 ? w.replace(/s$/, '') : w);

// how many letters are wrong, missing, extra or swapped; `most` or more is given up on
function slips(a, b, most) {
  if (Math.abs(a.length - b.length) > most) return most + 1;
  const d = Array.from({ length: a.length + 1 }, (_, i) => [i, ...Array(b.length).fill(0)]);
  for (let j = 1; j <= b.length; j++) d[0][j] = j;
  for (let i = 1; i <= a.length; i++) for (let j = 1; j <= b.length; j++) {
    d[i][j] = Math.min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
    if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) d[i][j] = Math.min(d[i][j], d[i - 2][j - 2] + 1);
  }
  return d[a.length][b.length];
}
// how well one typed word fits one word of a name: 1 the same, down to 0.5 for a typo in a word he is still typing
function fits(t, w) {
  if (t === w) return 1;
  if (stem(t) === stem(w)) return 0.95;
  if (w.startsWith(t)) return 0.8;
  const most = t.length >= 8 ? 2 : t.length >= 4 ? 1 : 0;
  if (!most || w.length < 4) return 0;
  if (slips(t, w, most) <= most) return 0.6;
  return t.length >= 5 && t[0] === w[0] && slips(t, w.slice(0, t.length), 1) <= 1 ? 0.5 : 0;
}
const best = (t, l) => l.reduce((a, w) => Math.max(a, fits(t, w)), 0);
// how well everything he typed fits a page: its name counts more than its other words, and a long question may have one stray word
function rate(typed, name, more) {
  const whole = typed.join('');
  const each = typed.map((t) => Math.max(best(t, name), best(t, more) * 0.9)), missed = each.filter((v) => !v).length;
  const near = missed > (typed.length > 2 ? 1 : 0) ? 0 : each.reduce((a, v) => a + v, 0) / typed.length - missed * 0.2;
  return Math.max(near, whole.length > 3 && name.join('').includes(whole) ? 0.95 : 0);
}
// praise and time say nothing about which page
const SOFT = new Set('best top good great better right today tonight week weekend current latest sunday'.split(' '));
const firm = (typed) => { const l = typed.filter((w) => !SOFT.has(w) || (w === 'week' && typed.includes('last'))); return l.length ? l : typed; };
// the position a word means: "wrs" and "receivers" are WR
const posOf = (t) => { const m = MEANS[t] || MEANS[t.replace(/s$/, '')]; return m && m[0] === 'pos' && m[1] !== 'FLEX' ? m[1] : ''; };
// the capitals of a name: JSN, CMC, ARSB
const initials = (name) => (name.match(/[A-Z]/g) || []).join('').toLowerCase();

// -- a list he asked for in words ("cheap receivers", "expensive backs in my cash pool"), made from the filters the page has
const ASK = {
  pos: { QB: 'qb quarterback passer', RB: 'rb back running rusher', WR: 'wr receiver wideout wide', TE: 'te tight end', DST: 'dst defense defence def', FLEX: 'flex' },
  tier: { low: 'cheap cheapest bargain punt inexpensive low-priced', high: 'expensive pricey stud studs priciest' },
  least: { least: 'low lowest least under fewest' },
  f: { in: 'pool', hurt: 'hurt injured injury questionable banged', moved: 'moved mover movers riser faller' },
  view: { Workload: 'workload touches carries targets usage', Ownership: 'chalk chalky popular owned own ownership', Map: 'contrarian unowned sleepers sleeper unpopular' },
  by: { boom: 'boom upside ceiling', matchup: 'matchup matchups soft easy easiest', bust: 'bust safe safest' },
  field: { cash: 'cash double doubleup', GPP: 'gpp gpps tournament tourney' },
  not: { not: 'not missing without' },
  plain: { x: 'player players guy guys people everyone all best good great top high highest play plays start starts starting sit worth rank ranked ranking rankings priced price value salary dollar dollars' },
};
const MEANS = Object.fromEntries(Object.entries(ASK).flatMap(([k, m]) => Object.entries(m).flatMap(([v, l]) => l.split(' ').map((w) => [w, [k, v]]))));
const PLURAL = { QB: 'Quarterbacks', RB: 'Running backs', WR: 'Receivers', TE: 'Tight ends', DST: 'Defenses', FLEX: 'Flex players' };
function asked(typed) {
  const got = {}, text = typed.join(' ');
  let limit = null, said = text.replace(/\b(under|upto|over)? ?(\d{4,5})\b/, (_, way, n) => { limit = [way || 'near', +n]; return ''; }).replace(/\b(\d{4,5})to(\d{4,5})\b/, (_, a, b) => { limit = ['range', Math.min(a, b), Math.max(a, b)]; return ''; });
  if (limit && limit.slice(1).some((n) => n < 2000 || n > 12000)) return null; // no salary is there
  for (const w of said.split(' ').filter(Boolean)) {
    const one = MEANS[w] || MEANS[w.replace(/s$/, '')] || MEANS[stem(w)] || (w.length >= 5 ? (Object.entries(MEANS).find(([k]) => k.length >= 5 && k[0] === w[0] && slips(stem(w), stem(k), 1) <= 1) || [])[1] : null);
    if (!one) return null;
    if (one[0] === 'f' && got.f && one[1] === 'in') continue; // one filter at a time: who is hurt says more than the pool
    if (one[0] !== 'plain') got[one[0]] = one[1];
  }
  if (got.least) { if (got.view === 'Ownership') got.view = 'Map'; else if (/salar|pric/.test(text)) got.tier = 'low'; else return null; }
  // "chalk" alone is a list; "ownership" alone is that page. Who is hurt, across the slate, is Who is out
  if (!got.pos && !got.tier && !got.f && !limit && !(got.view === 'Ownership' && (got.field || /chalk|popular/.test(text))) && !(got.view === 'Map' && !got.not)) return null;
  if (['hurt', 'moved'].includes(got.f) && !got.pos && !got.tier && !limit) return null; // those have pages of their own
  if (got.not && got.f !== 'in') return null;
  const dollars = (n) => '$' + n.toLocaleString('en-US');
  // cheap and expensive are about the position: no quarterback costs under $4,000, and no defense $7,000
  const [low, high] = { QB: [5000, 7000], RB: [5000, 7000], TE: [3500, 5500], DST: [2800, 3500] }[got.pos] || [4000, 7000];
  const [way, n, n2] = limit || (got.tier === 'low' ? ['under', low] : got.tier === 'high' ? ['over', high] : ['', 0]);
  const price = way === 'range' ? [`${dollars(n)} to ${dollars(n2)}`, n, n2] : way === 'over' ? [dollars(n) + ' and up', n, 99999] : way === 'under' ? ['under ' + dollars(n), 0, n - 1] : way === 'upto' ? [dollars(n) + ' and under', 0, n] : way === 'near' ? [`${dollars(n)} to ${dollars(n + 900)}`, n, n + 900] : null;
  const pool = got.field ? `my ${got.field} pool` : 'my pool';
  const f = got.f === 'hurt' ? 'injury questions' : got.f === 'moved' ? 'who moved in the last sync' : got.f === 'in' ? (got.not ? (got.field === 'cash' ? 'chalk not in my cash pool' : 'players not in my pool') : pool) : 'everyone';
  const where = got.view === 'Workload' && ['QB', 'DST'].includes(got.pos) ? 'Value' : got.view || 'Value';
  const title = [got.pos ? PLURAL[got.pos] : 'Everyone', price ? price[0] : '', f === 'everyone' ? '' : f.startsWith('my') ? 'in ' + f.replace('my', 'your') : { 'injury questions': 'questionable or missed practice', 'who moved in the last sync': 'who moved in the last sync' }[f] || (f.startsWith('chalk') ? 'chalk not in your cash pool' : 'not in your pool'), { Ownership: got.field ? `most owned in ${got.field === 'GPP' ? 'GPPs' : 'cash'} first` : 'most owned first', Map: 'value against ownership', Workload: 'by workload' }[where] || ''].filter(Boolean).join(', ');
  return { title, what: `Sets the ${where} view for you${got.by ? ', colored by ' + got.by : ''}`, set: { view: where, pos: got.pos || 'All', price, f, by: got.by || 'ownership', field: got.field === 'GPP' || got.field === 'cash' ? got.field : null } };
}
