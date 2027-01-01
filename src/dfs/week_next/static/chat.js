// -- Ask Claude, in the one panel. Nothing is approved here but by his own click; text goes in as text
const chat = { id: null, turn: null, last: -1, bubble: null, tools: {}, live: false, busy: false, past: null };
const MODELS = { opus: 'Opus', sonnet: 'Sonnet', haiku: 'Haiku' };
const EFFORTS = { low: 'low', medium: 'medium', high: 'high', xhigh: 'very high', max: 'highest' };
const ui = {};

function buildChat() {
  const pickOne = (label, options, value) => h('label', null, label, h('select', { 'aria-label': label },
    Object.entries(options).map(([v, t]) => h('option', { value: v, selected: v === value }, t))));
  ui.model = pickOne('Model', MODELS, 'opus'); ui.effort = pickOne('Effort', EFFORTS, 'high');
  ui.auto = h('input', { type: 'checkbox', id: 'auto', on: { change: () => { ui.autoNote.hidden = !ui.auto.checked; } } });
  ui.autoNote = h('p', { hidden: true }, 'On: Claude approves what it judges safe without asking you first.');
  ui.setup = h('div', { cls: 'setup', hidden: true }, ui.model, ui.effort,
    h('label', { for: 'auto' }, ui.auto, 'Let Claude approve safe steps itself'), ui.autoNote);
  ui.past = h('div', { cls: 'past', hidden: true });
  ui.log = h('div', { id: 'log', role: 'log', 'aria-label': 'Conversation', tabindex: '0' });
  ui.note = h('span', { cls: 'sub', role: 'status' });
  ui.text = h('textarea', { id: 'ask', rows: '2', 'aria-label': 'Message Claude', placeholder: 'Ask about a player, a game or your lineups',
    on: { keydown: (e) => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); sendChat(); } } } });
  ui.send = h('button', { type: 'button', cls: 'chip', on: { click: sendChat } }, 'Send');
  ui.stop = h('button', { type: 'button', cls: 'chip', hidden: true, on: { click: stopChat } }, 'Stop');
  ui.fresh = h('button', { type: 'button', on: { click: newChat } }, 'New chat');
  const fold = (name, box, opened) => {
    const b = h('button', { type: 'button', 'aria-expanded': 'false', on: { click: () => {
      box.hidden = !box.hidden; b.setAttribute('aria-expanded', String(!box.hidden)); if (!box.hidden && opened) opened(); } } }, name);
    return b;
  };
  ui.box = h('div', { cls: 'sheet chat' },
    h('div', null, h('h2', null, 'Ask Claude'), h('span', { cls: 'sub' }, 'Runs on this Mac. It asks before it changes anything.')),
    h('div', { cls: 'tools' }, ui.fresh, fold('Past chats', ui.past, listChats), fold('Model', ui.setup)),
    ui.past, ui.setup, ui.log, h('div', { cls: 'write' }, h('div', { cls: 'between' }, ui.note, ui.stop), h('div', { cls: 'line' }, ui.text, ui.send)));
  chatEmpty();
}

function chatEmpty() {
  const ask = (text) => h('button', { type: 'button', cls: 'row', on: { click: () => askClaude(text) } }, text);
  ui.log.replaceChildren(h('div', { cls: 'start' }, h('p', null, 'Pick one to put it in the box, or type your own.'),
    ask('sync'), ask('build me lineups'), ask('Who in my cash pool has the most risk, and who replaces him?')));
}

// puts words in the box. It never sends: he does
function askClaude(text) {
  open({ kind: 'chat' });
  if (S.week && S.claude === false) return;
  ui.text.value = text; ui.text.focus();
}

const near = () => ui.log.scrollHeight - ui.log.scrollTop - ui.log.clientHeight < 60;
function put(node) {
  const follow = near();
  const start = ui.log.querySelector('.start');
  if (start) start.remove();
  ui.log.append(node);
  if (follow) ui.log.scrollTop = ui.log.scrollHeight;
  return node;
}
const line = (cls, text) => put(h('div', { cls: 'msg ' + cls }, text));

function chatBusy(on, text) {
  chat.busy = on;
  ui.send.disabled = on; ui.fresh.disabled = on; ui.stop.hidden = !on;
  ui.note.textContent = on ? text || 'Claude is working' : '';
  $('ask-open').classList.toggle('on', on);
}

function toolDone(id) { const t = chat.tools[id]; if (t && t.clock) { clearInterval(t.clock); t.clock = 0; t.time.textContent = ''; } }

function drawEvent(ev, live) {
  if (ev.k !== 'text' && ev.k !== 'thinking' && ev.k !== 'session') chat.bubble = null;
  switch (ev.k) {
    case 'session': chat.id = ev.id; break;
    case 'user': line('mine', ev.text); break;
    case 'thinking': if (live) ui.note.textContent = 'Claude is thinking'; break;
    case 'text': {
      const follow = near();
      if (!chat.bubble) chat.bubble = line('his', '');
      chat.bubble.append(ev.delta);
      if (follow) ui.log.scrollTop = ui.log.scrollHeight;
      if (live) ui.note.textContent = 'Claude is working';
      break;
    }
    case 'tool': {
      const time = h('span', { cls: 'sub' }), out = h('pre'), t0 = Date.now();
      put(h('details', { cls: 'tool' }, h('summary', null, h('b', null, ev.name), ' ' + (ev.summary || ''), time), h('pre', null, ev.input || ''), out));
      chat.tools[ev.id] = { out, time, clock: live ? setInterval(() => { const s = (Date.now() - t0) / 1000; if (s > 3) time.textContent = ' ' + took(s); }, 1000) : 0 };
      break;
    }
    case 'result': {
      toolDone(ev.id);
      const t = chat.tools[ev.id];
      if (t) { t.out.textContent = ev.text; if (ev.error) t.out.parentElement.classList.add('failed'); }
      break;
    }
    case 'approval': askApproval(ev, live); break;
    case 'approval_closed': {
      const c = ui.log.querySelector(`[data-approval="${CSS.escape(ev.id)}"] .answer`);
      if (c) c.replaceChildren(h('span', { cls: 'sub' }, ev.allowed ? 'You approved it.' : ev.allowed === false ? 'You said no, so it did not run.' : 'No longer needed.'));
      waitingOnYou();
      break;
    }
    case 'error': line('wrong', ev.text); break;
    case 'note': line('aside', ev.text); break;
    case 'done':
      Object.keys(chat.tools).forEach(toolDone);
      if (ev.stopped) line('aside', 'Stopped.');
      else if (ev.problem) line('wrong', ev.problem);
      else if (ev.ok === false) line('wrong', 'Claude ended with an error' + (ev.reason ? ' (' + ev.reason + ')' : '') + '. Send it again, or start a new chat.');
      break;
  }
}

function waitingOnYou() {
  const n = ui.log.querySelectorAll('.approve .answer button').length;
  $('ask-open').textContent = n ? 'Claude needs your OK' : 'Ask Claude';
  $('ask-open').classList.toggle('need', n > 0);
}

function askApproval(ev, live) {
  const answer = (allow) => async (e) => {
    const box = e.target.closest('.answer');
    box.querySelectorAll('button').forEach((b) => { b.disabled = true; });
    try { await post('/api/chat/approve', { turn: chat.turn, id: ev.id, allow }); }
    catch (err) { box.querySelectorAll('button').forEach((b) => { b.disabled = false; }); line('wrong', err.message); }
  };
  put(h('div', { cls: 'approve', 'data-approval': ev.id }, h('b', null, 'Claude wants to ' + (ev.tool === 'Bash' ? 'run this' : 'use ' + ev.tool)),
    ev.title ? h('p', null, ev.title) : null, h('pre', null, ev.input || ev.summary || ''),
    h('div', { cls: 'answer' }, live ? [h('button', { type: 'button', cls: 'chip', on: { click: answer(true) } }, 'Approve'),
      h('button', { type: 'button', cls: 'chip', on: { click: answer(false) } }, 'Deny')] : h('span', { cls: 'sub' }, 'From an earlier turn.'))));
  waitingOnYou();
}

// a turn still going when the page was reloaded: pick it up, with whatever it is waiting for him to
// approve. What was in the log is another chat, or nothing: this one's own past and his question come first
async function noticeChat(now) {
  if (!now.chat_turn || chat.busy || chat.live || now.chat_turn === chat.turn) return;
  chat.live = true; chatBusy(true);
  chat.turn = now.chat_turn; chat.id = now.chat_id; chat.tools = {}; chat.bubble = null;
  let before = [];
  if (chat.id) try { before = (await get('/api/chat/transcript?id=' + encodeURIComponent(chat.id))).events; } catch (e) { before = []; } // its first turn has none yet
  ui.log.replaceChildren();
  const mine = before.findIndex((ev) => ev.turn === now.chat_turn); // it ended and was saved while this was read
  (mine < 0 ? before : before.slice(0, mine)).forEach((ev) => drawEvent(ev, false));
  chat.bubble = null;
  line('mine', now.chat_ask);
  followChat(now.chat_turn, -1);
}
function followChat(turn, after) {
  chat.turn = turn; chat.last = after; chat.live = true; chatBusy(true);
  const es = new EventSource(withToken('/api/chat/stream?turn=' + encodeURIComponent(turn) + '&after=' + after));
  es.onmessage = (m) => {
    const ev = JSON.parse(m.data);
    chat.last = ev.seq; drawEvent(ev, true);
    if (ev.k === 'done') { es.close(); chat.live = false; chatBusy(false); waitingOnYou(); poll(); }
  };
  // the stream drops when the server restarts: pick it up where it stopped, or say the turn is gone
  es.onerror = async () => {
    es.close();
    if (!chat.live) return;
    await new Promise((ok) => setTimeout(ok, 1000));
    try {
      const now = await get('/api/status');
      if (now.chat_turn === turn) return followChat(turn, chat.last);
      chat.live = false; chatBusy(false); line('wrong', 'The server restarted, so this answer was cut off. Send it again.'); waitingOnYou();
    } catch (e) { if (chat.live) es.onerror(); }
  };
}

async function sendChat() {
  const text = ui.text.value.trim();
  if (!text || chat.busy) return;
  ui.text.value = ''; line('mine', text); ui.log.scrollTop = ui.log.scrollHeight; chatBusy(true);
  try {
    const r = await post('/api/chat/send', { text, chat_id: chat.id, model: ui.model.lastChild.value, effort: ui.effort.lastChild.value, auto: ui.auto.checked });
    followChat(r.turn, -1);
  } catch (e) { chatBusy(false); line('wrong', e.message); if (!ui.text.value) ui.text.value = text; }
}
async function stopChat() {
  ui.note.textContent = 'Stopping';
  try { await post('/api/chat/stop'); } catch (e) { line('wrong', e.message); }
}
function newChat() { if (!chat.busy) { chat.id = null; chat.tools = {}; chat.bubble = null; chatEmpty(); ui.text.focus(); } }

async function listChats() {
  try {
    const { chats } = await get('/api/chat/list');
    ui.past.replaceChildren(...(chats.length ? chats.map((c) => h('button', { type: 'button', cls: 'row', on: { click: () => openChat(c.id) } }, c.title))
      : [h('p', null, 'No chats yet this week.')]));
  } catch (e) { ui.past.replaceChildren(h('p', null, 'The list could not be read: ' + e.message)); }
}
async function openChat(id) {
  if (chat.busy) { ui.note.textContent = 'Wait for this answer, or press Stop.'; return; }
  try {
    const { events } = await get('/api/chat/transcript?id=' + encodeURIComponent(id));
    ui.log.replaceChildren(); chat.tools = {}; chat.bubble = null; chat.id = id;
    events.forEach((ev) => drawEvent(ev, false));
    ui.past.hidden = true; ui.log.scrollTop = ui.log.scrollHeight; ui.text.focus();
  } catch (e) { line('wrong', e.message); }
}

PANELS.chat = () => (S.claude === false ? h('div', { cls: 'sheet' }, h('h2', null, 'Ask Claude'),
  h('p', null, 'Claude Code is not installed on this Mac, so there is nobody to ask here. Everything else on the page works, and every command is under Run something.'),
  h('button', { type: 'button', cls: 'go', on: { click: () => open({ kind: 'run' }) } }, 'Run something')) : ui.box);
buildChat();
$('ask-open').addEventListener('click', () => { if (S.panel && S.panel.kind === 'chat') shut(); else { open({ kind: 'chat' }); if (S.claude !== false) ui.text.focus(); } });
