// random presses on Lock's plan, run by test_week_next_plan.py: node plan_random.js <plan.js>
const m = require(process.argv[2]), OPEN = '-', SL = ['QB', 'RB', 'RB', 'WR', 'WR', 'WR', 'TE', 'FLEX', 'DST'];
let seed = 7; const rnd = (n) => { seed = (seed * 48271) % 2147483647; return seed % n; };
const pool = [['QB', 4], ['RB', 9], ['WR', 11], ['TE', 5], ['DST', 4]].flatMap(([p, n]) => Array.from({ length: n }, (_, i) => p + i));
const pos = (k) => k.replace(/[0-9]+$/, ''), ok = (k, j) => (SL[j] === 'FLEX' ? ['RB', 'WR', 'TE'] : [SL[j]]).includes(pos(k));
const out = { plans: 0, twice: 0, lostOne: 0, missed: 0, startedShown: 0, falselyLate: 0 };
for (let t = 0; t < 20000; t++) {
  const base = []; for (let j = 0; j < 9; j++) { const c = pool.filter((k) => ok(k, j) && !base.includes(k)); base.push(c[rnd(c.length)]); }
  const at = Object.fromEntries(pool.map((k) => [k, 2 + rnd(4)])); let clock = 1, want = null;
  const on = (k) => k !== OPEN && at[k] <= clock;
  const row = () => {
    const late = want ? m.units(base, want).filter((u) => u.some((j) => on(base[j]) || on(want[j]))) : [], k = [...(want || base)];
    for (const j of late.flat()) k[j] = base[j];
    return { late, k };
  };
  const check = () => {
    const { k, late } = row(), real = k.filter((z) => z !== OPEN);
    if (new Set(real).size < real.length) out.twice++;
    if (k.some((z, j) => z !== base[j] && (on(z) || on(base[j])))) out.startedShown++;
    if (want) for (const u of late) if (u.length === 1 && !on(want[u[0]]) && !on(base[u[0]])) out.falselyLate++;
  };
  for (let n = 0; n < 7; n++) {
    if (rnd(4) === 0) clock++;
    check();
    const { k, late } = row(), had = k.filter((z) => z !== OPEN).length, f = k[7];
    const z = [1, 2, 3, 4, 5, 6].filter((j) => k[j] !== OPEN && f !== OPEN && pos(k[j]) === pos(f) && at[k[j]] > at[f] && !on(f))[0];
    let puts;
    if (z && rnd(3) === 0) puts = [[7, k[z]], [z, f]];
    else {
      const j = rnd(9); if (on(k[j])) continue;
      const c = pool.filter((p) => ok(p, j) && !k.includes(p) && !on(p));
      puts = [[j, rnd(4) === 0 || !c.length ? OPEN : c[rnd(c.length)]]];
    }
    const expect = [...k]; for (const [j, to] of puts) expect[j] = to;
    want = m.placed(want || base, base, late, puts).k;
    const now = row().k; // the players on the card are exactly those he left there
    if ([...now].sort().join() !== expect.sort().join()) out.lostOne++;
    if (want.every((z, j) => z === base[j])) want = null;
    check();
  }
  if (!want || want.includes(OPEN)) continue;
  out.plans++;
  const e = [...want], L1 = { base, want }; [e[1], e[2]] = [e[2], e[1]]; [e[3], e[5]] = [e[5], e[3]];
  if (!m.settlePlans({ L1 }, [{ t: 'L1', k: e }], { entered: true }).done.includes('L1')) out.missed++;
}
console.log(JSON.stringify(out));
