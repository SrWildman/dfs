// -- the template renderer: the files in static/view are HTML with {{name}} in text and attributes, <sc-if value> and
// <sc-for list as>, and <sc-said of team self week> for text that names players. Nothing else is supported on purpose. Every value is set as text or as an attribute, never as
// HTML, and a loop keeps item i's elements from one render to the next, so a moving row stays the same element.
const reader = (path) => {
  const keys = path.trim().split('.');
  return (scope) => { let v = scope; for (const k of keys) { if (v === null || v === undefined) return undefined; v = v[k]; } return v; };
};

function pattern(text) {
  const parts = text.split(/\{\{(.*?)\}\}/);
  if (parts.length === 1) return null;
  const read = parts.map((p, i) => (i % 2 ? reader(p) : p));
  if (parts.length === 3 && !parts[0] && !parts[2]) return read[1];
  return (scope) => { let out = ''; for (const r of read) { const v = typeof r === 'string' ? r : r(scope); out += v === null || v === undefined ? '' : v; } return out; };
}

// a template node -> a function that builds it: (parent, before) => update(scope), with .drop() to take it out again
function plan(node) {
  if (node.nodeType === 3) {
    const text = node.nodeValue.replace(/\s*\n\s*/g, ''), read = pattern(text); // a line break in the file is layout, not a space
    if (!text) return null;
    return (parent, before) => {
      const t = document.createTextNode(read ? '' : text);
      parent.insertBefore(t, before);
      let was = '';
      const up = (scope) => { if (!read) return; const v = read(scope), s = v === null || v === undefined || v === false ? '' : String(v); if (s !== was) t.nodeValue = was = s; };
      up.drop = () => t.remove();
      return up;
    };
  }
  if (node.nodeType !== 1) return null;
  const kids = [...node.childNodes].map(plan).filter(Boolean), tag = node.localName;
  const fill = (parent, before) => {
    const list = kids.map((k) => k(parent, before));
    const up = (scope) => { for (const k of list) k(scope); };
    up.drop = () => list.forEach((k) => k.drop());
    return up;
  };
  if (tag === 'sc-if') {
    const test = reader(node.getAttribute('value').slice(2, -2));
    return (parent, before) => {
      const mark = document.createComment('');
      parent.insertBefore(mark, before);
      let on = null;
      const up = (scope) => {
        if (test(scope)) { on = on || fill(parent, mark); on(scope); } else if (on) { on.drop(); on = null; }
      };
      up.drop = () => { if (on) on.drop(); mark.remove(); };
      return up;
    };
  }
  if (tag === 'sc-for') {
    const list = reader(node.getAttribute('list').slice(2, -2)), as = node.getAttribute('as');
    return (parent, before) => {
      const mark = document.createComment(''), items = [];
      parent.insertBefore(mark, before);
      const up = (scope) => {
        const now = list(scope) || [];
        while (items.length > now.length) items.pop().drop();
        now.forEach((value, i) => {
          if (i === items.length) items.push(fill(parent, mark));
          const inner = Object.create(scope);
          inner[as] = value;
          items[i](inner);
        });
      };
      up.drop = () => { items.forEach((i) => i.drop()); mark.remove(); };
      return up;
    };
  }
  // text that names players: each name in it opens him (`linked`, slate.js). `team` lets it know a surname alone
  if (tag === 'sc-said') {
    const said = (n) => { const v = node.getAttribute(n) || ''; return pattern(v) || (() => v); };
    const text = reader(node.getAttribute('of').slice(2, -2)), team = said('team'), self = said('self'), week = said('week');
    return (parent, before) => {
      const mark = document.createComment('');
      parent.insertBefore(mark, before);
      let was = null, nodes = [];
      const up = (scope) => {
        const args = [String(text(scope) ?? ''), team(scope) || '', String(self(scope) ?? ''), Number(week(scope)) || 0], now = args.join('|') + boardNo;
        if (now === was) return;
        was = now; nodes.forEach((n) => n.remove());
        nodes = linked(...args); nodes.forEach((n) => parent.insertBefore(n, mark));
      };
      up.drop = () => { nodes.forEach((n) => n.remove()); mark.remove(); };
      return up;
    };
  }
  const fixed = [], live = [], events = [];
  for (const { name, value } of node.attributes) {
    const read = pattern(value);
    if (name === 'data-click' || name === 'data-input') events.push([name.slice(5), read]);
    else if (read) live.push([name, read]); else fixed.push([name, value]);
  }
  return (parent, before) => {
    const el = document.createElement(tag), was = [], does = {};
    for (const [name, value] of fixed) el.setAttribute(name, value);
    for (const [name] of events) el.addEventListener(name, (e) => { if (does[name]) does[name](e); });
    const inside = fill(el, null);
    parent.insertBefore(el, before);
    const up = (scope) => {
      live.forEach(([name, read], i) => {
        const v = read(scope), s = v === null || v === undefined ? '' : String(v);
        if (s === was[i]) return;
        was[i] = s;
        if (name === 'value') el.value = s; else el.setAttribute(name, s);
      });
      for (const [name, read] of events) does[name] = read(scope);
      inside(scope);
    };
    up.drop = () => el.remove();
    return up;
  };
}

// draw the template `id` into `box`; call the result with the values to show
function mount(id, box) {
  const parts = [...$(id).content.childNodes].map(plan).filter(Boolean).map((p) => p(box, null));
  return (scope) => { for (const p of parts) p(scope); };
}
