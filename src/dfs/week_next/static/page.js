const meta = (name) => document.querySelector(`meta[name="${name}"]`).content;
const TOKEN = meta('dfs-token');
const $ = (id) => document.getElementById(id);
const POLL_MS = 5000;
const VIEWS = { build: 'Build', lock: 'Lock', close: 'Close', more: 'More' };
const KIND = { Cash: 'In your cash pool', GPP: 'In your GPP pool', Both: 'In both your pools' };
const STATUS = { OUT: 'Out', IR: 'Injured reserve', D: 'Doubtful', Q: 'Questionable' };

// what the page is showing; `week` is the last /api/week answer
const S = { week: null, view: '', panel: null, hit: 0, opener: null, lost: false, claude: null };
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
const has = (v) => v !== null && v !== undefined;
const signed = (v) => (v < 0 ? '\u2212' : '+') + Math.abs(v).toFixed(1);
const money = (v) => (has(v) ? '$' + v.toLocaleString('en-US') : 'no salary');
const share = (v) => (has(v) ? Math.round(v) + '%' : '\u2013');
const plain = (s) => s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/[^a-z0-9 ]/g, '');
const withToken = (path) => path + (path.includes('?') ? '&' : '?') + 't=' + encodeURIComponent(TOKEN);
const current = (view) => withToken('/') + '#' + view;
const byId = (id) => S.week.players.find((p) => p.id === id);

async function call(path, options) {
  const r = await fetch(withToken(path), options), body = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(body.error || 'the server answered ' + r.status), { status: r.status, body });
  return body;
}
const get = (path) => call(path);
const post = (path, data) => call(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data || {}) });

// -- the header
function drawDays() {
  $('days').replaceChildren(...Object.entries(VIEWS).map(([k, label]) =>
    h('button', { type: 'button', 'aria-current': k === S.view ? 'page' : null, on: { click: () => show(k) } }, label)));
}

function drawHealth() {
  const w = S.week, box = $('health');
  let tone = 'ok', text;
  if (S.lost) { tone = 'bad'; text = 'The page lost its server. Run dfs week serve again.'; }
  else if (!w) return;
  else {
    if (w.sheet.closed) tone = 'bad';
    else if (w.sheet.error || w.stale.some((n) => n.fix) || w.sources.some((s) => s.state === 'failed')) tone = 'warn';
    text = [w.synced ? 'Synced ' + w.synced : 'Nothing synced yet', w.locks && !S.panel && 'Locks ' + w.locks].filter(Boolean).join('. ');
  }
  box.className = 'quiet ' + tone;
  box.title = text;
  box.lastElementChild.textContent = text;
}

// -- the views: this step has the frame; each view's own content moves over in the steps after it
function factsRow(day) {
  return h('div', { cls: 'facts' }, S.week.facts[day].filter((f) => f.value !== '-').map((f) =>
    h('div', { cls: 'fact ' + f.tone }, h('span', null, f.label), h('b', null, f.value), h('span', null, f.note))));
}

function drawMain() {
  const box = $('main');
  if (!S.week) return;
  if (S.view === 'more') {
    box.replaceChildren(h('h2', null, 'Everything else'),
      h('p', { cls: 'lead' }, 'These open on the current page until they move here.'),
      h('div', { cls: 'links' }, S.week.more.map((g) => h('section', null, h('h3', null, g.title),
        g.links.map((l) => h('a', { href: current(l.view) }, l.label))))));
    return;
  }
  const name = VIEWS[S.view];
  box.replaceChildren(h('h2', null, name), factsRow(S.view),
    h('p', { cls: 'lead' }, `${name} has not moved here yet. Search, player details and who is out already work on this page.`),
    h('a', { cls: 'go', href: current(S.view) }, `Open ${name} on the current page`));
}

function show(view, push = true) {
  if (!VIEWS[view]) return;
  S.view = view;
  if (push) history.replaceState(null, '', '#' + view);
  drawDays(); drawMain();
}

// -- the one panel: a player, who is out, or the data's health. Nothing else on the page opens anywhere else
function bullets(items) {
  return h('ul', null, items.map((i) => h('li', { cls: 't-' + (i.tone || 'none') }, h('span', null, i.text),
    i.small ? h('small', null, i.small) : null, i.ask ? h('button', { type: 'button', cls: 'text', on: { click: () => askClaude(i.ask) } }, `Ask Claude to \u201c${i.ask}\u201d`) : null)));
}

function playerRow(p) {
  const status = STATUS[p.status] || p.status;
  return h('button', { type: 'button', cls: 'row', 'data-player': p.id, on: { click: () => open({ kind: 'player', id: p.id }) } },
    h('b', null, p.name), h('span', null, `${p.pos} ${p.team}`),
    h('em', { cls: p.status === 'Q' ? 't-warn' : 't-down' }, status));
}

const PANELS = {
  player({ id }) {
    const p = byId(id);
    if (!p) return h('div', { cls: 'sheet' }, h('h2', null, 'Not on this slate'),
      h('p', null, 'The last sync took him off. Use Find a player to look up someone else.'));
    const where = `${p.pos} ${p.team}${p.opp ? ' v ' + p.opp : ''}${p.kickoff ? ', ' + p.kickoff : ''}, ${money(p.salary)}`;
    const said = has(p.value) ? 'points ' + (p.value < 0 ? 'below' : 'above') + ' his price' : 'No projection, so no value yet';
    const range = has(p.floor) && has(p.ceiling) ? `${Math.round(p.floor)} to ${Math.round(p.ceiling)}` : '\u2013';
    const facts = [STATUS[p.status] && { text: STATUS[p.status], tone: p.status === 'Q' ? 'warn' : 'down' }, ...p.why].filter(Boolean);
    return h('div', { cls: 'sheet who' },
      h('div', null, h('h2', null, p.name), h('span', { cls: 'sub' }, where)),
      h('div', null, has(p.value) ? h('b', { cls: 'big' }, signed(p.value)) : null, h('span', { cls: 'sub' }, said)),
      h('section', null, h('h3', null, 'Why'), facts.length ? bullets(facts) : h('p', null, 'No news on him or his team. His number is his usual role.')),
      h('dl', null, [['Points', has(p.points) ? p.points.toFixed(1) : '\u2013'], ['Range', range], ['Cash own', share(p.own.cash)],
        ['GPP own', share(p.own.gpp)]].map(([t, v]) => h('div', null, h('dt', null, t), h('dd', null, v)))),
      h('section', null, h('h3', null, 'Your pool'), h('p', null, KIND[p.pool] || 'Not in your pool.'),
        h('a', { cls: 'go', href: current('best') }, 'Change your pool on the current page')));
  },
  out() {
    const o = S.week.out, mine = o.mine.map(byId).filter(Boolean);
    return h('div', { cls: 'sheet' }, h('h2', null, 'Who is out'),
      h('section', null, h('h3', null, 'In your pool'),
        mine.length ? mine.map(playerRow) : h('p', null, 'Nobody in your pool is out, doubtful or questionable.')),
      o.teams.map((t) => h('section', null, h('h3', null, t.team), bullets(t.lines))),
      o.teams.length ? null : h('p', null, o.known ? 'No team on this slate is missing a key player.'
        : 'Team news needs a sync first.'),
      o.known ? null : h('button', { type: 'button', cls: 'go', on: { click: () => open({ kind: 'run', command: 'dfs sync' }) } }, 'Sync'));
  },
  health() {
    const w = S.week, bad = w.sources.filter((s) => s.state !== 'ok'), good = w.sources.length - bad.length;
    const sheet = w.sheet.closed ? `${w.sheet.title} is closed. Start the new week before you sync, build or pick.`
      : w.sheet.error ? 'Your sheet could not be read, so your pool is from the last sync: ' + w.sheet.error
        : w.sheet.read ? `${w.sheet.title}, read just now.` : 'No sheet connected. Your pool is from the last sync.';
    return h('div', { cls: 'sheet' }, h('h2', null, 'Is the data fresh?'),
      h('section', null, h('h3', null, 'Your sheet'), h('p', null, sheet)),
      h('section', null, h('h3', null, 'Needs a look'), w.stale.length
        ? bullets(w.stale.map((n) => ({ text: n.text, tone: n.fix ? 'warn' : '', ask: n.fix })))
        : h('p', null, 'Nothing is out of date.')),
      h('section', null, h('h3', null, 'Sources'), h('p', null, `${good} of ${w.sources.length} read.`),
        bullets(bad.map((s) => ({ text: s.name, tone: s.state === 'failed' ? 'down' : 'warn',
          small: s.state === 'failed' ? s.error : 'Not published yet. The next sync tries again.' })))),
      h('button', { type: 'button', cls: 'go', on: { click: () => open({ kind: 'run', command: 'dfs sync' }) } }, 'Sync'));
  },
};

function drawPanel() {
  const at = S.panel, team = at && at.kind === 'player' ? (byId(at.id) || {}).team : '';
  const color = S.week && S.week.colors[team];
  document.body.classList.toggle('open', !!at);
  document.body.classList.toggle('teamed', !!color);
  if (color) document.documentElement.style.setProperty('--team', color);
  $('panel').inert = !at;
  for (const [id, kind] of [['out', 'out'], ['health', 'health'], ['ask-open', 'chat'], ['job-see', 'job']]) $(id).setAttribute('aria-expanded', String(!!at && at.kind === kind));
  drawHealth(); // the line is shorter beside the panel, so it is never cut off
  if (!at) return;
  const sheet = PANELS[at.kind](at);
  if ($('body').firstChild !== sheet) $('body').replaceChildren(sheet); // the chat keeps its one element, so typing survives a refresh
}

function open(at, from) {
  if (!S.week) return;
  if (!S.panel) S.opener = from || document.activeElement;
  S.panel = at;
  drawPanel();
  $('panel').scrollTop = 0;
  $('shut').focus({ preventScroll: true });
}

function shut() {
  if (!S.panel) return;
  S.panel = null;
  drawPanel();
  if (S.opener && S.opener.isConnected) S.opener.focus({ preventScroll: true });
  S.opener = null;
}
const toggle = (kind) => (S.panel && S.panel.kind === kind ? shut() : open({ kind }));

// -- find a player
function found() {
  const q = plain($('q').value.trim());
  if (q.length < 2 || !S.week) return null;
  return S.week.players.filter((p) => plain(p.name).includes(q)).slice(0, 7);
}

function drawHits() {
  const list = found(), box = $('hits'), q = $('q');
  box.hidden = !list;
  q.setAttribute('aria-expanded', String(!!list));
  S.hit = Math.max(0, Math.min(S.hit, (list || []).length - 1));
  if (list && list.length) q.setAttribute('aria-activedescendant', 'hit' + S.hit); else q.removeAttribute('aria-activedescendant');
  if (!list) return;
  box.replaceChildren(...(list.length ? list.map((p, i) => h('button', { type: 'button', cls: 'hit', role: 'option', id: 'hit' + i,
    tabindex: '-1', 'aria-selected': String(i === S.hit), on: { mousedown: (e) => e.preventDefault(), click: () => pick(p) } },
  h('b', null, p.name), h('span', null, `${p.pos} ${p.team} ${money(p.salary)}`), h('strong', null, has(p.value) ? signed(p.value) : '')))
    : [h('p', { cls: 'hint' }, 'Nobody on this slate by that name. Try his last name.')]));
}

function pick(p) {
  $('q').value = ''; S.hit = 0; drawHits();
  open({ kind: 'player', id: p.id }, $('q'));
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
window.addEventListener('hashchange', () => show(location.hash.slice(1), false));

// -- the data: read once, then again whenever a command has rebuilt the page's files
function say(text) { $('say').textContent = text; }

async function load() {
  const first = !S.week;
  S.week = await get('/api/week');
  $('old').href = current(S.week.now);
  if (first) show(VIEWS[location.hash.slice(1)] ? location.hash.slice(1) : S.week.now, false); else drawMain();
  drawHealth();
  if (S.panel) drawPanel();
}

let timer = 0, asking = false;
async function poll() {
  if (asking) return;
  asking = true;
  clearTimeout(timer);
  try {
    const now = await get('/api/status');
    const back = S.lost;
    S.lost = false; S.claude = now.claude;
    noticeRun(now);
    if (!S.week || back || now.page_stamp !== S.week.stamp) await load();
    say('');
  } catch (e) {
    S.lost = e instanceof TypeError;
    if (!S.lost) say('Could not read the week: ' + e.message + '. Trying again.');
  }
  drawHealth();
  asking = false;
  timer = setTimeout(poll, POLL_MS);
}
window.addEventListener('focus', poll); // coming back to the page asks at once, not in five seconds
