// -- Run something: every command as a form in the one panel, and the strip that says what is running
const job = { id: null, command: '', from: '', t0: 0, usual: null, lines: [], state: '', code: null, es: null, seen: null };
let COMMANDS = null;
const took = (s) => { const n = Math.max(0, Math.round(s)); return n < 60 ? n + 's' : Math.floor(n / 60) + 'm ' + String(n % 60).padStart(2, '0') + 's'; };
const about = (s) => (s < 50 ? 'seconds' : s < 90 ? 'about a minute' : 'about ' + Math.round(s / 60) + ' minutes');
const quoted = (v) => (/^[\w@%+=:,./-]+$/.test(v) ? v : "'" + v.replace(/'/g, "'\\''") + "'");
const atEt = (iso) => new Date(iso).toLocaleString('en-US', { timeZone: 'America/New_York', weekday: 'short', hour: 'numeric', minute: '2-digit' }).replace(/ (AM|PM)/, (m) => m.toLowerCase()) + ' ET';
const nameOf = (command) => {
  const path = command.split(/\s+/).filter((w) => !w.startsWith('-')).join(' ');
  const known = COMMANDS && COMMANDS.panel.weekly.find((w) => path.startsWith(w.command));
  return known ? known.label : command.replace(/^dfs /, '');
};

async function commands() {
  if (!COMMANDS) COMMANDS = await get('/api/commands');
  return COMMANDS;
}

// the strip under the header: one line for whatever is running, here or in a terminal, and how the last one ended
function drawJob() {
  const box = $('job'), on = job.state;
  box.hidden = !on;
  document.body.classList.toggle('jobbed', !!on);
  if (!on) return;
  const running = on === 'running', secs = (Date.now() - job.t0) / 1000;
  box.className = on;
  $('job-what').textContent = running ? `${nameOf(job.command)} is running${job.from ? ' in ' + job.from : ''}${job.t0 ? ', ' + took(secs) : ''}`
    : on === 'done' ? nameOf(job.command) + ' finished' : nameOf(job.command) + (on === 'stopped' ? ' was stopped' : ' stopped with an error');
  const last = job.lines.length ? job.lines[job.lines.length - 1].trim() : '';
  $('job-more').textContent = running ? (job.usual ? `Usually ${about(job.usual)}. ` : '') + 'You can keep working.' : last;
  box.style.setProperty('--part', running && job.usual ? Math.min(95, secs / job.usual * 100).toFixed(1) + '%' : '0%');
  $('job-see').hidden = !job.id;
  $('job-stop').hidden = !running || !job.id;
  $('job-shut').hidden = running;
}
setInterval(() => { if (job.state === 'running') drawJob(); }, 1000);

function followJob(id, command, started, usual) {
  if (job.es) job.es.close();
  Object.assign(job, { id, command, from: '', t0: started ? Date.parse(started) : Date.now(), usual: usual || null, lines: [], state: 'running', code: null });
  const listen = () => {
    const es = job.es = new EventSource(withToken('/api/jobs/stream?job=' + encodeURIComponent(id) + '&after=' + job.lines.length));
    es.onmessage = (m) => {
      const ev = JSON.parse(m.data);
      if (has(ev.line)) { job.lines.push(ev.line); addOutput(ev.line); }
      if ('end' in ev) { es.close(); job.es = null; finishJob(ev.end); }
    };
    es.onerror = () => { es.close(); if (job.id === id && job.state === 'running') setTimeout(listen, 1500); };
  };
  listen(); drawJob(); redrawRun();
}
function finishJob(code) {
  job.code = code; job.state = code === 0 ? 'done' : job.stopping ? 'stopped' : 'failed'; job.stopping = false; job.seen = job.id;
  drawJob(); redrawRun(); poll();
}
// what the server says is running: this page's job after a reload, or a command in a terminal or the chat
function noticeRun(now) {
  const run = now.run;
  if (run && !run.done && run.id !== job.id) { followJob(run.id, run.command, run.started, run.usual); return; }
  if (job.id && job.state === 'running') return;
  if (now.lock && (!run || run.done)) {
    Object.assign(job, { id: null, command: now.lock.command, from: now.lock.origin === 'chat' ? 'the chat' : now.lock.origin === 'button' ? 'another window' : 'a terminal',
      t0: now.lock.since ? Date.parse(now.lock.since) : 0, usual: null, lines: [], state: 'running' });
  } else if (!job.id && job.state === 'running') job.state = '';
  drawJob();
}

async function stopJob() {
  if (!job.id) return;
  job.stopping = true; $('job-more').textContent = 'Stopping';
  try { await post('/api/jobs/stop', { job: job.id }); } catch (e) { job.stopping = false; say(e.message); }
}
async function startJob(command, values, confirm) {
  const r = await post('/api/jobs/start', { command, values: values || {}, confirm: confirm || '' });
  const now = await get('/api/status').catch(() => ({}));
  followJob(r.job, r.command, now.run && now.run.started, now.run && now.run.usual);
}

// -- the panel: the week's commands, a search over the rest, one form at a time, and the output
let outBox = null;
function addOutput(text) {
  if (!outBox || !outBox.isConnected) return;
  const end = outBox.scrollHeight - outBox.scrollTop - outBox.clientHeight < 40;
  outBox.append(text + '\n');
  if (end) outBox.scrollTop = outBox.scrollHeight;
}
const redrawRun = () => { if (S.panel && S.panel.kind === 'job') drawPanel(); };

PANELS.job = () => {
  const running = job.state === 'running';
  outBox = h('pre', { cls: 'output', tabindex: '0', 'aria-label': 'Output' }, job.lines.length ? job.lines.join('\n') + '\n' : '');
  setTimeout(() => { if (outBox) outBox.scrollTop = outBox.scrollHeight; }, 0);
  return h('div', { cls: 'sheet' },
    h('div', null, h('h2', null, nameOf(job.command) + (running ? ', running' : job.state === 'done' ? ', finished' : ', stopped')), h('span', { cls: 'sub' }, job.command)),
    outBox, job.state === 'failed' ? h('p', null, 'Nothing here retries by itself. Ask Claude what went wrong, or run it again.') : null,
    h('div', { cls: 'acts' }, running ? h('button', { type: 'button', cls: 'chip', on: { click: stopJob } }, 'Stop')
      : [job.state === 'failed' && h('button', { type: 'button', cls: 'chip', on: { click: () => askClaude(`\`${job.command}\` stopped with an error. What went wrong? The last lines were:\n${job.lines.slice(-8).join('\n')}`) } }, 'Ask Claude'),
        h('button', { type: 'button', cls: 'chip', on: { click: () => open({ kind: 'run', command: job.command }) } }, 'Run it again')],
    h('button', { type: 'button', cls: 'chip', on: { click: () => open({ kind: 'run' }) } }, 'All commands')));
};

PANELS.run = (at) => {
  const box = h('div', { cls: 'sheet run' }, h('h2', null, 'Run something'), h('p', null, 'Loading the commands.'));
  commands().then((c) => { if (S.panel === at) box.replaceChildren(...(at.command ? runForm(c, at) : runList(c))); },
    (e) => box.replaceChildren(h('h2', null, 'Run something'), h('p', null, 'The commands could not be read: ' + e.message),
      h('button', { type: 'button', cls: 'chip', on: { click: () => open({ kind: 'run' }) } }, 'Try again')));
  return box;
};

function runList(c) {
  const button = (path, label, sub) => h('button', { type: 'button', cls: 'row two', on: { click: () => open({ kind: 'run', command: path }) } }, h('b', null, label), h('span', null, sub));
  const rest = h('div'), search = h('input', { type: 'text', placeholder: 'Find another command', 'aria-label': 'Find another command', on: { input: () => fill() } });
  const plainName = (p) => p.replace(/^dfs /, '');
  const fill = () => {
    const words = search.value.toLowerCase().split(/\s+/).filter(Boolean);
    const hit = (p) => { const f = c.forms[p], hay = (f.command + ' ' + f.label + ' ' + f.help).toLowerCase(); return words.every((w) => hay.includes(w)); };
    const row = (p) => button(p, plainName(p), c.forms[p].label || c.forms[p].help);
    const other = c.panel.other.filter(hit), setup = c.panel.advanced.filter(hit);
    rest.replaceChildren(...other.map(row), ...(setup.length ? [h('details', { open: words.length > 0 }, h('summary', null, 'Sheet setup and one-off fixes'), setup.map(row))] : []),
      ...(other.length || setup.length ? [] : [h('p', null, 'No command by that name. Ask Claude what you want to do instead.'),
        h('button', { type: 'button', cls: 'chip', on: { click: () => askClaude(search.value) } }, 'Ask Claude')]));
  };
  const recent = h('div'); drawRecent(recent); fill();
  return [h('h2', null, 'Run something'), h('section', null, h('h3', null, 'Every week'), c.panel.weekly.map((w) => button(w.command, w.label, w.when))),
    h('section', null, h('h3', null, 'Recent runs'), recent), h('section', { cls: 'every' }, h('h3', null, 'Everything else'), search, rest)];
}
async function drawRecent(box) {
  try {
    const { history } = await get('/api/jobs/history');
    box.replaceChildren(...(history.length ? history.slice(0, 5).map((r) => {
      const ok = r.rc === 0 && !r.stopped;
      return h('div', { cls: 'past-run' }, h('b', null, nameOf(r.command)), h('span', { cls: ok ? 't-up' : 't-down' }, ok ? 'Finished' : r.stopped ? 'Stopped' : 'Failed'),
        h('small', null, atEt(r.time) + (has(r.seconds) ? ', took ' + took(r.seconds) : '')));
    }) : [h('p', null, 'Nothing run from this page yet.')]));
  } catch (e) { box.replaceChildren(h('p', null, 'Recent runs could not be read: ' + e.message)); }
}

function runForm(c, at) {
  const words = at.command.split(/\s+/).filter(Boolean);
  const path = Object.keys(c.forms).filter((p) => (at.command + ' ').startsWith(p + ' ')).sort((a, b) => b.length - a.length)[0];
  const spec = c.forms[path];
  if (!spec) return runList(c);
  const weekly = c.panel.weekly.find((w) => w.command === path), labels = c.panel.labels[path] || {}, given = {};
  spec.fields.forEach((f) => { const i = f.flag ? words.indexOf(f.flag) : -1; if (i > 0) given[f.name] = f.kind === 'flag' ? true : (words[i + 1] || '').replace(/^<.*>$/, ''); });
  const start = { ...(weekly ? weekly.defaults : {}), ...given, ...(at.values || {}) }, inputs = {};
  const upFront = new Set([...(weekly ? weekly.common : spec.fields.slice(0, 4).map((f) => f.name)), ...spec.fields.filter((f) => f.required).map((f) => f.name), ...Object.keys(start)]);
  const shown = h('code'), wrong = h('p', { cls: 't-down', role: 'alert' });
  const read = () => Object.fromEntries(spec.fields.map((f) => {
    const el = inputs[f.name];
    // a box still holding the command's own default is left out: the command applies it anyway
    return [f.name, f.kind === 'flag' ? el.checked : f.default && el.value.trim() === String(f.default) ? '' : el.value.trim()];
  }));
  const preview = () => {
    const v = read(), out = [path], tail = [];
    spec.fields.forEach((f) => {
      const x = v[f.name];
      if (f.kind === 'flag') { if (x && f.flag) out.push(f.flag); } else if (x) { if (f.flag) out.push(f.flag, quoted(x)); else tail.push(...(f.many ? x.split(/[,;]/).map((q) => q.trim()).filter(Boolean) : [x]).map(quoted)); }
    });
    shown.textContent = [...out, ...tail].join(' ');
  };
  const field = (f) => {
    const on = { input: preview, change: preview }, id = 'opt-' + f.name, help = f.help && f.help !== labels[f.name] ? f.help : '';
    let el;
    if (f.kind === 'flag') el = h('input', { type: 'checkbox', id, on, checked: !!start[f.name] });
    else if (f.kind === 'choice') el = h('select', { id, on }, h('option', { value: '' }, f.default ? 'Usual (' + f.default + ')' : 'Usual'), f.choices.map((x) => h('option', { value: x, selected: start[f.name] === x }, x)));
    else el = h('input', { type: 'text', id, on, value: has(start[f.name]) ? String(start[f.name]) : f.default || '', placeholder: f.many ? 'Separate with commas' : null, autocomplete: 'off' });
    inputs[f.name] = el;
    const name = (labels[f.name] || f.question) + (f.required ? ' (needed)' : '');
    return h('div', { cls: 'field ' + f.kind, title: help || null }, f.kind === 'flag' ? [el, h('label', { for: id }, name)] : [h('label', { for: id }, name), el]);
  };
  const first = spec.fields.filter((f) => upFront.has(f.name)), more = spec.fields.filter((f) => !upFront.has(f.name));
  const typed = spec.confirm ? h('input', { type: 'text', id: 'opt-confirm', autocomplete: 'off' }) : null;
  const closed = spec.writes && c.read_only, go = h('button', { type: 'submit', cls: 'go', disabled: closed }, 'Run');
  const form = h('form', { on: { submit: async (e) => {
    e.preventDefault(); wrong.textContent = ''; go.disabled = true;
    try { await startJob(path, read(), typed ? typed.value : ''); open({ kind: 'job' }); } catch (err) { wrong.textContent = err.message; go.disabled = false; }
  } } }, first.map(field), more.length ? h('details', null, h('summary', null, more.length + ' more options'), more.map(field)) : null,
  typed ? h('div', { cls: 'field' }, h('label', { for: 'opt-confirm' }, `Type "${spec.confirm}" to confirm. This one rewrites tabs.`), typed) : null,
  h('div', { cls: 'will' }, h('span', { cls: 'sub' }, 'Runs'), shown), closed ? h('p', null, S.week && S.week.sheet.closed ? 'This week is closed, so nothing that writes can run on it. Start the new week first.' : 'This page is read only, so nothing that writes can run from it. Use a terminal, or open the page with dfs week serve.') : null, wrong,
  h('div', { cls: 'acts' }, go, h('button', { type: 'button', cls: 'chip', on: { click: () => open({ kind: 'run' }) } }, 'All commands')));
  preview();
  // what More calls it, in the words he pressed; else the command's own
  const errand = ERRANDS.flatMap((g) => g[1]).filter((e) => e[2] === path), his = errand.find((e) => Object.keys(e[3] || {}).some((k) => (at.values || {})[k])) || errand.find((e) => !e[3]) || errand[0];
  return [h('div', null, h('h2', null, his ? his[0] : weekly ? weekly.label : path.replace(/^dfs (.)/, (_, c1) => c1.toUpperCase())), h('p', null, his ? his[1] : spec.label || spec.help)), form];
}

$('job-see').addEventListener('click', () => toggle('job'));
$('job-stop').addEventListener('click', stopJob);
$('job-shut').addEventListener('click', () => { job.state = ''; drawJob(); });
commands().then(drawJob, () => {});

// -- the files he downloads from DraftKings, chosen or dropped anywhere on the page. The server says what each one is and
// files it where its command looks; an entries file is recorded at once, anything else opens its command
const files = h('input', { type: 'file', id: 'files', accept: '.csv,.zip', multiple: true, hidden: true });
async function takeFiles(list, wanted = '') {
  const said = [];
  let next = null;
  for (const file of list) {
    try {
      const r = await call('/api/drop?name=' + encodeURIComponent(file.name), { method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: file }), run = (r.runs || []).find((q) => q.command === wanted) || (r.runs || [])[0];
      said.push(...r.summary, ...(r.warnings || []));
      if (r.kind === 'entries' && run) await startJob(run.command, run.values || {}); else next = run || next;
    } catch (e) { said.push(`${file.name}: ${e.message}`); }
  }
  if (said.length) toast(said.map((z) => z.replace(/\.$/, '')).join('. ') + '.');
  if (next) open({ kind: 'run', command: next.command, values: next.values });
}
// `run` is the command the place he pressed is about, when the file could go to more than one
let wanted = '';
const pickFiles = (run = '') => { wanted = run; files.click(); };
files.addEventListener('change', () => { const list = [...files.files], run = wanted; files.value = wanted = ''; takeFiles(list, run); });
files.addEventListener('cancel', () => { wanted = ''; });
const carries = (e) => !!e.dataTransfer && [...e.dataTransfer.types].includes('Files'), held1 = (on) => document.body.classList.toggle('dropping', on);
addEventListener('dragover', (e) => { if (carries(e)) { e.preventDefault(); held1(true); } });
addEventListener('dragleave', (e) => { if (!e.relatedTarget) held1(false); });
addEventListener('drop', (e) => { held1(false); if (carries(e)) { e.preventDefault(); takeFiles([...e.dataTransfer.files]); } });
document.body.append(files, h('div', { id: 'drophere', 'aria-hidden': 'true' }, h('b', null, 'Drop your DraftKings file'), h('span', null, 'Entries, contest history or standings')));
