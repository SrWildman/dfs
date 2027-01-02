const meta = (name) => document.querySelector(`meta[name="${name}"]`).content;
const TOKEN = meta('dfs-token');
const $ = (id) => document.getElementById(id);
const POLL_MS = 5000;
const VIEWS = { build: 'Build', lock: 'Lock', close: 'Close', more: 'More' };
const KIND = { Cash: 'In your cash pool', GPP: 'In your GPP pool' };
const STATUS = { OUT: 'Out', IR: 'Injured reserve', D: 'Doubtful', Q: 'Questionable' };

// what the page is showing; `week` is the last /api/week answer
const S = { week: null, view: '', panel: null, hit: 0, opener: null, lost: false, claude: null, back: null, from: null };
window.dfsNext = S;

// -- small helpers: every string from the server goes in as text, never as HTML
function h(tag, props, ...kids) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k === 'on') for (const [name, fn] of Object.entries(v)) node.addEventListener(name, fn);
    else node.setAttribute(k === 'cls' ? 'class' : k, v === true ? '' : v);
  }
  node.append(...kids.flat().filter((k) => k !== null && k !== undefined && k !== false && k !== ''));
  return node;
}
const withToken = (path) => path + (path.includes('?') ? '&' : '?') + 't=' + encodeURIComponent(TOKEN);
// each source in his words; one without a name here shows its own
const SOURCE = { draftkings: 'DraftKings salaries', projections: 'TFFB projections', fantasypros: 'FantasyPros', espn: 'ESPN', sleeper: 'Sleeper', nfl_odds: 'Odds', odds_props: 'Player props', nflverse_injuries: 'Injuries', nflverse_depth: 'Depth charts', nflverse_games: 'The schedule', usage: 'Usage', usage_weeks: 'Usage by week', snaps: 'Snaps', pbp: 'Play by play', ffopportunity: 'Expected points from usage',
  tffb_gps: 'Pace scores', sos_qb: 'QB matchups', sos_rb: 'RB matchups', sos_wr: 'WR matchups', sos_te: 'TE matchups', sos_dst: 'DST matchups', team_weeks: 'Team weeks', player_log: 'Player game logs', weather: 'Weather', edge: 'Everything put together' };
const sourceName = (n) => SOURCE[n] || n;
const current = (view) => withToken('/old') + '#' + view;
const byId = (id) => S.week.players.find((p) => p.id === id);

async function call(path, options) {
  const r = await fetch(withToken(path), options).catch((e) => { throw Object.assign(e, { lost: true }); }), body = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(body.error || 'the server answered ' + r.status), { status: r.status, body });
  return body;
}
const get = (path) => call(path);
const post = (path, data) => call(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data || {}) });

// -- the header
function drawDays() {
  const box = $('days');
  if (!box.firstChild) box.append(...Object.entries(VIEWS).map(([k, label]) => h('button', { type: 'button', 'data-view': k, on: { click: () => show(k) } }, label)));
  for (const b of box.children) if (b.dataset.view === S.view) b.setAttribute('aria-current', 'page'); else b.removeAttribute('aria-current');
}

function drawHealth() {
  const w = S.week, box = $('health');
  let tone = 'ok', text;
  if (S.lost) { tone = 'bad'; text = 'The page lost its server. Run dfs week serve again.'; }
  else if (!w) return;
  else {
    const failed = w.sources.filter((s) => s.state === 'failed'), due = w.stale.find((n) => n.fix && n.fix !== 'season sync'), fresh = w.synced ? 'Synced ' + w.synced : 'Nothing synced yet';
    const wrong = w.sheet.closed ? `${w.sheet.title} is closed` : w.sheet.error ? 'Your sheet could not be read'
      : failed.length ? (failed.length === 1 ? (S.panel ? sourceName(failed[0].name).replace(/ (projections|salaries)$/, '') : sourceName(failed[0].name)) + ' did not load' : failed.length + ' sources did not load') : due ? due.short : '';
    if (wrong) tone = w.sheet.closed ? 'bad' : 'warn';
    // beside the panel there is room for one thing: what is wrong, else how fresh it is
    text = S.panel ? wrong || fresh : [wrong, !(wrong && innerWidth < 1400) && fresh, !w.sheet.closed && w.locks && (w.locked ? 'Locked' : 'Locks ' + w.locks)].filter(Boolean).join('. ');
  }
  box.className = 'quiet ' + tone;
  box.title = text;
  box.lastElementChild.textContent = text;
}

// -- the views
function drawMain() {
  const box = $('main');
  if (!S.week) return;
  if (S.view === 'build') {
    if (S.week.board.players.length) { if (buildBox.parentNode !== box) box.replaceChildren(buildBox); draw(); return; }
    $('sub').hidden = true;
    box.replaceChildren(h('div', { cls: 'card empty' }, h('b', null, `Nothing synced for Week ${S.week.week} yet.`),
      h('span', null, 'The slate shows up here after the first sync.'), h('button', { type: 'button', cls: 'chip', on: { click: () => open({ kind: 'run', command: 'dfs sync' }) } }, 'Sync')));
    return;
  }
  if (S.view === 'lock') drawLock(); else drawSeason();
}

// the address holds where he is (#close/14, #more/Bankroll, #build/Map): a reload keeps it and Back undoes a move
const placeNow = () => S.view + (S.view === 'build' ? (board.state.view === 'Value' ? '' : '/' + board.state.view) : S.view === 'close' ? (past.w && past.w !== past.home ? '/' + past.w : '')
  : S.view === 'more' && past.tab !== 'Builds' ? '/' + past.tab : '');
function markPlace() { if (S.view && location.hash !== '#' + placeNow()) { tops[spot1] = S.top || 0; spot1 = String(Date.now()); history.pushState({ spot1 }, '', '#' + placeNow()); } }
// Back and Forward return to where on the page he was, in both browsers
history.scrollRestoration = 'manual';
const tops = {}; // each step's scroll, by the step's own mark
let spot1 = (history.state || {}).spot1 || String(Date.now());
function goPlace(hash) {
  const [view, part = ''] = decodeURIComponent(hash.replace(/^#/, '')).split('/');
  if (!Object.hasOwn(VIEWS, view)) return false;
  if (view === 'build') board.see(VIEWNAMES.includes(part) ? part : 'Value');
  if (view === 'close') past.w = +part || 0;
  if (view === 'more') past.tab = MTABS.includes(part) ? part : 'Builds';
  if (view === S.view) { drawMain(); window.scrollTo(0, 0); } else show(view, false);
  return true;
}

function show(view, push = true) {
  if (!Object.hasOwn(VIEWS, view)) return;
  if (view === S.view) return;
  S.view = view;
  drawDays(); drawMain();
  if (push) markPlace();
  $('old').href = current(view === 'more' ? S.week ? S.week.now : 'build' : view);
  window.scrollTo(0, 0);
}

// -- the one panel: a player, who is out, or the data's health. Nothing else on the page opens anywhere else
function bullets(items) {
  return h('ul', null, items.map((i) => h('li', { cls: 't-' + (i.tone || 'none') }, h('span', null, i.text),
    i.small ? h('small', null, i.small) : null, i.ask ? h('button', { type: 'button', cls: 'text', on: { click: () => askClaude(i.ask) } }, `Ask Claude to \u201c${i.ask}\u201d`) : null)));
}

function playerRow(p) {
  return h('button', { type: 'button', cls: 'row', 'data-player': p.id, on: { click: () => open({ kind: 'player', id: p.id }) } },
    h('b', null, p.name), h('span', null, `${p.pos} ${p.team}, ${money(p.salary)}`),
    h('em', null, p.pool ? 'In your pool' : p.points >= 1 ? p.points.toFixed(1) + ' points' : ''), p.practice ? h('small', null, upper(p.practice.split('. Last checked')[0])) : null);
}

// what we know about why: his own facts, else his team's news, else that there is none, or that nobody has looked
function reasons(p) {
  const facts = [STATUS[p.status] && { text: STATUS[p.status], tone: p.status === 'Q' ? 'warn' : 'down' }, ...p.why].filter(Boolean);
  if (facts.length) return bullets(facts);
  const o = S.week.out, team = o.teams.find((t) => t.team === p.team);
  if (team) return [h('p', null, 'Nothing on him. On his team:'), bullets(team.lines)];
  return h('p', null, o.known ? `No news on him or ${p.team}. His number is his usual role.` : 'Team news needs a sync first.');
}

const PANELS = {
  // a player with no projection: the charts and the full panel (build.js) have everyone else
  player({ id }) {
    const p = byId(id);
    if (!p) return h('div', { cls: 'sheet' }, h('h2', null, 'Not on this slate'),
      h('p', null, 'The last sync took him off. Use Find a player to look up someone else.'));
    const where = `${p.pos} ${p.team}${p.opp ? ' v ' + p.opp : ''}${p.kickoff ? ', ' + p.kickoff : ''}, ${money(p.salary)}`;
    const said = has(p.value) ? 'points ' + (p.value < 0 ? 'below' : 'above') + ' his price' : has(p.points) ? 'This sync has no value for him' : 'No projection, so no value yet';
    return h('div', { cls: 'sheet who' },
      h('div', null, h('h2', null, p.name), h('span', { cls: 'sub' }, where)),
      h('div', null, has(p.value) ? h('b', { cls: 'big' }, Math.abs(p.value).toFixed(1)) : null, h('span', { cls: 'sub' }, said)),
      h('section', null, h('h3', null, 'Why'), reasons(p)),
      p.pool ? h('p', null, KIND[p.pool] + '.') : null);
  },
  hurt() {
    const all = S.week.players.filter((p) => STATUS[p.status]), sat = S.week.players.filter((p) => p.missed && !STATUS[p.status]);
    return h('div', { cls: 'sheet' }, h('h2', null, all.length && sat.length ? 'Status or missed practice' : 'Everyone with a status'), S.week.out.read ? h('p', { cls: 'sub' }, `Injury reports read ${S.week.out.read}.`) : null, [...Object.entries(STATUS).filter(([c]) => c !== 'IR'), ['', 'Missed practice, no status yet'], ['IR', STATUS.IR]].map(([code, word]) => {
      const list = code ? all.filter((p) => p.status === code) : sat;
      return list.length ? h('section', null, h('h3', null, `${word}, ${list.length}`), list.map(playerRow)) : null;
    }), S.week.out.practice ? h('p', { cls: 'note' }, S.week.out.practice) : null);
  },
  health() {
    const w = S.week, bad = w.sources.filter((s) => s.state !== 'ok'), old = { failed: 'down', pending: 'warn', old: 'warn' }, good = w.sources.length - bad.length;
    const sheet = S.lost ? 'The page lost its server. In a terminal, run dfs week serve, then open the link it prints.'
      : w.sheet.closed ? w.sheet.says
      : w.sheet.error ? 'Your sheet could not be read, so your pool is from the last sync: ' + w.sheet.error
        : w.sheet.read ? `${w.sheet.title}, read ${w.sheet.read_at}.` : 'No sheet connected. Your pool is from the last sync.';
    return h('div', { cls: 'sheet' }, h('h2', null, 'Is the data fresh?'),
      h('section', null, h('h3', null, 'Your sheet'), h('p', null, sheet)),
      h('section', null, h('h3', null, 'Needs a look'), w.stale.length
        ? bullets(w.stale.map((n) => ({ text: n.text, tone: n.fix ? 'warn' : '', ask: n.fix })))
        : h('p', null, 'Nothing is out of date.')),
      h('section', null, h('h3', null, 'Sources'), h('p', null, `${good} of ${w.sources.length} read in the last sync.`),
        bullets(bad.map((s) => ({ text: sourceName(s.name), tone: old[s.state],
          small: s.state === 'failed' ? [s.at && `What you see is from ${s.at}.`, s.error].filter(Boolean).join(' ') : s.state === 'old' ? 'Last read ' + s.at + '.' : 'Not published yet. The next sync tries again.' })))),
      w.sheet.closed ? null : h('button', { type: 'button', cls: 'go', on: { click: () => open({ kind: 'run', command: 'dfs sync' }) } }, 'Sync'));
  },
};

let drawn = ''; // which panel is on show
function drawPanel() {
  const at = S.panel, team = !at ? '' : at.kind === 'player' ? (byId(at.id) || {}).team : at.kind === 'game' && G[at.id] ? G[at.id].h : at.kind === 'team' ? at.id : '';
  const color = S.week && S.week.colors[team];
  const opens = document.body.classList.contains('open') !== !!at, room = () => {
    document.body.classList.toggle('open', !!at);
    draw(); // the board gives way to the panel, and the panel's own templates fill
    drawHealth(); // the line is shorter beside the panel, so it is never cut off
  };
  document.body.classList.toggle('teamed', !!color);
  if (color) for (const id of ['glow', 'panel']) $(id).style.setProperty('--team', color); // only where it is used: on the root it restyles the whole page
  $('panel').inert = !at;
  for (const [id, kind] of [['out', 'out'], ['health', 'health'], ['ask-open', 'chat'], ['job-see', 'job']]) $(id).setAttribute('aria-expanded', String(!!at && at.kind === kind));
  if (opens) glide('#out,#run-open,#find,#ask-open,#old,#sub>.w>:last-child', room); else room();
  if (!at) { drawn = ''; return; }
  const sheet = PANELS[at.kind](at), same = drawn === at.kind + (at.id || ''); // the same panel again, after a press or a save, does not fade in again
  drawn = at.kind + (at.id || ''); sheet.classList.toggle('still', same);
  $('back').hidden = !S.back;
  if (S.back) $('back').textContent = 'Back to ' + BACK[S.back.kind];
  $('panel').classList.toggle('backed', !!S.back);
  if ($('body').firstChild === sheet) return; // the chat keeps its one element, so typing survives a refresh
  const all = () => [...$('body').querySelectorAll('button,a,input,select,textarea')], held = all().indexOf(document.activeElement);
  const key = held >= 0 && document.activeElement.textContent;
  $('body').replaceChildren(sheet);
  if (held >= 0) { const now = all(); ((now[held] && now[held].textContent === key && now[held]) || now.find((n) => n.textContent === key) || now[held] || $('shut')).focus({ preventScroll: true }); }
}

// Lock, Close and More reflow beside the panel: what he pressed stays where it was on the screen
function staying(el) {
  if (!el || S.view === 'build' || !el.isConnected || !$('main').contains(el)) return () => {};
  const top = el.getBoundingClientRect().top, t0 = performance.now();
  let his = false;
  const mine = () => { his = true; }, hold = () => {
    if (his || !el.isConnected || performance.now() - t0 > 700) { removeEventListener('wheel', mine); return; }
    const by = el.getBoundingClientRect().top - top;
    if (Math.abs(by) >= 1) window.scrollBy(0, by);
    requestAnimationFrame(hold);
  };
  return () => { addEventListener('wheel', mine, { once: true, passive: true }); hold(); };
}

const BACK = { player: 'the player', compare: 'both players', team: 'team usage', start: 'the suggestions', out: 'who is out', hurt: 'everyone with a status', chat: 'the chat', health: 'the data', game: 'the game', job: 'the output', run: 'Run' };
// `from` is what he pressed: where the focus goes back to, and whether it was inside the panel (then there is a way back)
// `next`: the arrows went on to the next player, so the way back stays
function open(at, from = S.from, next = false) {
  if (!S.week) { S.early = [at, from]; return; } // pressed before the week was read: it opens as soon as it is
  const was = S.panel, inside = was && from && $('panel').contains(from);
  if (next) { /* as it was */ } else if (!inside) { S.back = null; if (from) S.opener = from; } else if (from !== $('back') && BACK[was.kind] && was.kind !== at.kind) S.back = { ...was, top: $('panel').scrollTop, back: S.back };
  else if (S.back && S.back.kind === at.kind) S.back = null;
  // he opens as he is this week unless what was pressed (or the way back) says which week
  if (at.kind === 'player') { const was1 = board.state.wkc; board.state = { ...board.state, wkc: at.wk || 0, tab: at.wk ? 'Weeks' : was1 ? 'Why' : board.state.tab }; }
  board.state = { ...board.state, quick: !!was, an: board.state.an + 1, menu: '' };
  S.panel = at;
  const stay = inside ? () => {} : staying(from);
  drawPanel();
  stay();
  $('panel').scrollTop = at.top || 0;
  if (!$('panel').contains(document.activeElement)) $('panel').focus({ preventScroll: true });
}

function shut() {
  if (!S.panel) return;
  S.panel = S.back = null;
  const stay = staying(S.opener);
  drawPanel();
  stay();
  const back = S.opener && (S.opener.isConnected ? S.opener : S.opener.id && $(S.opener.id));
  if (back) back.focus({ preventScroll: true });
  S.opener = null;
}
function goBack() { const at = S.back; S.back = at.back || null; S.from = $('back'); open(at); $('panel').focus({ preventScroll: true }); }

// a short answer at the bottom of the page that leaves by itself
let toastTimer = 0;
function toast(text) {
  const box = $('toast');
  clearTimeout(toastTimer);
  box.textContent = text;
  toastTimer = setTimeout(() => { box.textContent = ''; }, 4000 + text.length * 45);
}
const toggle = (kind) => (S.panel && S.panel.kind === kind ? shut() : open({ kind }));

// -- find a player
// a player by any words of his name, position or team; then by his initials; then by a name he half remembers
const words = (p) => p.words || (p.words = (plain(p.name) + ' ' + p.pos.toLowerCase() + ' ' + p.team.toLowerCase() + ' ' + plain(S.week.cities[p.team] || '') + (p.pos === 'DST' ? ' defense' : '')).split(' '));
const cityWords = (t) => plain(S.week.cities[t] || '').split(' ').filter((w) => !['new', 'bay', 'city'].includes(w));
function people(typed, paged) {
  const all = S.week.players, list = all.filter((p) => typed.every((t) => (posOf(t) && p.pos === posOf(t)) || words(p).some((w) => w.startsWith(t))));
  const named = (p) => plain(p.name).split(' ').some((w) => w.startsWith(typed[0]));
  const his = (p) => typed.includes(p.team.toLowerCase()); // "dal wrs" are Dallas's before anyone called Dalen
  if (list.length) return list.sort((a, b) => his(b) - his(a) || named(b) - named(a));
  const whole = typed.join(''), some = all.filter((p) => plain(p.name).replace(/ /g, '').includes(whole) || (whole.length > 2 && initials(p.name) === whole));
  if (some.length || whole.length < 4 || paged) return some; // a page he named outright needs no near misses
  const near = (p) => Math.max(fits(whole, plain(p.name).replace(/ /g, '')), typed.reduce((a, t) => Math.min(a, best(t, words(p))), 1));
  return all.map((p) => [near(p), p]).filter(([v]) => v >= 0.5).sort((a, b) => b[0] - a[0]).map(([, p]) => p);
}
// "is gibbs playing": whoever is named outright somewhere in a longer question, by the most of his name
function inside(typed) {
  const hits = S.week.players.filter((p) => p.pos !== 'DST').map((p) => { const own = plain(p.name).split(' '), n = typed.filter((t) => t.length > 2 && own.includes(t)); return [n.length, n.includes(plain(surname(p.name)).split(' ').pop()), p]; });
  const most = Math.max(0, ...hits.map(([n]) => n)), by = (t) => hits.filter(([n, , p]) => n && plain(p.name).split(' ').includes(t)), lasts = (t) => by(t).some(([, last]) => last);
  // "patrick mahomes" with neither man here: a first and a last name of two others is nobody
  const [a, b] = typed, odd = (t) => !by(t).length && !MEANS[t] && !places([t]).length, only = (p) => typed.some((t) => by(t).length === 1 && by(t)[0][2] === p); // one Bijan is enough
  if (most === 1 && typed.length === 2 && plain($('q').value) === typed.join(' ') && ((!lasts(a) && by(a).length && lasts(b)) || odd(a) || odd(b))) return [];
  const top = hits.filter(([n, last, p]) => most && n === most && (last || n > 1 || only(p))).map(([, , p]) => p), used = top.flatMap((p) => plain(p.name).split(' '));
  return [...top, ...hits.filter(([n, , p]) => n && n < most && only(p) && typed.some((t) => !used.includes(t) && plain(p.name).split(' ').includes(t))).map(([, , p]) => p)]
    .sort((x, y) => typed.findIndex((t) => plain(x.name).split(' ').includes(t)) - typed.findIndex((t) => plain(y.name).split(' ').includes(t))); // in the order he typed them
}
// a game, by either team or both ("buf mia", "cowboys game")
function matchups(typed) {
  const ts = typed.filter((t) => !['game', 'games', 'matchup', 'vs', 'at', 'new', 'bay', 'city'].includes(t)), of = (t) => Object.keys(S.week.cities).filter((c) => c.toLowerCase() === t || (t.length > 2 && cityWords(c).includes(t)));
  const sets = ts.map(of);
  if (!ts.length || sets.some((l) => !l.length)) return [];
  return GK.filter((z) => sets.every((l) => l.some((c) => G[z].a === c || G[z].h === c))).slice(0, 2)
    .map((z) => ({ title: `${G[z].a} at ${G[z].h}`, what: 'The game: total, spread, pace, weather, and both teams', go: () => open({ kind: 'game', id: z }) }));
}
// everything that fits: a list made from his words, games, pages, what a number means, players (whoever he named outright
// first), and Claude for the rest
const SHOW = 8;
function found() {
  const q = heard($('q').value);
  if (q.length < 2 || !S.week) return null;
  const typed = gist(q), made = S.week.board.players.length ? asked(typed) : null, to = places(typed).slice(0, 4), outright = to.some((z) => z.fit >= 0.85);
  const few = typed.filter((t) => !['player', 'players'].includes(t)), all = people(q.split(' '), outright), some = all.length ? all : people(few.length ? few : typed, outright), deep = some.length ? [] : inside(typed), who = some.length ? some : deep;
  const full = (p) => plain(p.name) === q || typed.some((t) => t.length > 2 && plain(p.name).split(' ').includes(t));
  const sure = who.some((p) => p.pos !== 'DST' && full(p)) && !(deep.length && (outright || made));
  const asks = /\b(mean|means|meaning|define|definition|what is|whats)\b/.test(q), key = typed.filter((t) => !/^(mean|means|meaning|define|definition)$/.test(t));
  const terms = key.length ? GLOSS.filter(([t]) => rate(key, plain(t).split(' '), []) >= (asks ? 0.75 : 0.94)).slice(0, 2).map(([title, what]) => ({ title, what, go: toPlace('#more/Glossary', 'number-words') })) : [];
  const week = (q.match(/\bweek (\d{1,2})\b/) || [])[1], past1 = week && +week >= 1 && +week < S.week.week ? [{ title: `Week ${+week}`, what: 'How it went, contest by contest', go: toPlace('#close/' + +week) }] : [];
  const games = matchups(typed), list = made ? [{ title: made.title, what: made.what, go: toSlate(made.set) }] : [];
  const first = to.filter((z) => !sure && z.fit >= 0.85), rest = to.filter((z) => !first.includes(z)), exact = first.filter((z) => rate(firm(typed), z.names, []) >= 0.94 && z.names.length <= typed.length + 1);
  const room = Math.max(3, SHOW - games.length - list.length - terms.length - past1.length - to.length), named = who.slice(0, room);
  const l = sure ? [...named, ...games, ...list, ...past1, ...rest, ...terms] : asks && terms.length ? [...terms, ...games, ...first, ...list, ...named, ...rest]
    : [...past1, ...games, ...exact, ...list, ...first.filter((z) => !exact.includes(z)), ...terms, ...named, ...rest];
  const said = $('q').value.trim(), two = versus(said);
  if (two) {
    const side = (z) => ({ title: z.map((p) => p.name).join(z.length > 2 ? ', ' : ' and '), what: 'Side by side: value, points, ownership, matchup and news', go: () => open({ kind: 'compare', id: z.map((p) => p.id).join('-'), ids: z.map((p) => p.id) }) });
    const bare = two.l.filter((p) => !BY['p' + p.id]), ready = two.l.length > 1 && !bare.length;
    l.splice(0, l.length, ...(ready ? [side(two.l), ...two.also.filter(([, p]) => BY['p' + p.id]).slice(0, 2).map(([i, p]) => side(two.l.map((z, j) => (j === i ? p : z))))] : []), ...two.l, ...(two.l.length < 2 ? two.also.slice(0, SHOW - 1).map(([, p]) => p) : l.filter((p) => !two.l.includes(p) && !p.go)));
    l.note = two.gone ? `\u201c${two.gone}\u201d is not on this slate${two.l.length > 1 ? ': left out.' : ', so there is no one to compare.'}` : bare.length ? `${bare.map((p) => p.name).join(' and ')} ${bare.length > 1 ? 'have' : 'has'} no projection, so there is nothing to compare.` : two.past ? 'Three players at a time: the rest were left out.' : '';
  }
  l.more = Math.max(0, two && two.l.length < 2 ? two.also.length + 1 - SHOW : who.length - room);
  l.none = !l.length;
  if (l.length < 4 && q.length > 3) l.push({ title: 'Ask Claude', what: `\u201c${said}\u201d`, go: () => askClaude(said) });
  return l;
}

function drawHits() {
  const list = found(), box = $('hits'), q = $('q');
  box.hidden = !list;
  q.setAttribute('aria-expanded', String(!!list));
  S.hit = Math.max(0, Math.min(S.hit, (list || []).length - 1));
  if (list && list.length) q.setAttribute('aria-activedescendant', 'hit' + S.hit); else q.removeAttribute('aria-activedescendant');
  if (!list) return;
  box.replaceChildren(...(list.length ? list.map((p, i) => h('button', { type: 'button', cls: 'hit', role: 'option', id: 'hit' + i,
    tabindex: '-1', 'aria-selected': String(i === S.hit), on: { mousedown: (e) => e.preventDefault(), mousemove: () => { if (S.hit !== i) { S.hit = i; drawHits(); } }, click: () => pick(p) } },
  ...(p.go ? [h('b', null, p.title), h('span', { cls: 'to' }, p.what)] : [h('b', null, p.name), h('span', null, `${p.pos} ${p.team} ${money(p.salary)}`), h('em', { cls: p.status === 'Q' ? 't-warn' : 't-down' }, STATUS[p.status] || ''), h('strong', null, p.points >= 1 && has(p.value) ? sg(p.value) : '')])))
    .concat(list.more ? [h('p', { cls: 'hint' }, `${list.more} more players. Keep typing.`)] : [])
    .concat(list.note ? [h('p', { cls: 'hint' }, list.note)] : [])
    .concat(list.none ? [h('p', { cls: 'hint' }, 'No player, team or page by that name on this slate.')] : [])
    : [h('p', { cls: 'hint' }, 'No player, team or page by that name on this slate.')]));
}

function pick(p) {
  $('q').value = ''; S.hit = 0; drawHits();
  S.from = $('q');
  if (p.go) { $('q').blur(); p.go(); return; }
  open({ kind: 'player', id: p.id });
}

$('q').addEventListener('input', () => { S.hit = 0; drawHits(); });
$('q').addEventListener('blur', () => { $('hits').hidden = true; $('q').setAttribute('aria-expanded', 'false'); });
$('q').addEventListener('focus', drawHits);
$('run-open').addEventListener('click', () => toggle('run'));
$('q').addEventListener('keydown', (e) => {
  const list = found() || [];
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); S.hit += e.key === 'ArrowDown' ? 1 : -1; drawHits(); }
  else if (e.key === 'Enter' && list[S.hit]) { e.preventDefault(); pick(list[S.hit]); }
  else if (e.key === 'Escape') { e.stopPropagation(); $('q').value = ''; drawHits(); $('q').blur(); }
});
document.addEventListener('keydown', (e) => {
  const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName);
  if (e.key === '/' && !typing && !e.metaKey && !e.ctrlKey && !e.altKey) { e.preventDefault(); $('q').focus(); }
  else if (e.key === 'Escape') shut();
});
$('out').addEventListener('click', () => toggle('out'));
$('health').addEventListener('click', () => toggle('health'));
$('shut').addEventListener('click', shut);
$('back').addEventListener('click', goBack);
// Firefox does not focus a pressed button, so the page remembers what he pressed
document.addEventListener('click', (e) => { S.from = e.target.closest('button,a,input') || null; S.top = window.scrollY; }, true);
new ResizeObserver(() => document.documentElement.style.setProperty('--top', $('top').offsetHeight + 'px')).observe($('top'));
window.addEventListener('popstate', (e) => { if (!S.week) return; tops[spot1] = window.scrollY; spot1 = (e.state || {}).spot1 || ''; goPlace(location.hash); const top = tops[spot1] || 0; requestAnimationFrame(() => window.scrollTo(0, top)); });

// -- the data: read once, then again whenever a command has rebuilt the page's files
function say(text) { $('say').textContent = text; }

let readAt = 0;
async function load() {
  const first = !S.week, before = pool.no;
  const week = await get('/api/week');
  if (pool.sending || pool.no !== before) { if (!first) return setTimeout(load, 400); } // read before his last press reached the sheet
  S.week = week;
  setBoard(week.board, week.colors);
  if (first) resumePresses();
  if (first || !board.state.ro) board.state.ti = NOW;
  readAt = Date.now();
  settlePlan();
  if (!first) drawMain(); else { if (!goPlace(location.hash)) show(S.week.now, false); history.replaceState({ spot1 }, '', '#' + placeNow()); } // so Back has the first place to come back to
  drawHealth();
  if (S.panel) drawPanel();
  if (S.early) { const [at, from] = S.early; S.early = null; open(at, from); }
}

let timer = 0, asking = false;
async function poll(back) {
  if (asking) return;
  asking = true;
  clearTimeout(timer);
  try {
    const now = await get('/api/status');
    const again = S.lost || (back === true && Date.now() - readAt > (pending() ? 1500 : 20000)); // his sheet may have changed while he was away
    S.lost = false; S.claude = now.claude;
    noticeRun(now);
    noticeChat(now);
    if (!S.week || again || now.page_stamp !== S.week.stamp) await load();
    say('');
  } catch (e) {
    S.lost = !!e.lost;
    if (!e.status && !e.lost) console.error(e);
    say(S.lost ? '' : e.status === 403 ? 'This tab is from an earlier run. Open the link dfs week serve printed.'
      : e.status ? 'Could not read the week: ' + e.message + '. Trying again.' : 'The page hit a problem: ' + e.message + '. Reload it.');
  }
  drawHealth();
  asking = false;
  timer = setTimeout(poll, document.hidden ? 60000 : POLL_MS); // behind another tab it only looks in
}
window.addEventListener('focus', () => poll(true));
document.addEventListener('visibilitychange', () => { if (!document.hidden) poll(true); }); // coming back to the page asks at once, not in five seconds
