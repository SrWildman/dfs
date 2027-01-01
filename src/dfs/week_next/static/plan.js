// -- what becomes of his planned swaps when a lineup is read again. Pure, by player and position, never by slot alone: the
// tab and DraftKings' file list a lineup's two RBs and three WRs in any order. Tested in tests/test_week_next_plan.py
const OPEN = '-', FLEX = 7;
const GROUPS = [[0], [1, 2], [3, 4, 5], [6], [FLEX], [8]];
// a tab lineup with the plan's name is still the one he planned on with two in three of the players it had then (it may be half
// typed), and an entered one, whose name may be another's, with eight of nine (his own entries share up to seven with each other)
const byName = (base) => Math.ceil(base.filter((k) => k !== OPEN).length * 2 / 3), BY_PLAYERS = 8;
const sameNine = (a, b) => a.every((k, j) => k === b[j]), samePeople = (a, b) => sameNine([...a].sort(), [...b].sort());

// `nine` with each position's players in the slots the first of `refs` that names them has them
function ordered(nine, ...refs) {
  const out = [...nine];
  for (const slots of GROUPS) {
    const left = slots.map((j) => nine[j]), put = {};
    for (const ref of refs) for (const j of slots) {
      const i = ref[j] === OPEN || j in put ? -1 : left.indexOf(ref[j]);
      if (i >= 0) put[j] = left.splice(i, 1)[0];
    }
    for (const j of slots) out[j] = j in put ? put[j] : left.shift();
  }
  return out;
}
// the planned changes, a player moved from one spot to another (to FLEX) kept as one with the spot he leaves
function units(base, want) {
  const of = {};
  for (let j = 0; j < 9; j++) if (base[j] !== want[j]) of[j] = [j];
  for (const j in of) for (const i in of) if (of[i] !== of[j] && want[i] !== OPEN && want[i] === base[j]) {
    const both = [...of[i], ...of[j]];
    for (const s of both) of[s] = both;
  }
  return [...new Set(Object.values(of))];
}

// a lineup's plan with `puts` ([slot, player]) made in one go. A swap it is too late for is undone first, when it is in a spot
// he changes or holds the player he puts in. Then every player the lineup already had goes back to his own slot, and the others
// stay where they are, so what is left of the plan reads as who comes in for whom.
// `from`: for each open spot, the slot it was in before
function placed(want, sheet, late, puts) {
  const k = [...want];
  for (const u of late) if (puts.some(([j, to]) => u.includes(j) || u.some((i) => k[i] === to && to !== OPEN))) for (const i of u) k[i] = sheet[i];
  for (const [j, to] of puts) k[j] = to;
  const now = k.map((z, j) => (z === OPEN ? OPEN + j : z)), out = ordered(now, sheet, now), gap = (z) => z[0] === OPEN;
  return { k: out.map((z) => (gap(z) ? OPEN : z)), from: out.map((z) => (gap(z) ? +z.slice(1) : -1)) };
}
const alike = (nine, { base, want }) => nine.filter((k) => k !== OPEN && (base.includes(k) || want.includes(k))).length;

// plans: {name: {base, want}}; shown: [{t, k}] the lineups as they are now; rest: his tab's lineups without an entry, the same way;
// live: the tab was read now. Returns the plans that stand, by the name their lineup has now, and what to tell him
function settlePlans(plans, shown, { rest = [], live = true, entered = false } = {}) {
  const out = { plans: {}, from: {}, done: [], lost: [] }, home = {}, pairs = [], untold = new Set(rest.map((l) => l.t));
  for (const [name, plan] of Object.entries(plans)) for (const l of shown) {
    // equal by players: the one still as it was when he planned, then the one with the name
    if (!entered && l.t !== name) continue;
    const n = alike(l.k, plan);
    if (n >= (!entered ? byName(plan.base) : untold.has(name) ? 9 : BY_PLAYERS)) pairs.push({ name, l, n: n + (samePeople(l.k, plan.base) ? 0.5 : 0) + (l.t === name ? 0.25 : 0) });
  }
  // a tab lineup without an entry: its own row on the tab, unless an entry is that very lineup
  if (live) for (const l of rest) if (plans[l.t] && alike(l.k, plans[l.t]) >= byName(plans[l.t].base)) pairs.push({ name: l.t, l, n: 0 });
  pairs.sort((a, b) => b.n - a.n);
  for (const { name, l } of pairs) if (!home[name] && !Object.values(home).includes(l)) home[name] = l;
  for (const [name, { base, want }] of Object.entries(plans)) {
    const l = home[name], keep = (t, b, w) => { out.plans[t] = { base: b, want: w }; out.from[t] = name; };
    if (!l) {
      if (live) out.lost.push(name); else keep(name, base, want); // no fresh read of the tab: it waits
      continue;
    }
    const now = ordered(l.k, base, want), all = units(base, want), moves = all.some((u) => u.length > 1);
    const made = (u) => u.every((j) => now[j] === want[j]), same = (u) => u.every((j) => now[j] === base[j] || (u.length === 1 && now[j] === OPEN)); // he may have cleared the spot first
    if (all.every(made) || (!moves && samePeople(now, want))) { out.done.push(l.t); continue; }
    const next = [...now];
    let gone = false;
    for (const u of all) {
      if (made(u)) continue;
      const fits = same(u) && u.every((j) => want[j] === OPEN || !now.some((k, i) => k === want[j] && !u.includes(i)));
      if (fits) for (const j of u) next[j] = want[j]; else gone = true;
    }
    if (gone) out.lost.push(l.t);
    if (!sameNine(next, now)) keep(l.t, now, next);
  }
  return out;
}
if (typeof module !== 'undefined') module.exports = { ordered, units, placed, settlePlans };
