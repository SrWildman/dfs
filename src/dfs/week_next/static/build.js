// -- Build: one slate, seven ways to look at it, sharing one pool and one set of filters. `Board.values` works out
// everything the templates in static/view show. Each player keeps one element across Value, Map, Ownership, Workload
// and Games: `rows` only ever gives it a new place, so it glides there.
const shell = S; // the page around it: which panel is open, and the last /api/week

// a team's news line as the page colours it: a maybe, something lost, or plain
const newsTone = (t) => (/may miss/.test(t) ? 'var(--mb)' : /Backup|\bout\b|doubtful/.test(t) ? 'var(--dn)' : 'var(--nm)');
const named = (n) => ALLG.find((x) => x.n === n);
const showPanel = (at) => open(at);

const line1 = (v, signed) => (!has(v) ? 'no line' : (signed && v > 0 ? '+' : '') + minus(v));

// where a crowded dot on the Map may go instead, nearest first: [sideways, up or down], in pixels
const steps = (from, to, by) => Array.from({ length: Math.floor((to - from) / by) + 1 }, (_, i) => from + i * by);
const nearest = (xs, ys) => xs.flatMap((dx) => ys.map((dy) => [dx, dy])).sort((a, b) => Math.hypot(a[0], a[1] * 1.6) - Math.hypot(b[0], b[1] * 1.6));
const AROUND = nearest(steps(-20, 20, 4), steps(-36, 36, 4)), WIDE = nearest(steps(-60, 60, 4), steps(-36, 36, 4)), ASIDE = nearest(steps(0, 240, 4), steps(-36, 36, 4));

// how wide the page's content is: the window less its margins, and less the panel while it is open
const lane = () => Math.max(760, board.state.iw - 88 - (shell.panel ? 418 : 0));

class Board {
  state = {
    view: 'Value', pos: 'All', f: 'everyone', tier: 0, by: 'ownership', ord: 'best first', field: 'cash', menu: '', sel: '', an: 0, all: {}, sort: 3,
    desc: true, rows: 50, ti: 0, go: 'game total', play: false, ro: false, tab: 'Why', wkc: 0, cs: 'the main', quick: false, iw: document.documentElement.clientWidth
  };
  setState(o) {
    const from = this.state.view;
    this.state = { ...this.state, ...o };
    if (from !== this.state.view && shell.view === 'build') markPlace();
    if (this.due) return;
    this.due = true;
    queueMicrotask(() => { this.due = false; draw(); });
  }
  // the same player again closes him; `week` opens him on one past game
  openPlayer(x, week = 0) {
    const at = shell.panel, same = at && at.kind === 'player' && at.id === x.id && this.state.wkc === week;
    if (same) { shut(); return; }
    this.state = { ...this.state, menu: '' };
    open({ kind: 'player', id: x.id, wk: week });
  }
  // the next or previous player in the order the view shows them
  walk(by) {
    const l = this.order || [], i = l.indexOf(this.state.sel), to = i < 0 ? l[by > 0 ? 0 : l.length - 1] : l[i + by]; // someone not on show starts from the top
    if (!to) return false;
    open({ kind: 'player', id: to.slice(1), wk: this.state.wkc }, null, true);
    requestAnimationFrame(() => { const row = $('r-' + to); if (row) row.scrollIntoView({ block: 'nearest' }); });
    return true;
  }
  // another way to see the slate. Stacks are for GPPs, so they borrow that ownership and give his back
  see(t) {
    const S = this.state;
    if (S.view === t) return;
    if (t === 'Models') this.quit(); // its lists are today's
    this.setState({ view: t, menu: '', ...(t === 'Stacks' ? { field: 'GPP', pf: S.field, pos: 'All', tier: 0, f: 'everyone' } : S.view === 'Stacks' ? { field: S.pf || S.field } : {}) });
  }
  step(i) {
    clearInterval(this.tm);
    this.setState({ ti: i, play: false });
  }
  quit() {
    clearInterval(this.tm);
    this.setState({ ti: NOW, play: false, ro: false });
  }
  play() {
    clearInterval(this.tm);
    if (this.state.play) { this.setState({ play: false }); return; }
    this.setState({ ti: this.state.ti >= NOW ? 0 : this.state.ti, play: true, ro: true });
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) { this.setState({ play: false }); return; } // he steps through the points himself
    this.tm = setInterval(() => {
      const n = this.state.ti + 1;
      if (n < NOW) this.setState({ ti: n });
      else { clearInterval(this.tm); this.setState({ ti: NOW, play: false }); }
    }, 2100);
  }
  values() {
    const S = this.state, set = (o) => this.setState(o), view = S.view, ti = Math.min(S.ti, NOW), live = ti === NOW;
    if (this.no !== boardNo) { this.no = boardNo; this.mc = {}; }
    const ALL = (this.mc[ti] = this.mc[ti] || atSync(ti)), BT = Object.fromEntries(ALL.map((x) => [key(x), x]));
    const NO = !D.owned, top = () => {
      if (window.scrollY > 60) window.scrollTo(0, 0);
    };
    const open = !!shell.panel, LW = lane(), tight = LW < 860, snug = LW < 980;
    const pos = view === 'Workload' && (S.pos === 'QB' || S.pos === 'DST') ? 'All' : S.pos, flex = pos === 'FLEX';
    const mark = markOf, inP = (x, k) => mark(x) === k;
    const flip = (x, k) => () => setPool([[x, markOf(x) === k ? '' : k]]);
    const tog = (x) => {
      const o = {};
      for (const [a, k, t] of [['c', 'C', 'cash'], ['g', 'G', 'GPP']]) {
        const on = inP(x, k);
        Object.assign(
          o,
          {
            [a + 'on']: on, [a + 'go']: flip(x, k), [a + 'al']: x.n + (on ? ', take out of ' : ', add to ') + t + ' pool',
            [a + 'bg']: on ? 'var(--chip)' : 'transparent', [a + 'fg']: on ? 'var(--ink)' : 'var(--mut)'
          }
        );
      }
      return o;
    };
    const own0 = (x) => (S.field === 'GPP' ? x.g : x.own),
      own = (x) => own0(x) || 0, V = (x) => (flex && FX.includes(x.p) ? fv(x) : x.v), ownT = S.field === 'GPP' ? 'GPP own' : 'Cash own';
    const keep = (x) => (live || x.c >= 1) && (!ONLY[S.f] || ONLY[S.f](BY[key(x)], mark(x))) && (!POOLS[S.f] || (mark(x) && POOLS[S.f].includes(mark(x)))) && x.s >= RNG[S.tier][1] && x.s <= RNG[S.tier][2] && (pos === 'All' || (flex ? FX.includes(x.p) : x.p === pos)) && (
      view !== 'Workload' || (FX.includes(x.p) && opp(x) !== null)
    );
    const HEAT = { ownership: [(x) => {
      return has(own0(x)) ? ownAt(own(x)) : null;
    }, '0%', '50% owned'], boom: [(x) => cl((x.i[0] - 8) / 32), 'Rarely booms', 'Often', 1], bust: [(x) => cl((x.i[1] - 12) / 50), 'Rarely busts', 'Often'], matchup: [(x) => (has(x.i[6]) ? cl((32 - x.i[6]) / 31) : null), 'Toughest defense', 'Softest', 1] }; // the 1: more of it is good, so its high end is green
    const hue = (x) => {
      if (S.by === 'team') {
        const c = teamRgb(x.t);
        return 'rgb(' + c.map((v) => Math.round(v * 0.74 + 255 * 0.26)).join(',') + ')';
      }
      const at = HEAT[S.by][0](x);
      return at === null ? UNSURE : ramp(HEAT[S.by][3] ? 1 - at : at);
    };
    const val = (x) => view === 'Ownership' ? own(x) : view === 'Workload' ? opp(x) || 0 : view === 'Games' ? x.c : V(x);
    const say = (x) => view === 'Ownership' ? pc(own0(x)) : view === 'Workload' ? (opp(x) || 0).toFixed(1) : view === 'Games' ? x.c.toFixed(1) : sg(V(x));
    const known = (x) => (has(val(x)) ? val(x) : -99),
      rank = {
        'best first': (u, v) => known(v) - known(u) || v.c - u.c, 'salary': (u, v) => v.s - u.s || v.c - u.c, 'points': (u, v) => v.c - u.c
      }[S.ord];
    const why = (x) => D.why[x.id] || { w: [], h: [], s: [], k: '' },
      TN = { u: ['var(--up)'], d: ['var(--dn)'], q: ['var(--mb)'], n: ['var(--dim)'] };
    const chip = (x) => {
      if (!live) {
        const d = x.d || 0, no = /Out|IR|D/.test(x.q) && x.c < 3;
        return no ? { t: 'Ruled out', c: 'var(--dn)' } : Math.abs(d) >= 1 ? {
          t: sg(d) + ' points', c: d > 0 ? 'var(--up)' : 'var(--dn)'
        } : { t: '', c: 'var(--dim)' };
      }
      if (started(x)) return { t: 'Started', c: 'var(--dim)' };
      const z = live && why(x).w.find((z) => z[2]); // today's news says nothing of Tuesday
      return z ? { t: z[2].replace(/ \((QB|RB|WR|TE)\d\)/, '').replace(/ Q$/, ' questionable'), c: TN[z[0]][0] } : { t: '', c: 'var(--dim)' };
    };
    const openAt = (sec, x) => () => this.openPlayer(x);
    const isMap = view === 'Map',
      isT = view === 'Table', isS = view === 'Stacks', isM = view === 'Models', isB = !isMap && !isT && !isS && !isM, two = isB && (pos === 'All' || view === 'Games'),
      CG = open ? 48 : 60, CW = two ? (LW - CG) / 2 : LW;
    const LO = -3;
    const SL = S.sel || this.ls || '';
    if (S.sel) this.ls = S.sel;
    const panel = () => {
      const x = BY[SL];
      if (!x || SL[0] === 'g') return null;
      const i = x.i,
        W = why(x), top = Math.max(15, x.c, ...x.l.map((z) => z[2] || 0)), same = flex && FX.includes(x.p), hT = FX.includes(x.p) && x.l.length > 0;
      const near0 = ALL.filter((z) => (same ? FX.includes(z.p) : z.p === x.p) && z.id !== x.id && !/D|OUT|IR/.test(z.q) && z.c >= 1),
        near1 = near0.filter((z) => Math.abs(z.s - x.s) <= 500),
        near = (
          near1.length ? near1 : near0.sort((a, b) => Math.abs(a.s - x.s) - Math.abs(b.s - x.s)).slice(0, 4)
        ).sort((a, b) => V(b) - V(a)).slice(0, 6),
        lo = -5, ph = x.p === 'QB' ? 11 : 7, nv = (v) => cl((v - lo) / (ph - lo)), zr = nv(0) * 100, hh = W.h.length > 1 ? W.h : [],
        h0 = Math.max(...hh, 1), smx = Math.max(...W.s.map((z) => z[1]), x.c, 1);
      const his = x.p === 'DST' ? 'their' : 'his', him = x.p === 'DST' ? 'them' : 'him', theirs = W.w.length ? [] : D.news[x.t] || [];
      const wz = S.wkc ? detail(x).wk.find((z) => z[0] === S.wkc) : null;
      return { n: x.n, team: x.t, pid: x.id, hasU: !!teamUse(x.t), use: toTeam(x.t), useT: 'See who gets the ball for ' + x.t, past: !!S.wkc, cur: !S.wkc, pgo: () => { shell.panel.wk = 0; set({ wkc: 0, tab: 'Why' }); }, sub: S.wkc ? x.p + ' ' + x.t + (wz ? ' v ' + wz[1] : '') + ', Week ' + S.wkc : [x.p + ' ' + x.t + ' v ' + x.o, W.k, money(x.s)].filter(Boolean).join(', '), v: S.wkc ? one(wz && wz[8]) : V(x) < 0 ? Math.abs(V(x)).toFixed(1) : sg(V(x)), vl: S.wkc ? 'points in Week ' + S.wkc : !has(V(x)) ? (x.c ? 'This sync has no value for ' + him : 'No projection, so no value yet') : flex && FX.includes(x.p) ? 'points ' + (V(x) < 0 ? 'below' : 'above') + ' what the salary buys at flex' : V(x) < 0 ? 'points below ' + his + ' price' : Number(Math.abs(V(x)).toFixed(1)) ? 'points above ' + his + ' price' : 'right at ' + his + ' price', c: hue(x),
      marks: [['Cash', 'C'], ['GPP', 'G']].map(([t, k]) => {
        const on = inP(x, k);
        return {
          t, on, bg: on ? 'var(--chip)' : 'transparent', fg: on ? 'var(--ink)' : 'var(--dim)',
          bs: on ? 'inset 0 1px 0 rgba(255,255,255,.14)' : 'inset 0 0 0 1px rgba(255,255,255,.14)', go: flip(x, k)
        };
      }),
      big: [
        ['Points', x.c.toFixed(1)], ['Range', has(x.f) && has(x.ce) ? Math.round(x.f) + ' to ' + Math.round(x.ce) : '\u2013'],
        ['Cash own', NO ? 'Not out' : pc(x.own)], ['GPP own', NO ? 'Not out' : pc(x.g)]
      ].map(([t, v]) => ({ t, v })),
      why: W.w.map((z) => ({ c: TN[z[0]][0], t: z[1] })).concat(theirs.map((t) => ({ c: newsTone(t), t }))),
      noWhy: !W.w.length, noWhyT: theirs.length ? `Nothing on ${him}. On ${his} team:` : shell.week.out.known ? `No news on ${him} or ${x.t}.` : 'Team news needs a sync first.',
      hasH: hh.length > 1,
      hist: hh.map(
        (v, j) => ({
          h: Math.max(3, v / h0 * 44).toFixed(0), c: j === hh.length - 1 ? 'var(--ink)' : '#59616e',
          t: j === 0 || j === hh.length - 1 ? v.toFixed(1) : ''
        })
      ),
      hasS: W.s.length > 0, src: W.s.map((z) => ({ t: z[0], v: z[1].toFixed(1), w: (z[1] / smx * 100).toFixed(0), k: (x.c / smx * 100).toFixed(1) })),
      stats: [['Boom', pc(i[0])], ['Bust', pc(i[1])], ['Matchup', soft(i[6])], ['Team points', one(tot(x))]].map(([t, v]) => ({ t, v })),
      log: x.l.slice().reverse().map(
        (z) => ({
          o: z[1], d: has(z[2]) ? z[2].toFixed(1).replace('-', '\u2212') : '', h: Math.max(2, (z[2] || 0) / top * 62).toFixed(0),
          s: has(z[3]) ? z[3] + '%' : '', t: has(z[5]) || has(z[4]) ? (z[5] || 0) + (z[4] || 0) : ''
        })
      ),
      pj: (x.c / top * 62).toFixed(0), hasT: hT, hasL: x.l.length > 0,
      hasK: shell.view === 'lock' && !!ofLock(), lks: shell.view === 'lock' && ofLock() ? hisLineups(x) : [],
      nearT: near1.length ? (same ? 'Flex options' : 'Same position') + ' within $500' : 'Closest in price, nobody within $500',
      none: !near.length, near: near.map((z) => {
        const v = nv(V(z)) * 100;
        return {
          ...tog(z), sn: (same ? z.p + ' ' : '') + sn(z), q: z.q, qc: qcol(z.q), y: chip(z), s: k1(z.s), c: z.c.toFixed(1), v: sg(V(z)),
          l: Math.min(v, zr).toFixed(1), w: Math.max(1.5, Math.abs(v - zr)).toFixed(1), zr: zr.toFixed(1), h: hue(z),
          fg: mark(z) ? 'var(--ink)' : 'var(--nm)', go: openAt('', z)
        };
      }),
      gow: glow(x.t, '28%'), hasG: !!gid(x.t), game: gid(x.t) ? 'Open ' + G[gid(x.t)].a + ' at ' + G[gid(x.t)].h : '', goG: openG(gid(x.t)) };
    };
    const openG = (z) => () => { const at = shell.panel; if (at && at.kind === 'game' && at.id === z) shut(); else showPanel({ kind: 'game', id: z }); };
    // a list folded from its foot: back to its heading, not left looking at where it was
    const backUp = (id) => requestAnimationFrame(() => { const el = $('s' + id); if (el && el.getBoundingClientRect().top < 130) el.scrollIntoView({ block: 'start' }); });
    const jump = (id) => setTimeout(() => {
      const el = document.getElementById(id);
      if (el) el.scrollIntoView({ block: 'start', behavior: 'smooth' });
    }, 120);
    const goG = (z) => () => {
      set({ view: 'Games', pos: 'All', tier: 0, f: 'everyone' });
      show('build');
      jump('s' + G[z].a);
    };
    // the board: one line down the page, one solid bar a player, measured from it
    const gpsOf = (z) => G[z].t[G[z].a].gps,
      line = (z) => (has(G[z].ih) && has(G[z].ia) ? G[z].ih - G[z].ia : 0),
      GO = GK.slice().sort(
        (u, v) => (
          S.go === 'pace score' ? (gpsOf(v) || 0) - (gpsOf(u) || 0) : S.go === 'closest spread' ? Math.abs(line(u)) - Math.abs(line(v)) : 0
        ) || G[v].ou - G[u].ou
      );
    const secs = !isB ? [] : view === 'Games' ? GO.flatMap((z) => {
      const g = G[z], ex = (v) => (has(v) ? v.toFixed(1) + ' expected points' : '');
      return [[g.a, g.a, ex(g.ia), (x) => x.t === g.a, 8], [g.h, g.h, ex(g.ih), (x) => x.t === g.h, 8]];
    }) : flex ? [['FLEX',
    'Flex', '', () => true, 40]] : (pos !== 'All' ? [pos] : view === 'Workload' ? FX : PS).map((p) => [p, NAME[p], '', (x) => x.p === p,
    pos !== 'All' ? 40 : { QB: 9, RB: 12, WR: 22, TE: 8, DST: 7 }[p]]);
    const pc0 = (k) => (x) => (live && has(x.i[k]) ? x.i[k] + '%' : ''),
      extra = two || open ? [] : [
        ...(flex && view === 'Value' ? [['At his position', (x) => sg(x.v), 100]] : []), ['Boom', pc0(0), 56], ['Bust', pc0(1), 56],
        ['Snaps', pc0(2), 56]
      ];
    const COL = [
      [view === 'Ownership' ? ownT : view === 'Workload' ? 'Total' : view === 'Games' ? 'Points' : flex ? 'Flex value' : 'Value', say, 62],
      ['Salary', (x) => k1(x.s), 56],
      view === 'Games' ? ['Value', (x) => sg(x.v), 50] : view === 'Workload' ? [
        'Carries', (x) => (x.i[4] || 0).toFixed(1), 58
      ] : ['Points', (x) => x.c.toFixed(1), 48],
      view === 'Ownership' ? ['Value', (x) => sg(V(x)), 62] : view === 'Workload' ? [
        'Targets', (x) => (x.i[3] || 0).toFixed(1), 58
      ] : [ownT, (x) => pc(own0(x)), 64],
      ...extra
    ];
    if (open && two) {
      COL.splice(tight ? 1 : 2, 9);
      COL[0][2] = 60;
      if (!tight) COL[1][2] = 52;
    }
    const NUM = COL.reduce((t, c) => t + c[2], 0),
      NX = 56, NW = two ? (open ? 152 : 186) : 230, MX = NX + NW + 6, RW = two || isMap || open || !live ? 0 : 230,
      MW = CW - MX - NUM - (RW ? RW + 56 : 0);
    const lists = secs.map(([id, t, sub, f, n0]) => {
      // the best few first; "Show all" is everyone with a projection of a point or more, not only the 5+ ones
      const l = ALL.filter((x) => f(x) && keep(x)).sort(rank), best = l.filter((x) => x.k || x.gone).slice(0, n0);
      return { id, t, sub, n0, l, show: S.all[id] || !best.length ? l : best };
    });
    const vals = lists.flatMap((z) => z.show.map(val)),
      lo = view === 'Value' ? Math.min(LO, ...vals) : 0,
      hi = Math.max(view === 'Value' ? (flex ? 6 : pos === 'All' || pos === 'QB' ? 11.6 : 7.5) : view === 'Ownership' ? 88 : view === 'Workload' ? 30 : 27, ...vals),
      most = Math.max(40, ...lists.flatMap((z) => z.show.map((x) => x.ce || 0))),
      Xm = (v) => cl((v - lo) / (hi - lo)) * MW, X0 = Xm(0), RX = (v) => cl(v / most) * RW;
    const roomy = (w) => MW - X0 >= w; // a heading over the bars only where it clears the numbers beside it
    const PL = {}, heads = [], panels = [], more = [], cy = [0, 0];
    let ord = 0, headed = ''; // the game whose heading is drawn: it goes with the first team that has anyone left
    lists.forEach(({ id, t, sub, n0, l: list, show }) => {
      const gm = view === 'Games',
        c = !two ? 0 : gm ? (headed === gid(id) ? 1 : 0) : (
          view === 'Workload' ? { RB: 0, WR: 1, TE: 0 } : { QB: 0, WR: 0, RB: 1, TE: 1, DST: 1 }
        )[id],
        x0 = c * (CW + CG);
      const gz = gm ? G[GK.find((z) => G[z].a === id || G[z].h === id)] : null,
        tn = (t) => (D.news[t] || []).slice(0, 3), nl = gm ? tn(id) : [],
        nh = gm ? Math.max(tn(gz.a).length, tn(gz.h).length) * 20 + (tn(gz.a).length + tn(gz.h).length ? 6 : 0) : 0;
      if (!list.length) return;
      if (gm && c === 0) { cy[0] = cy[1] = Math.max(...cy) + 46; headed = gid(id); }
      let y = cy[c];
      let cx = MX + MW + (RW ? RW + 56 : 0);
      const hd = { bgi: gm ? 'radial-gradient(' + Math.round(CW * 0.72) + 'px ' + (52 + nh) + 'px at 12% 0, ' + tint(id, 0.4) + ', transparent)' : 'none', id: 's' + id, sl: id, gz: null, hasG: gm && c === 0, gt: gm ? gz.a + ' at ' + gz.h : '', gk: gm ? openG(gid(id)) : null, gl: gm ? [['Total', has(gz.ou) ? gz.ou : '\u2013'], ['Spread', !has(gz.ih) || !has(gz.ia) ? '\u2013' : gz.ih === gz.ia ? 'Even' : (gz.ih > gz.ia ? gz.h : gz.a) + ' by ' + Math.abs(gz.ih - gz.ia).toFixed(1)]].map(([t, v]) => ({ t, v })) : [], gp: gm ? (has(gpsOf(gid(id))) ? gpsOf(gid(id)).toFixed(2).replace(/0$/, '') + ' of 5' : '\u2013') : '', gw: gm ? (gpsOf(gid(id)) || 0) * 20 : 0, lw: LW, t, wk: view === 'Workload' && roomy(150), sub: sub || list.length, x: x0, y, w: CW, lx: (MX + X0).toFixed(1), lt: view === 'Value' && roomy(flex ? 190 : 138) ? (flex ? 'What the salary buys at flex' : 'What his salary buys') : '', cols: COL.map(([t, , w]) => {
        const o = { t, x: cx, w };
        cx += w;
        return o;
      }), ticks: (view === 'Value' ? (two ? [] : [-5, 5, 10]) : view === 'Ownership' ? [25,
      50, 75] : [10,
      20]).filter((v) => v > lo && v < hi).map((v) => ({
        x: (MX + Xm(v)).toFixed(0), t: (view === 'Value' ? sg(v).replace('.0', '') : v + (view === 'Ownership' ? '%' : ''))
      })), rt: RW ? [0, 10, 20, 30, 40].map((v) => ({ x: (MX + MW + 24 + RX(v)).toFixed(0), t: v })) : [], gh: 0, nh: 34 + nh, news: nl.map((t,
      j) => ({ t, tm: id, y: 32 + j * 20, c: /may miss/.test(t) ? 'var(--mb)' : /Backup|out|doubtful/.test(t) ? 'var(--dn)' : 'var(--dim)' })) };
      heads.push(hd);
      y += 40 + nh;
      show.forEach((x, r) => {
        const h = r < 3 && S.ord === 'best first' ? 46 : 38;
        PL[key(x)] = { w: CW, x: x0, y, h, r, sec: id, o: ord++ };
        y += h;
      });
      hd.gh = y - hd.y - 34 - nh;
      if (list.length > show.length || (S.all[id] && list.length > n0)) {
        Object.assign(
          hd,
          {
            my: y + 4 - hd.y, mt: S.all[id] ? 'Show fewer' : `Showing ${show.length} of ${list.length}. Show all`,
            mg: () => { const less = S.all[id]; set({ all: { ...this.state.all, [id]: !less } }); if (less) backUp(id); }
          }
        );
        y += 34;
      }
      hd.ch = y - hd.y + 24;
      cy[c] = y + 48;
    });
    // the map: the same bars, folded into dots
    const MPW = S.iw - 88 - 448,
      // nobody owned has a strip of his own at the left, so a crowd there never reads as a few percent
      MPH = 640, MZ = Math.round(MPW * 0.14), mx = (o) => (o <= 0 ? 8 : MZ + 20 + Math.sqrt(cl(o / 90)) * (MPW - MZ - 70)), ms = (v) => 20 + cl((v - 2000) / 8000) * (MPW - 90), gaps = ALL.filter((x) => x.k && keep(x) && has(V(x))).map(V),
      yh = Math.max(pos === 'All' ? 12 : 4, ...gaps) + 0.3, yl = Math.min(pos === 'All' ? -5 : -3, ...gaps) - 0.3, my = (v) => (1 - cl((v - yl) / (yh - yl))) * (MPH - 52) + 30; // the corner words sit above the highest dot
    if (isMap) {
      // before ownership is out, left to right is salary
      const l = ALL.filter((x) => x.k && keep(x) && has(V(x)) && (x.c >= 5 || mark(x))), box = [[0, my(0) - 2, MPW, my(0) + 2]], put = [];
      l.sort((a, b) => V(b) - V(a));
      // those nearest the line find their places first, so a crowd grows away from it
      l.map((x, i) => [x, i]).sort((a, b) => Math.abs(V(a[0])) - Math.abs(V(b[0]))).forEach(([x, i]) => {
        // the free spot nearest to where he belongs: never further off than a point or so of ownership or of value
        const Y0 = my(V(x)), b0 = NO ? ms(x.s) : mx(own(x));
        let X = b0, Y = Y0, far = -1;
        for (const [dx, dy] of NO ? WIDE : own(x) > 0 ? AROUND : ASIDE) {
          const px = b0 + dx, py = Y0 + dy;
          // never into the other ownership group, nor over the line to the other side of what his salary buys
          if ((NO ? px < 8 || px > MPW - 8 : own(x) > 0 ? px < MZ + 14 : px > MZ) || (dy && (Y0 - my(0)) * (py - my(0)) <= 0)) continue;
          const d = Math.min(99, ...put.map((z) => Math.hypot(z[0] - px, z[1] - py)));
          if (d > far) { X = px; Y = py; far = d; }
          if (d >= 13) break;
        }
        put.push([X, Y]);
        PL[key(x)] = { x: X - 6, y: Y - 6, h: 12, r: 9, sec: 'Map', o: i };
      });
      const hit = (b) => b[0] < 0 || b[2] > MPW || b[1] < 0 || box.some((z) => b[0] < z[2] && b[2] > z[0] && b[1] < z[3] && b[3] > z[1]);
      // a name as near to another dot as to its own reads as that one's: it goes elsewhere, or is left to the press
      const astray = (b, p) => l.some((z) => { const q = PL[key(z)]; return q !== p && q.x + 6 > b[0] - 15 && q.x + 6 < b[2] + 15 && q.y + 6 > b[1] - 3 && q.y + 6 < b[3] + 3; });
      l.forEach((x) => {
        const p = PL[key(x)];
        box.push([p.x, p.y, p.x + 12, p.y + 12]);
      });
      const sel = S.sel, pri = (x) => (key(x) === sel ? 99 : 0) + (mark(x) ? 3 : 0) + Math.max(0, V(x)) + own(x) / 9;
      let n = 0;
      l.slice().sort((a, b) => pri(b) - pri(a)).forEach((x) => {
        const p = PL[key(x)], w = sn(x).length * 7.6 + 5;
        if (n > 44) return;
        for (const [dx, dy, al] of [[16, -4], [-w - 4, -4], [6 - w / 2, -20], [6 - w / 2, 13]]) {
          const b = [p.x + dx, p.y + dy, p.x + dx + w, p.y + dy + 19];
          if (!hit(b) && !astray(b, p)) {
            box.push(b);
            p.lb = [dx, dy];
            p.lw = w;
            n++;
            break;
          }
        }
        if (key(x) === sel && !p.lb) { p.lb = p.x + 16 + w > MPW ? [-w - 4, -4] : [16, -4]; p.lw = w; box.push([p.x + p.lb[0], p.y - 4, p.x + p.lb[0] + w, p.y + 15]); } // he pressed it: always named
      });
    }
    const y = isMap ? MPH + 40 : Math.max(...cy), T = (v) => (S.up ? v : 0);
    // what moved since the last layout decides how each row and card travels: same card = glide, map = fly, anything else = fade in where it belongs
    const sig = view + S.iw + Object.keys(PL).map(
      (k) => k + PL[k].sec + (PL[k].x | 0) + ',' + (PL[k].y | 0)
    ).join('') + heads.map((h) => h.sl + (h.w | 0) + ',' + (h.ch | 0)).join(''),
      txt = view + S.field + ti + pos;
    if (sig !== this.sg) {
      this.p0 = this.p1 || null;
      this.p1 = { n: COL.length, rw: RW, PL, view, HD: Object.fromEntries(heads.map((h) => [h.sl, h])) };
      this.sg = sig;
      this.gn = (this.gn || 0) + 1;
      this.vis = this.win; // who is on screen as this layout arrives: only they are animated
      this.nu = true;
      this.lp = { ...this.lp, ...(this.p0 || {}).PL };
      this.lh = { ...this.lh, ...(this.p0 || {}).HD };
    }
    if (txt !== this.tx) {
      this.t0 = this.t1 || {};
      this.t1 = {};
      this.tv0 = this.tv1;
      this.tv1 = view;
      this.tx = txt;
      this.tn = (this.tn || 0) + 1;
      this.tg = this.gn; // numbers count over in the layout they changed in, and never again in the next one
    }
    const P0 = this.p0, g2 = this.gn % 2, t2 = this.tn % 2, wasMap = P0 && P0.view === 'Map', fly = P0 && wasMap !== isMap;
    // "Show all" brings in people the charts leave out: they take new rows at the end, so nobody else's row changes hands
    const held = new Set(KEYS);
    KEYS.push(...Object.keys(PL).filter((k0) => !held.has(k0)));
    const near = ([a, b], ...l) => l.some((z) => z && z.y + (z.h || z.ch || 0) > a && z.y < b), nx = isMap ? 0 : MX + MW + (RW ? RW + 56 : 0), nu = this.nu;
    this.nu = false;
    // a card that goes to the other column would cross the one coming the other way, so it fades in there instead
    const H1 = Object.fromEntries(heads.map((h) => [h.sl, h]));
    const stays = (o, p) => Math.abs(o.x - p.x) < CW / 2, last = this.last || (this.last = {});
    const rows = KEYS.map((k0) => {
      const x = BT[k0] || BY[k0],
        p = PL[k0], on = !!p, o = P0 && P0.PL[k0], go = on && o && (fly ? (wasMap || P0.view !== 'Map') : isMap || (o.sec === p.sec && stays(o, p))),
        mode = !on ? (o && !fly ? 'bye' : 'off') : go ? (fly ? 'fly' : 'go') : 'in', shown0 = near(this.vis, p, o);
      if (mode === 'off' || (mode === 'bye' && (!shown0 || o.y + o.h > y || o.x + (isMap ? 12 : Math.max(o.w || 12, CW)) > LW + 16))) return {
        on: false, dsp: 'none', cls: 'rw', id: 'h-' + k0, dl: 0, w: 0, h: 0, tr: 'none', bg: 'transparent', sh: 'none', tw: 'transparent', zi: 0
      };
      // whoever leaves fades out as he was, never redrawn in the layout that is arriving
      if (mode === 'bye' && last[k0]) return { ...last[k0], cls: 'rw m-bye' + g2 + (last[k0].dot ? ' dot' : ''), id: 'h-' + k0, mode, seen: false, mv: null, exp: false, zi: 0, go: () => {} };
      const q = on ? p : o,
        c = hue(x), isO = on && S.sel === k0, yy = chip(x), v1 = !isMap ? Xm(val(x)) : 0, car = view === 'Workload' ? Xm(x.i[4] || 0) : 0,
        big = q.h === 46, mine = !!mark(x), up = mode === 'go' && !isMap ? Math.round(cl((o.y - p.y) / 400) * 6) : 0,
        // his card is on its way: he waits for it
        late = mode === 'in' && P0 && !fly && P0.HD[q.sec] && H1[q.sec] && stays(P0.HD[q.sec], H1[q.sec]) && Math.abs(P0.HD[q.sec].y - H1[q.sec].y) > 8,
        dl = late ? 140 : mode === 'in' && P0 ? 75 + Math.min(45, q.r * 4) : P0 ? Math.min(70, q.r * 5) : 60 + Math.min(160, q.o * 4);
      const bl = isMap ? 0 : Math.min(X0, v1),
        bw = isMap ? 12 : Math.max(1.5, Math.abs(v1 - X0)), was = this.t0[k0], cells = COL.map(([t, f]) => f(x));
      this.t1[k0] = cells;
      let cx = MX + MW + (RW ? RW + 56 : 0);
      const row = { ...tog(x), on: true, dsp: 'block', cls: 'rw m-' + (shown0 ? mode : 'at') + g2 + (isMap ? ' dot' : isO ? ' on' : ''), al: x.n + ', ' + say(x) + (isO ? ', close' : ', open'), tt: isMap ? x.n + ', ' + x.p + ' ' + x.t + ', ' + money(x.s) + ': value ' + sg(V(x)) + ', ' + pc(own0(x)) + ' owned, ' + x.c.toFixed(1) + ' points' : '', go: on ? openAt(p.sec, x) : () => {
      }, exp: !!isO, dot: isMap, seen: on && near(this.win, p, o) && !(nu && mode === 'in'), mode, mv: on ? { mx: isMap ? 0 : MX, nx, b: isMap ? [0, 12] : view === 'Workload' ? [bl, car] : [bl, bw], b2: [bl + car, view === 'Workload' ? Math.max(0, v1 - car) : 0] } : null, id: (on ? 'r-' : 'h-') + k0, y: yy, hy: !isMap && !!yy.t, nw: isMap ? p && p.lw || 0 : NW, pe: isMap && !(p && p.lb) ? 'none' : 'auto', tr: `translate(${q.x.toFixed(1)}px,${q.y.toFixed(1)}px)`, w: isMap ? 12 : (on ? CW : Math.min(o.w || 12, CW)).toFixed(0), h: q.h, dl, zi: !on ? 0 : mode === 'in' ? 1 : isMap ? (isO ? 6 : 2) : 2 + up + (p.x > 0 ? 7 : 0), bg: isMap ? 'transparent' : 'var(--cd)', sh: 'none', tw: tint(x.t,
      isO ? 0.42 : 0.26),
      t: sn(x),
      fs: isMap ? 14 : big ? (open && view === 'Games' && sn(x).length > 11 ? 17 : 21) : 16.5, nc: live && started(x) ? 'var(--mut)' : mine || isO ? 'var(--ink)' : 'var(--nm)',
      ps: (flex || view === 'Games') && !isMap ? x.p : '', q: isMap ? '' : x.q, qc: qcol(x.q),
      nl: isMap ? (q.lb ? q.lb[0] : 0) : NX,
      ny: isMap && q.lb ? q.lb[1] : 0, nh: isMap ? '20px' : '100%', no: isMap ? (q.lb ? 1 : 0) : 1, cgd: isMap ? 'none' : 'block',
      mx: isMap ? 0 : MX,
      bl: bl.toFixed(1), bh: isMap ? 12 : big ? 16 : 11, br: isMap ? '6px' : '0 3px 3px 0', c, og: v1 < X0 && !isMap ? 'right' : 'left',
      rg: isMap && isO ? '0 0 0 3px var(--bg), 0 0 0 6px var(--ink)' : isMap && mine ? '0 0 0 2px var(--bg), 0 0 0 3.5px var(--ink)' : 'inset 0 1px 0 rgba(255,255,255,.3), 0 5px 14px -5px ' + c,
      tl: (bl + car + 0).toFixed(1), to0: (-car).toFixed(1),
      tw: view === 'Workload' ? Math.max(0, v1 - car - 0).toFixed(1) : 0, to: view === 'Workload' ? 1 : 0,
      bcw: view === 'Workload' ? car.toFixed(1) : bw.toFixed(1), c1: view === 'Workload' ? shade(c) : c,
      br1: view === 'Workload' ? (v1 - car > 1 ? '0' : '0 3px 3px 0') : isMap ? '6px' : '0 3px 3px 0',
      rn: RW && mode === 'go' && P0 && !P0.rw ? 'nw' + g2 : RW ? '' : 'gone',
      ro: RW ? 1 : 0, rl: RW ? (MX + MW + 24 + RX(x.f) - MX).toFixed(1) : 0, rw: RW ? (RX(x.ce) - RX(x.f)).toFixed(1) : 0,
      rc: RW ? (MX + MW + 24 + RX(x.c) - MX).toFixed(1) : 0,
      v: isMap ? [] : Array.from({ length: NC }, (_, j) => {
        const cc = COL[j], w = cc ? cc[2] : 40, l = cc ? cx : CW - 40;
        if (cc) cx += w;
        return {
          nw: !cc ? 'gone' : mode === 'go' && P0 && j >= P0.n ? 'nw' + g2 : '', t: cc ? cells[j] : '', l: l.toFixed(1), w, o: cc ? 1 : 0,
          an: mode === 'go' && shown0 && this.tv0 === view && this.tg === this.gn && cc && was && was[j] !== undefined && was[j] !== cells[j] ? 'tk' + t2 : 'none', fs: j ? 14 : big ? 21 : 16,
          fw: j ? 450 : 650, c: j ? 'var(--dim)' : 'var(--ink)'
        };
      }) };
      if (on) last[k0] = row;
      return row;
    });
    const H0 = H1, cards = SLOTS.map((s) => {
      const h = H0[s], o = P0 && P0.HD[s], z = h || o;
      if (!z) return { on: false, dsp: 'none', cls: '', id: '', dl: 0, x: 0, y: 0, w: 0, ch: 0, bgi: 'none' };
      const m = !h ? 'bye' : o && stays(o, h) ? 'go' : 'in';
      if (!h && (z.y >= y || z.x + z.w > LW + 16)) return { on: false, dsp: 'none', cls: '', id: '', dl: 0, x: 0, y: 0, w: 0, ch: 0, bgi: 'none' };
      return {
        ...z, ...(h ? {} : { ch: Math.min(z.ch, y - z.y), gh: Math.max(0, Math.min(z.gh, y - z.y - z.nh)), mt: '' }), on: true, dsp: 'block', nz: !z.gz, cls: 'm-' + (near(this.vis, h, o) ? m : 'at') + g2, seen: m === 'go' && near(this.win, h, o), mv: h ? { nx, lx: +h.lx, w: h.w + 32 } : null, dl: P0 ? 0 : 30 * heads.indexOf(h),
        cols: Array.from(
          { length: NC },
          (_, j) => (
            z.cols[j] ? { ...z.cols[j], o: 1, nw: m === 'go' && P0 && j >= P0.n ? 'nw' + g2 : '' } : { nw: 'gone', t: '', x: z.w - 40, w: 40, o: 0 }
          )
        )
      };
    });
    // the table, with the same panel under the row you press
    const SETN = D.columns.map((z) => z[0]), setC = SETN.find((z) => z.toLowerCase() === S.cs);
    const pcf = (v) => (has(v) ? v + '%' : ''), fx = (v) => (has(v) ? Number(v).toFixed(1) : '');
    const COLS = (setC ? [['Player', (x) => x.n, (x) => x.n], ['Salary', (x) => x.s, (x) => money(x.s)], ...FC.filter((c) => c.g === setC).map((c) => {
      const i = FI[c.k], f = (x) => {
        const z = detail(x).v[i];
        return z ? z[0] : null;
      };
      return [c.t, f, (x) => fmt(f(x), c.f)];
    })] : [['Player', (x) => x.n, (x) => x.n], ['Salary', (x) => x.s, (x) => money(x.s)], ['Points', (x) => x.c, (x) => x.c.toFixed(1)], [flex ? 'Flex value' : 'Value', V, (x) => sg(V(x))], ['Cash own', (x) => x.own, (x) => pc(x.own)], ['GPP own', (x) => x.g, (x) => pc(x.g)], ['Floor', (x) => x.f, (x) => fx(x.f)], ['Ceiling', (x) => x.ce, (x) => fx(x.ce)], ['Boom', (x) => x.i[0], (x) => pcf(x.i[0])], ['Bust', (x) => x.i[1], (x) => pcf(x.i[1])], ['Snaps', (x) => x.i[2], (x) => pcf(x.i[2])], ['Targets', (x) => x.i[3], (x) => fx(x.i[3])], ['Carries', (x) => x.i[4], (x) => fx(x.i[4])], ['Team pts', tot, (x) => one(tot(x))]]).slice(0, open ? 9 : 14);
    const sc = Math.min(S.sort, COLS.length - 1), tl = !isT ? [] : ALL.filter(keep).sort((a, b) => {
      const f = COLS[sc][1], u = f(a), v = f(b);
      if (!has(u) || !has(v)) return has(v) - has(u);
      const c = typeof u === 'string' ? u.localeCompare(v) : u - v;
      return S.desc ? -c : c;
    });
    // the tool's own lists: who is on each, and why
    const MT = ['Cash', 'GPPs', 'Signals'], mt = S.mt || 'Cash', listed1 = isM ? D.models[{ Cash: 'cash', GPPs: 'gpp', Signals: 'signals' }[mt]] : [];
    // each side with its own ownership, whatever the other views show
    const gppM = mt === 'GPPs' || (mt === 'Signals' && S.field === 'GPP'), ownM = (x) => (gppM ? x.g : x.own), inPos = (x) => pos === 'All' || (flex ? FX.includes(x.p) : x.p === pos);
    this.order = isT ? tl.slice(0, S.rows).map(key) : isS ? [...new Set(D.stacks.slice().sort((u, v) => v.lift - u.lift).map((z) => named(z.qb)).filter(Boolean).map(key))] : isM ? [...new Set(listed1.flatMap((z) => z.rows.map((q) => 'p' + q[0])))].filter((k) => BY[k] && inPos(BY[k])) : Object.keys(PL).sort((u, v) => PL[u].o - PL[v].o);
    const grid = 'minmax(310px, 2.4fr) repeat(' + (COLS.length - 1) + ', minmax(0, 1fr))';
    // the betting market's own line on him, one row a stat: a touchdown has no line, only its chance
    const propRows = (x) => {
      const l = D.props.l[x.id];
      return [{ g: 'Prop lines', l: l ? l.map((z) => ({ t: has(z.line) ? `${z.m}, ${Math.round(z.p * 100)}% to go over` : z.m, v: has(z.line) ? z.line : Math.round(z.p * 100) + '%', w: 0, o: 0, c: 'var(--ink)' }))
        : [{ t: Object.keys(D.props.l).length ? 'None posted for him.' : /^No props pulled/.test(D.props.note || 'No props pulled') ? 'Not in yet. They come with your first sync on Saturday.' : D.props.note, v: '', w: 0, o: 0, c: 'var(--dim)' }] }];
    };
    const numbers = (x) => D.columns.map(([g, l]) => ({ g, l: l.map((c) => {
      const z = detail(x).v[FI[c[0]]];
      return {
        t: c[1], v: z ? fmt(z[0], c[2]) : c[0] === 'PropPts' ? 'Not posted' : '\u2013', w: z && has(z[1]) ? Math.max(2, z[1]) : 0,
        o: z && has(z[1]) ? 1 : 0, c: z ? 'var(--ink)' : 'var(--dim)'
      };
    }) }));
    const weeks = (x) => {
      const l = detail(x).wk,
        mx = Math.max(20, ...l.map((z) => z[8] || 0)), b = (v) => (has(v) ? v + '' : ''), share = (v) => (has(v) ? minus(Math.round(v)) + '%' : '');
      return l.map(
        (z) => ({
          bg: z[0] === S.wkc ? 'var(--chip)' : 'transparent', a: z[0], o: z[1], s: share(z[2]), t: b(z[3]), c: b(z[4]), r: b(z[6]), h: b(z[7]),
          y: share(z[5]), d: has(z[8]) ? one(z[8]) : '', w: Math.max(0, (z[8] || 0) / mx * 100).toFixed(0)
        })
      );
    };
    const CW2 = { CORE: 'Core play', PLAY: 'Play', NEUTRAL: 'Neutral', AVOID: 'Avoid', TARGET: 'Target', LEVERAGE: 'Leverage', FADE: 'Fade' },
      model = (x) => {
      const n = detail(x), c = n.cl, him = x.p === 'DST' ? 'them' : 'him';
      return {
        l: c[0] ? [['Cash', CW2[c[0]] || c[0], c[1]], ['GPP', CW2[c[2]] || c[2], c[3]]].map(([t, v, w]) => ({ t, v, w })) : [], none: !c[0],
        noneT: 'It made no call on ' + him + '.', tg: n.tg.map((z) => ({ t: z[1] })), hasG: n.tg.length > 0, tgT: 'Signals on ' + him,
        f: [
          ['In the best 1% of simulated lineups', pc(c[6])], ['That against the ownership', sg(c[7])],
          ['Best other play at this price', c[5] || '\u2013'], ['Who he is paired with', (c[4] || '\u2013').replace(/;/g, ',')],
          ['Depth chart', n.dp ? nth(n.dp) + ' at ' + x.p : '\u2013'], ['DraftKings average', one(n.dv)],
          ['Recent games used, up to 3', n.gm ? Math.min(3, n.gm) + (n.lc ? ', too few to trust' : '') : '\u2013']
        ].filter(([t]) => x.p !== 'DST' || !/paired|Depth|Recent/.test(t)).map(([t, v]) => ({ t, v }))
      };
    };
    const stacks = () => {
      const l0 = D.stacks,
        l = l0.slice().sort((u, v) => v.lift - u.lift), lo = Math.min(0.8, ...l0.map((z) => z.lift || 1)),
        hi = Math.max(1.5, ...l0.map((z) => z.lift || 1)), X = (v) => (v - lo) / (hi - lo) * 100;
      return l.filter((z) => named(z.qb)).map((z) => {
        const q = named(z.qb);
        return { q: z.qb, opp: q.o, m: 'with ' + z.m.join(' and '), br: (() => {
          const o = ALL.filter((x) => x.t === q.o && FX.includes(x.p) && !x.q && x.c >= 8).sort((u, v) => v.c - u.c)[0];
          return o ? 'Opponent: ' + sn(o) + ', ' + money(o.s) + ', ' + (has(o.g) ? o.g + '%' : o.c.toFixed(1) + ' points') : '';
        })(), g: q.t + ' v ' + q.o, s: money(z.s), v: has(z.top) ? z.top.toFixed(2) + '%' : '\u2013', e: sg(z.lev), z: X(1).toFixed(1), l: Math.min(X(z.lift), X(1)).toFixed(1), w: Math.max(0.6, Math.abs(X(z.lift) - X(1))).toFixed(1), tw: tint(q.t, 0.3), c: hue(q), al: 'Open ' + z.qb, go: openAt('', q), big: z.lift >= 1.2 ? 21 : 16.5, ...(() => {
          const of = (o) => [o.qb, ...o.m].map(named).filter(Boolean), id = (o) => [o.qb, ...o.m].join(), P = of(z), on = P.every(mark), mine = on && P.some((x) => inP(x, 'G'));
          if (P.some(started)) return { ab: 'Started', ag: () => toast(`${sn(q)}'s game has started, so this stack is locked.`), af: 'var(--dim)', abg: 'transparent', abs: 'none' };
          // all of them in his cash pool: a GPP lineup can use them as they are
          if (on && !mine) return { ab: 'In your pool', ag: () => toast('All of them are in your cash pool, and a GPP lineup can use them from there.'), af: 'var(--dim)', abg: 'transparent', abs: 'none' };
          return { ab: on ? 'Take out of GPP' : 'Add to GPP', ag: () => {
            const was = stacked.read();
            if (!on) {
              for (const o of D.stacks) if (was[id(o)] && !of(o).every(mark)) delete was[id(o)]; // he broke that one up by hand since
              was[id(z)] = Object.fromEntries(P.map((x) => [key(x), !!mark(x)]));
              setPool(P.filter((x) => !mark(x)).map((x) => [x, 'G']));
            } else {
              // taking a stack out leaves whoever was in his pool before it, and whoever another stack he added still needs. What was
              // there before is kept until they have left: if the sheet refuses, the next press must still know
              const before = was[id(z)] || {}, others = D.stacks.filter((o) => id(o) !== id(z) && was[id(o)] && of(o).every(mark));
              const out = P.filter((x) => {
                if (before[key(x)] || !inP(x, 'G')) return false;
                const keep = others.filter((o) => of(o).some((q) => key(q) === key(x)));
                for (const o of keep) was[id(o)][key(x)] = false; // the last of them takes him out
                return !keep.length;
              });
              if (out.length) setPool(out.map((x) => [x, '']));
              else { delete was[id(z)]; toast('Nobody left your GPP pool: each of them was in it before, or is in another stack you added.'); }
            }
            stacked.keep(was);
          }, af: on ? 'var(--ink)' : 'var(--dim)', abg: on ? 'var(--chip)' : 'transparent', abs: on ? 'none' : 'inset 0 0 0 1px rgba(255,255,255,.14)' };
        })() };
      });
    };
    const mdl = () => {
      const two1 = [{ h: 0, l: [] }, { h: 0, l: [] }];
      for (const z of listed1) {
        const all = z.rows.map(([id, note, why1]) => [BY['p' + id], note, why1]).filter(([x]) => x && inPos(x)), full = (S.ml || {})[z.k], l = full ? all : all.slice(0, 6);
        if (!all.length) continue;
        const col = open || LW < 1000 || two1[0].h <= two1[1].h ? two1[0] : two1[1]; // the shorter one, so they end near each other
        col.h += 90 + l.reduce((a, q) => a + (q[2] ? 70 : 44), 0);
        col.l.push({
          t: z.t, s: [z.s, z.np ? 'Not proven yet.' : ''].filter(Boolean).join(' '), n: all.length, hasMore: all.length > 6, mt: full ? 'Show fewer' : `Show all ${all.length}`, own: { boom: 'Boom', bust: 'Bust', matchup: 'Opp rank' }[S.by] || (gppM ? 'GPP own' : 'Cash own'),
          more: () => set({ ml: { ...(S.ml || {}), [z.k]: !full } }), nine: z.k === 'core',
          rows: l.map(([x, note, why1]) => ({
            ...tog(x), id: 'r-' + key(x), n: sn(x), nc: mark(x) ? 'var(--ink)' : 'var(--nm)', sub: [x.p, x.q ? (STATUS[x.q] || x.q).toLowerCase() : '', started(x) ? 'started' : '', note].filter(Boolean).join(', '), w: why1, hasW: !!why1, t: x.t, pid: x.id, s: k1(x.s), c: x.c.toFixed(1), v: sg(V(x)), o: S.by === 'boom' ? x.i[0] + '%' : S.by === 'bust' ? x.i[1] + '%' : S.by === 'matchup' ? (has(x.i[6]) ? nth(x.i[6]) : '\u2013') : pc(ownM(x)),
            hc: S.by === 'ownership' ? ownHue(ownM(x)) : S.by === 'team' ? 'var(--nm)' : hue(x), al: 'Open ' + x.n, go: openAt('', x), tw: tint(x.t, 0.3), on: key(x) === SL ? 'var(--chip)' : 'transparent'
          }))
        });
      }
      return two1.filter((z) => z.l.length);
    };
    const pairs = () => ALL.filter((x) => x.p === 'QB' && detail(x).cl[4] && x.c >= 10).sort((u, v) => (detail(v).cl[6] || 0) - (detail(u).cl[6] || 0)).slice(0, 14).map(
      (x) => ({ n: sn(x), t: x.t, p: detail(x).cl[4].replace(/;/g, ','), o: detail(x).cl[6] + '%', go: openAt('', x) })
    );
    const game = (z) => {
      const g = G[z],
        A = g.t[g.a], B = g.t[g.h], d = (g.ih || 0) - (g.ia || 0),
        pr = (t, u, v, f = (s) => s, low, sgn, k = Math.max(Math.abs(u), Math.abs(v)) || 1) => ({
          t, a: has(u) ? f(u) : '\u2013', b: has(v) ? f(v) : '\u2013',
          ...(
            sgn ? {
              wa: (Math.abs(u) / k * 48).toFixed(0), wb: (Math.abs(v) / k * 48).toFixed(0), ra: u >= 0 ? 50 : (50 - Math.abs(u) / k * 48).toFixed(0),
              lb: v >= 0 ? 50 : (50 - Math.abs(v) / k * 48).toFixed(0), z0: 1
            } : { wa: (Math.abs(u) / k * 100).toFixed(0), wb: (Math.abs(v) / k * 100).toFixed(0), ra: 0, lb: 0, z0: 0 }
          ),
          ca: has(u) && (low ? u < v : u > v) ? 'var(--ink)' : '#747c89', cb: has(v) && (low ? v < u : v > u) ? 'var(--ink)' : '#747c89'
        }),
        p1 = (v) => v.toFixed(1), e3 = (v) => (v >= 0 ? '+' : '\u2212') + Math.abs(v).toFixed(2),
        P = (i, t, f, low, sgn) => pr(t, A.pb[i], B.pb[i], f, low, sgn), mc = (r) => (r && r[0] <= 5 ? 'var(--up)' : 'var(--ink)'),
        mvs = g.mv.map(([at, what, from, to]) => [at, what === 'total' ? 'Total ' + line1(from) + ' to ' + line1(to) : g.h + ' ' + line1(from, true) + ' to ' + line1(to, true)]);
      return { n: g.a + ' at ' + g.h, sub: [g.ko.replace(' ET', ''), g.st].filter(Boolean).join(', '), sb2: [g.rf, g.sf, g.div ? 'division game' : ''].filter(Boolean).join(', '), ou: has(g.ou) ? g.ou : '\u2013', sp: !has(g.ia) ? '\u2013' : d === 0 ? 'Pick' : (d > 0 ? g.h : g.a) + ' by ' + Math.abs(d).toFixed(1), a: g.a, h: g.h, glow: glow(g.a, '12%') + ',' + glow(g.h, '88%'),
      wx: g.wx ? [
        g.wx[0] + '\u00b0', has(g.wx[1]) && `wind ${g.wx[1]} mph`, has(g.wx[2]) && `gusts ${g.wx[2]}`, has(g.wx[3]) && (g.wx[3] >= 0.01 ? `rain ${g.wx[3].toFixed(2)} in` : 'dry')
      ].filter(Boolean).join(', ') : /retractable/.test(g.rf) ? 'The roof can open. No forecast here.' : /dome|closed/.test(g.rf) ? 'Under a roof, so weather does not matter.' : 'No forecast yet.',
      cmp: [
        pr('Expected points', g.ia, g.ih, p1), pr('Moneyline', 1, 1, (v) => v), pr('Game pace score, 1 to 5', A.gps, B.gps, (v) => v + ''),
        pr('Days of rest', g.rest[0], g.rest[1], (v) => v + ''), pr('Plays a game, last five', A.wk[0], B.wk[0], p1),
        pr('Red zone trips, last five', A.wk[1], B.wk[1], p1), pr('Pass rate, last five', A.wk[2], B.wk[2], (v) => v + '%'),
        P(0, 'Seconds per play, season', p1, true), P(1, 'Pass rate over expected, season', sg, false, true), P(2, 'Explosive plays, season', (v) => p1(v) + '%')
      ].map((q, i) => (i === 1 ? { ...q, a: minus(A.ml || '\u2013'), b: minus(B.ml || '\u2013'), z0: 0, wa: 0, wb: 0, ca: 'transparent', cb: 'transparent' } : q)),
      epa: [
        P(3, 'Passing offense', e3, false, true), P(4, 'Running offense', e3, false, true), P(5, 'Pass defense allows', e3, true, true),
        P(6, 'Run defense allows', e3, true, true), P(7, 'Defense gives up success', (v) => Math.round(v) + '%', true)
      ],
      mu: PS.map(
        (p) => ({
          p, a: A.sos[p] ? nth(A.sos[p][0]) : '\u2013', b: B.sos[p] ? nth(B.sos[p][0]) : '\u2013', ca: mc(A.sos[p]), cb: mc(B.sos[p]),
          fa: A.sos[p] ? sg(A.sos[p][1]) : '\u2013', fb: B.sos[p] ? sg(B.sos[p][1]) : '\u2013'
        })
      ),
      mv: mvs.map((m) => ({ w: m[0], t: m[1].replace(/-/g, '\u2212') })),
      noMv: !mvs.length, nw: [g.a, g.h].flatMap((t) => teamOut(t).map((z) => ({ t, s: z.t, c: z.c }))),
      hasN: [g.a, g.h].some((t) => teamOut(t).length),
      st: D.stacks.filter((s) => named(s.qb) && [g.a, g.h].includes(named(s.qb).t)).map(
        (s) => ({ t: s.qb + ' with ' + s.m.join(' and '), v: has(s.top) ? s.top.toFixed(2) + '%' : '\u2013' })
      ),
      us: [g.a, g.h].map((t) => ({ t: t + ' usage', go: toTeam(t) })),
      hasS: D.stacks.some((s) => named(s.qb) && [g.a, g.h].includes(named(s.qb).t)), go: goG(z) };
    };
    const OWNIN = live ? !NO : ALL.some((x) => has(x.own)),
      gb = HEAT[S.by], dw = panel(), GP = SL.startsWith('g:') && G[SL.slice(2)] ? SL.slice(2) : '', isOut = SL === 'news';
    const TW = {
      Value: 39, Map: 31, Ownership: 75, Workload: 67, Games: 49, Stacks: 46, Models: 51, Table: 38, Cash: 35, GPPs: 38, Signals: 52, All: 19, QB: 22, RB: 19, WR: 26, TE: 19, FLEX: 37, DST: 30,
      Why: 33, Numbers: 63, Weeks: 47, Model: 43
    },
      thumb = (ts, t, pad) => {
      let l = 3;
      for (const z of ts) {
        if (z === t) return { l, w: TW[z] + pad };
        l += TW[z] + pad;
      }
      return { l: 3, w: 0 };
    }, sized = (ts,
    pad) => ts.map((z) => ({ ...z, w: TW[z.t] + pad })), PT = ['Why', 'Numbers', 'Weeks', 'Model'], PZ = ['QB', 'RB', 'WR', 'TE', 'FLEX',
    'DST'], tabs = (ts, on,
    go) => ts.map((t, i) => ({
      t, on: t === on, fg: t === on ? 'var(--ink)' : 'var(--dim)', u: t === on ? 'var(--ink)' : 'transparent', go: () => go(t)
    }));
    const pick = (id, pre, t, ts, go) => ({ id, pre, t, open: S.menu === id, tg: () => set({ menu: this.state.menu === id ? '' : id }), items: ts.map((z, i) => ({ t: z, on: z === t, fw: z === t ? 650 : 450, bg: z === t ? 'var(--chip)' : 'transparent', go: () => {
      go(z, i);
      set({ menu: '' });
    }
    })) });
    // the most owned, and which of them he has: cash counts his cash pool, a GPP can use anyone in his pool
    const TOP = ALL.filter((x) => !/D|OUT|IR/.test(x.q) && own(x) > 0).sort((a, b) => own(b) - own(a)).slice(0, 11), inIt = (x) => (S.field === 'GPP' ? !!mark(x) : mark(x) === 'C');
    const MD = isM ? mdl() : [], NONE = isT ? !tl.length : isM ? false : !isS && !Object.keys(PL).length, span = yh - yl, step = span <= 7 ? 1 : span <= 12 ? 2 : 4;
    const LOW = !isMap ? [] : ALL.filter((x) => x.k && keep(x) && !started(x) && (!OWNIN || own(x) < 10) && V(x) > 0);
    return {
    LW, sp: ' ',
    vi: thumb(VIEWNAMES, view, snug ? 15 : 32), pi: thumb(['All', ...PZ], pos, snug ? 12 : 26), views: sized(tabs(VIEWNAMES, view, (t) => {
      this.see(t);
      top();
    }), snug ? 15 : 32), posb: sized(tabs(['All', ...PZ], pos, (t) => {
      set({ pos: t, menu: '', view: view === 'Workload' && (t === 'QB' || t === 'DST') ? 'Value' : view });
      top();
    }), snug ? 12 : 26),
    notStk: !isS,
    sgap: tight ? '4px' : '7px', sfs: tight ? '14px' : '15px',
    sent: isS ? [pick('c', 'Stacks colored by the quarterback\u2019s', S.by === 'ownership' ? 'GPP ownership' : S.by, ['ownership', 'boom', 'bust', 'matchup', 'team'], (t) => set({ by: t }))] : isM ? [
      pick('c', 'The tool\u2019s own lists, colored by', S.by, ['ownership', 'boom', 'bust', 'matchup', 'team'], (t) => set({ by: t }))
    ] : [
      pick(
        'f', 'Showing', S.f, [...Object.keys(POOLS), ...Object.keys(ONLY)],
        (t) => set({ f: t, ...(t === 'my GPP pool' ? { field: 'GPP' } : t === 'my cash pool' ? { field: 'cash' } : {}) })
      ),
      pick('p', 'at', RNG[S.tier][0], RNG.map((r) => r[0]), (t, i) => set({ tier: i })),
      ...(isB ? [pick('o', 'ranked by', S.ord, ['best first', 'salary', 'points'], (t) => set({ ord: t }))] : []),
      ...(view === 'Games' ? [pick('go', 'games by', S.go, ['game total', 'pace score', 'closest spread'], (t) => set({ go: t }))] : []),
      ...(
        isT ? [
          pick(
            'cs', 'with', S.cs + ' columns', ['the main', ...SETN.map((z) => z.toLowerCase())].map((z) => z + ' columns'),
            (t) => set({ cs: t.replace(' columns', ''), sort: 2, desc: true })
          )
        ] : []
      ),
      pick('w', isT ? 'and' : 'with', S.field + ' ownership', ['cash ownership', 'GPP ownership'], (t) => set({ field: t.split(' ')[0] })),
      pick('c', 'colored by', S.by, ['ownership', 'boom', 'bust', 'matchup', 'team'], (t) => set({ by: t }))
    ],
    saving: !!pool.sending, avgs: OWNIN && !tight,
    // beside the panel there is no room for it, except on a wide screen
    sug: (() => { const n = suggested().length, all = addedAll().length; return { has: n + all > 0 && (LW >= 1040 || (!open && !tight)), t: n ? `${n} suggested${LW >= 1040 ? ' for your pool' : ''}` : `${all} suggested, all added`, go: () => toggle('start') }; })(),
    pools: [['Cash pool', 'C', 'my cash pool', 'own'], ['GPP pool', 'G', 'my GPP pool', 'g']].map(([t, k, f, o]) => {
      const l = ALL.filter((x) => inP(x, k));
      return {
        t, n: l.length, go: () => set({ f: S.f === f ? 'everyone' : f, pos: 'All', ...(S.f === f ? {} : { field: k === 'G' ? 'GPP' : 'cash' }) }),
        fg: S.f === f ? 'var(--ink)' : 'var(--dim)',
        av: l.length && l.some((x) => has(x[o])) ? Math.round(l.reduce((a, x) => a + x[o], 0) / l.length) + '%' : '\u2013',
        c: PS.map(
          (p) => ({
            p, n: l.filter((x) => x.p === p).length, al: t + ', ' + p,
            go: () => set({ f, field: k === 'G' ? 'GPP' : 'cash', pos: p, view: view === 'Workload' ? 'Value' : view })
          })
        )
      };
    }),
    how: flex ? 'RB, WR and TE all start at one salary line here, so they compare with each other.' : {
      Value: 'Every bar starts at what his salary usually buys. Right of the line is better.',
      Map: `Higher: worth more than his salary. ${NO ? 'Further right: a higher salary, until ownership is out.' : 'Further right: more of the field has him.'} Ringed: in your pool. Anyone projected 5 or more is here.${open ? '' : ' Crowded dots sit a little off their spot; hover for the exact value.'}`,
      Ownership: 'How much of the field has him.',
      Workload: 'Carries and targets a game over his last five. The dark part is carries, the bright part is targets.',
      Games: 'Away team left, home team right. Bars are projected points. Press a game for its details.', Stacks: '', Models: 'Every list the tool makes itself. Press a player for the rest of his story.',
      Table: 'Press a heading to sort, a player to open him.'
    }[view] + (RW && isB ? ' The thin line: a bad day to a good one, with a tick at his projection.' : '') + (isB ? ` White names: your pool.${S.ord === 'best first' ? ' Larger: top three.' : ''}` : ''),
    isG: !!gb && !tight && !(open && view === 'Games') && (S.by !== 'ownership' || OWNIN), isNoOwn: S.by === 'ownership' && !OWNIN && !tight,
    grad: `linear-gradient(${gb && gb[3] ? 270 : 90}deg,` + HOT.map((c, i) => c + ' ' + AT[i] * 100 + '%').join(',') + ')', g0: gb ? gb[1] : '', g1: gb ? gb[2] : '',
    stkG: open || LW < 1250 ? 'minmax(0, 1fr)' : 'minmax(0, 1.5fr) minmax(0, 1fr)',
    lowO: open ? 0 : 1, lowV: open ? 'hidden' : 'visible', lowNone: !isMap || LOW.length ? '' : ALL.some((x) => x.k && keep(x) && !started(x)) ? `Nobody you are showing is worth more than his salary${OWNIN ? ' and under 10% owned' : ''}. Widen it with the words at the top.` : 'Every game in what you are showing has started.', lowT: OWNIN ? 'Worth more, under 10% owned' : 'Worth more, before ownership is in', rOn: S.ro || !live, rOff: !S.ro && live,
    live, cards, clr: () => set({ f: 'everyone', tier: 0, pos: 'All' }),
    rp: { can: NOW > 0 && !isM, go: () => this.play(), t: S.play ? 'Pause' : 'Play', ic: S.play ? '\u2759\u2759' : '\u25b6', w: (ti / NOW * 100).toFixed(2), when: live ? 'Now' : D.replay.cap[ti][0], back: () => this.quit(), start: () => {
      this.setState({ ro: true });
      this.play();
    }, cap: live ? '' : D.replay.cap[ti][1], ck: 'cp' + ti % 2, st: D.replay.cap.map((z, i) => ({
      x: (i / NOW * 100).toFixed(2), al: 'Show the board at ' + (i === NOW ? 'now' : z[0]), t: z[0] + ': ' + z[1],
      c: i <= ti ? 'var(--ink)' : '#5a6270', go: () => this.step(i)
    })) },
    noOwn: NO,
    sync: () => showPanel({ kind: 'run', command: 'dfs sync' }), isStk: isS, noStk: isS && !D.stacks.length, yesStk: isS && D.stacks.length > 0, isMd: isM && MD.length > 0, noMd: isM && !MD.length, isM1: isM, md1: MD, mdG: MD.length > 1 ? 'minmax(0, 1fr) minmax(0, 1fr)' : 'minmax(0, 1fr)', isSig: mt === 'Signals', noDrop: D.models.was === false ? ' Salary drops are not here this week: last week\u2019s salaries were not saved.' : '', mdb: sized(tabs(MT, mt, (t) => set({ mt: t })), 30), mdi: thumb(MT, mt, 30), toNine: go1('more', { tab: 'Builds' }), toGl: go1('more', { tab: 'Glossary' }),
    isBill: isB || isMap, isTable: isT && tl.length > 0, stk: isS ? stacks() : [], pairs: isS ? pairs() : [], isMap, H: isM || (NONE && !isT) ? 0 : Math.max(200, Math.round(y)), empty: NONE, heads,
    rows, more,
    mp: {
      w: MPW, h: MPH, zy: my(0).toFixed(1), xt: NO ? [3, 4, 5, 6, 7, 8, 9].map((o) => ({ x: ms(o * 1000).toFixed(0), t: `$${o}k` })) : [0, 2, 5, 10, 25, 50, 85].map((o) => ({ x: mx(o).toFixed(0), t: o + '%' })),
      yt: [-5, -4, -3, -2, -1, 1, 2, 3, 4, 5].map((n) => n * step).filter((v) => v < yh && v > yl && my(v) > 34 && my(v) < MPH - 66).map((v) => ({ y: my(v).toFixed(0), t: sg(v).replace('.0', '') })),
      lt: NO ? 'Salary, until ownership is out' : (ownT === 'GPP own' ? 'GPP' : 'Cash') + ' ownership, spread out at the low end',
      c: NO ? ['Worth more, expensive', 'Worth less, expensive', 'Worth more, cheap'] : ['Worth more, popular', 'Worth less, popular', 'Worth more, hardly owned'], vt: flex ? 'Flex value' : 'Value'
    },
    isP: !!dw,
    t1: S.tab === 'Why', t2: S.tab === 'Numbers', t3: S.tab === 'Weeks', t4: S.tab === 'Model',
    ptabs: sized(tabs(PT, S.tab, (t) => set({ tab: t })), 42), pti: thumb(PT, S.tab, 42), num: dw ? [...numbers(BY[SL]), ...propRows(BY[SL])] : [],
    wk: dw && S.tab === 'Weeks' ? weeks(BY[SL]) : [], wkN: dw && detail(BY[SL]).wk.length > 0, wkE: dw && !detail(BY[SL]).wk.length, wkT: dw && (BY[SL].p === 'DST' ? 'Week-by-week usage is for players, not defenses. Numbers has what this defense allows.' : 'No week-by-week usage in the tool: he has not played this season, or is new to it.'),
    md: dw ? model(BY[SL]) : { l: [], tg: [] }, isGm: !!GP, gp: GP ? game(GP) : {}, p: dw || {}, pa: (S.quick ? 'dq' : 'dr') + S.an % 2, isN: isOut,
    synced: shell.week.synced ? 'Synced ' + shell.week.synced + '.' : '', mapOn: isMap && !NONE, noDock: isMap && !NONE,
    low: LOW.sort((a, b) => V(b) - V(a)).slice(0, 14).map(
      (x) => ({
        ...tog(x), sn: sn(x), p: x.p, s: k1(x.s), c: x.c.toFixed(1), v: sg(V(x)), o: pc(own0(x)), fg: mark(x) ? 'var(--ink)' : 'var(--nm)',
        go: openAt('Map', x)
      })
    ),
    tcols: COLS.map(
      ([t], j) => ({
        t: t + (j === sc ? (S.desc ? ' \u2193' : ' \u2191') : ''), as: j === sc ? (S.desc ? 'descending' : 'ascending') : 'none',
        al: j ? 'right' : 'left', c: j === sc ? 'var(--ink)' : 'var(--dim)', fw: j === sc ? 650 : 450,
        go: () => set(j === sc ? { desc: !S.desc } : { sort: j, desc: j > 0 })
      })
    ),
    grid,
    trows: tl.slice(0, S.rows).map((x) => {
      const o = S.sel === key(x), yy = chip(x);
      return {
        ...tog(x), n: x.n, ps: x.p + ' ' + x.t, q: x.q, qc: qcol(x.q), c: hue(x), y: yy, id: 'r-' + key(x), fg: mark(x) ? 'var(--ink)' : 'var(--nm)',
        go: openAt('Table', x), exp: o, tw: o ? tint(x.t, 0.42) : 'transparent',
        v: COLS.slice(1).map((cc, j) => ({ t: cc[2](x), w: j + 1 === sc ? 650 : 400, c: j + 1 === sc ? 'var(--ink)' : 'var(--dim)' }))
      };
    }),
    tmore: tl.length > S.rows ? 'Show all ' + tl.length : S.rows > 50 && tl.length > 50 ? 'Show the first 50' : '', tgo: () => { const less = S.rows > 50; set({ rows: less ? 50 : 999 }); if (less) window.scrollTo(0, 0); },
    ...(isOut ? whoIsOut(openG) : {}),
    lines: GK.map(
      (z) => ({
        ca: tcol(G[z].a), ch: tcol(G[z].h), t: G[z].a + ' at ' + G[z].h, ia: one(G[z].ia), ih: one(G[z].ih), wa: cl(G[z].ia / 32) * 100,
        wh: cl(G[z].ih / 32) * 100, ou: one(G[z].ou), go: openG(z)
      })
    ),
    chalk: TOP.map((x) => ({ ...tog(x), sn: sn(x), p: x.p, w: own(x), nc: inIt(x) ? 'var(--ink)' : 'var(--dim)', c: inIt(x) ? hue(x) : 'transparent', ed: 'inset 0 0 0 1.5px ' + hue(x), al: `Open ${x.n}, ${inIt(x) ? 'in' : 'not in'} your ${S.field === 'GPP' ? '' : 'cash '}pool`, go: openAt('Foot', x) })),
    chN: `${TOP.filter(inIt).length} of ${TOP.length} in your ${S.field === 'GPP' ? '' : 'cash '}pool`, chK: `Solid is in your ${S.field === 'GPP' ? '' : 'cash '}pool, outline is not.`,
    hasChalk: ALL.some((x) => own(x) > 0), chT: S.field === 'GPP' ? 'Most owned in GPPs' : 'Most owned in cash',
    };
  }
}

// -- who is out: his own players first, then each team's news and everyone else who matters with a status
const ALSO = { OUT: 'Also out', D: 'Also doubtful', Q: 'Also questionable', IR: 'On injured reserve' };
const surname = (n) => n.replace(/ (Jr\.|Sr\.|II|III|IV|V)$/, '').split(' ').pop();
const POOLED = { C: 'in your cash pool', G: 'in your GPP pool' };
// one team's news, then any other regular of theirs with a status
function teamOut(t) {
  const said = D.news[t] || [], text = said.join(' ');
  // a regular the news does not name: priced or projected like one
  const rest = shell.week.players.filter((p) => ALSO[p.status] && p.team === t && !text.includes(surname(p.name)) && ((p.points || 0) >= 5 || p.salary >= (p.pos === 'QB' ? 5000 : 4000)));
  const also = Object.entries(ALSO).map(([code, word]) => [word, rest.filter((p) => p.status === code)]).filter(([, l]) => l.length)
    .map(([word, l]) => ({ t: `${word}: ${l.map((p) => `${surname(p.name)} (${p.pos})`).join(', ')}`, c: 'var(--dim)' }));
  return [...said.map((s) => ({ t: s, c: newsTone(s) })), ...also];
}
function whoIsOut(openG) {
  const all = shell.week.players.filter((p) => ALSO[p.status]), worst = (p) => ['OUT', 'IR', 'D', 'Q', ''].indexOf(STATUS[p.status] ? p.status : '');
  const sat = shell.week.players.filter((p) => p.missed && !ALSO[p.status]);
  const built = (p) => (((shell.week.lock || {}).lineups || []).filter((l) => l.k.includes(String(p.id))).map((l) => l.t));
  const mine = [...all, ...sat].filter((p) => markOf({ id: p.id }) || built(p).length).sort((a, b) => worst(a) - worst(b) || (b.points || 0) - (a.points || 0));
  const gone = (p) => ['OUT', 'IR', 'D'].includes(p.status);
  const row = (p) => {
    const x = BY['p' + p.id], m = markOf({ id: p.id }), w = x && (D.why[x.id] || { w: [] }).w;
    return { n: p.name, s: STATUS[p.status] || 'Missed practice', col: gone(p) ? 'var(--dn)' : 'var(--mb)', p: `${p.pos} ${p.team}, ${[POOLED[m], built(p).length && 'in ' + (built(p).length > 4 ? built(p).length + ' of your lineups' : built(p).join(', '))].filter(Boolean).join(', ') || 'not in your pool'}`, c: upper(((w || []).find((z) => z[1] !== STATUS[p.status]) || ['', ''])[1].replace(/^On the injury report.*?: /, '').replace(STATUS[p.status] + ', ', '').split('. Last checked')[0]), go: () => open({ kind: 'player', id: p.id }) };
  };
  const teams = [...new Set([...Object.keys(D.news), ...all.map((p) => p.team)])].sort().map((t) => ({ t, tw: tint(t, 0.3), go: gid(t) ? openG(gid(t)) : () => {}, l: teamOut(t) })).filter((z) => z.l.length);
  const known = shell.week.out.known;
  return { mine: mine.map(row), noMine: !mine.length, teams, noTeams: !teams.length, teamT: known ? 'No team on this slate is missing anyone who matters.' : 'Team news needs a sync first.', pnote: shell.week.out.practice, outAll: () => open({ kind: 'hurt' }), outN: sat.length ? `Everyone with a status or a missed practice, ${all.length + sat.length}` : `Everyone with a status, ${all.length}` };
}

// -- his pool. A press shows at once, then goes to the sheet; the sheet's answer always wins
// `added`: who Add all put there, once the sheet has said so: Take those back out can never touch a choice of his own.
// `adding`, `undo`: the same players on their way in and out
const pool = { want: {}, way: {}, sending: null, no: 0, adding: {}, undo: {} };
// kept for every tab of this browser and read fresh each time: a press in one tab takes him off it in all of them.
// Each is [what Add all made him, when]
const added = {
  mem: {},
  at: () => pressKey() + '-all',
  read() { try { return JSON.parse(localStorage.getItem(this.at())) || {}; } catch (e) { return this.mem; } },
  edit(fn) {
    const all = this.read(); fn(all); this.mem = all;
    try { if (Object.keys(all).length) localStorage.setItem(this.at(), JSON.stringify(all)); else localStorage.removeItem(this.at()); } catch (e) { /* private window: it lives as long as the page */ }
  },
};
const markOf = (x) => { const k = 'p' + x.id; return k in pool.want ? pool.want[k] : ((BY[k] || {}).m || ''); };

// the stacks he added whole, each with who was in his GPP pool before it: kept in this browser, so a reload does not change
// what Take out does
const stacked = {
  at: () => `dfs-stacks-${shell.week.season}-${shell.week.week}-${shell.week.slate}`,
  read() { try { return JSON.parse(localStorage.getItem(this.at())) || {}; } catch (e) { return {}; } },
  keep(all) { try { localStorage.setItem(this.at(), JSON.stringify(all)); } catch (e) { /* private window */ } },
};

// presses the sheet has not answered yet, kept in this tab for half a minute so a reload in those seconds loses none:
// [who, what he wants, what the page had, what was on its way to the sheet, what was on its way a reload before that]
const pressKey = () => `dfs-pool-${shell.week.season}-${shell.week.week}-${shell.week.slate}`;
function savePresses() {
  const way = new Map(pool.sending || []), left = Object.entries(pool.want).filter(([k, m]) => BY[k] && (way.has(k) || m !== BY[k].m)).map(([k, m]) => [k, m, BY[k].m, way.has(k) ? way.get(k) : null, k in pool.way ? pool.way[k] : null]);
  try { if (left.length) sessionStorage.setItem(pressKey(), JSON.stringify({ at: Date.now(), left })); else sessionStorage.removeItem(pressKey()); } catch (e) { /* private window: they live as long as the page */ }
}
function resumePresses() {
  let kept = null;
  try { kept = JSON.parse(sessionStorage.getItem(pressKey())); sessionStorage.removeItem(pressKey()); } catch (e) { /* unreadable: nothing to send */ }
  if (!kept || Date.now() - kept.at > 3e4) return;
  for (const [k, m, had, way, first] of kept.left) {
    if (!BY[k] || ![had, way, first].includes(BY[k].m)) continue; // the sheet holds something else: he changed it there
    pool.want[k] = m;
    // the one on its way lands before this one is read, whatever the page reads now
    if (way !== null) pool.way[k] = way;
  }
  sendPool();
}
// the browser drops the press on its way as the page goes, which is not the sheet refusing it
let leaving = false;
addEventListener('beforeunload', () => { savePresses(); leaving = true; setTimeout(() => { leaving = false; if (pool.cut) { pool.cut = false; pool.sending = null; sendPool(); } }, 3000); });

// the page, and the suggestions when they are open: both show his pool
function drawPool() { if (shell.panel && ['start', 'compare'].includes(shell.panel.kind)) drawPanel(); else board.setState({}); }

function setPool(pairs, whole = false) {
  for (const [x, m] of pairs) {
    const k = key(x), had = added.read()[k];
    if (had) added.edit((all) => { delete all[k]; });
    pool.want[k] = m; delete pool.adding[k]; delete pool.undo[k];
    if (whole && m) pool.adding[k] = m;
    else if (whole && had) pool.undo[k] = had;
  }
  savePresses();
  sendPool();
  drawPool(); // after: it says Saving
}

async function sendPool() {
  if (pool.sending) return;
  const sent = Object.entries(pool.want).filter(([k, m]) => BY[k] && (k in pool.way || m !== BY[k].m));
  for (const k of Object.keys(pool.want)) if (!sent.some(([s]) => s === k)) delete pool.want[k];
  if (!sent.length) { drawPool(); return; }
  pool.sending = sent;
  savePresses();
  try {
    const r = await post('/api/pool', { each: true, changes: sent.map(([k, m]) => ({ id: BY[k].id, value: TILE[m], was: TILE[k in pool.way ? pool.way[k] : BY[k].m] })) });
    const other = [];
    for (const [k, m] of sent) {
      const x = BY[k], said = (r.results || {})[x.id] || { status: 'missing', value: '' };
      delete pool.way[k];
      // not `ok`: the sheet already had him, or would not take him
      if (said.status === 'ok' && pool.adding[k] === m) added.edit((all) => { all[k] = [m, Date.now()]; });
      if (pool.want[k] === m || said.status !== 'ok') { delete pool.adding[k]; delete pool.undo[k]; }
      keepPool(x, MARK[said.value] || '');
      if (pool.want[k] === m || said.status !== 'ok') delete pool.want[k];
      if (said.status === 'conflict' && MARK[said.value] !== m) other.push(`${x.n} is ${said.value ? POOLED[MARK[said.value]] : 'out of your pool'} on your sheet, changed there since this page read it. Press again to change it`);
      if (said.status === 'missing') other.push(`${x.n} is not on your sheet. Sync, then try again`);
    }
    if (other.length) toast(other.join('. ') + '.');
  } catch (e) {
    if (leaving) { pool.cut = true; return; }
    for (const [k] of sent) {
      delete pool.way[k]; delete pool.adding[k];
      if (pool.undo[k]) { added.edit((all) => { all[k] = pool.undo[k]; }); delete pool.undo[k]; } // still there, so still his to take back
    }
    for (const [k, m] of sent) if (pool.want[k] === m) delete pool.want[k];
    toast(e.lost ? 'Not saved: the page lost its server. Run dfs week serve again.' : 'Not saved. ' + e.message.replace(/\.?$/, '.'));
  }
  pool.sending = null; pool.no++;
  savePresses();
  sendPool(); // whatever he pressed while that was on its way
}

function keepPool(x, m) {
  x.m = m;
  const p = byId(x.id);
  if (p) p.pool = TILE[m];
  board.mc = {}; // the replay's copies carry the mark too
  if (m && !x.k) { x.k = 1; if (!KEYS.includes(key(x))) KEYS.push(key(x)); }
}

// -- drawing: the templates are mounted once and filled again on every change
const board = new Board(), filled = {};
const panelBox = h('div', { cls: 'card-in' });
function fill(id, box, values) {
  if (!filled[id]) filled[id] = mount('t-' + id, box);
  filled[id](values);
}

function draw() {
  if (!D || !shell.week) return;
  const at = shell.panel;
  board.state.sel = !at ? '' : at.kind === 'player' ? 'p' + at.id : at.kind === 'game' ? 'g:' + at.id : at.kind === 'out' ? 'news' : '';
  const shown = shell.view === 'build', inside = drawable(at);
  const onLock = shell.view === 'lock' && !!ofLock();
  $('sub').hidden = !shown;
  if (onLock) fill('lock', lockBox, lockValues());
  if (shell.view === 'close' || shell.view === 'more') drawSeason();
  if (!shown && !inside) return;
  const from = -buildBox.getBoundingClientRect().top;
  board.win = [from - 200, from + innerHeight + 200]; // the board's own rows are measured from its top
  const v = board.values();
  if (shown) { pause(); fill('top', $('sub'), v); fill('build', buildBox, v); travel(v); }
  if (inside) fill('panel', panelBox, v);
}
const buildBox = h('div', { id: 'build' });
const plainPlayer = PANELS.player; // anyone the charts do not have: no projection, or gone since the last sync
const drawable = (at) => !!at && (at.kind === 'out' || (at.kind === 'player' ? !!BY['p' + at.id] : at.kind === 'game' && !!G[at.id]));
PANELS.out = () => panelBox;
PANELS.player = (at) => (drawable(at) ? panelBox : plainPlayer(at));
PANELS.game = (at) => (drawable(at) ? panelBox : h('div', { cls: 'sheet' }, h('h2', null, 'Not on this slate'), h('p', null, 'The last sync no longer has this game. The Games view lists the ones it does.')));
window.addEventListener('resize', () => board.setState({ iw: document.documentElement.clientWidth }));
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && board.state.menu) { e.stopImmediatePropagation(); board.setState({ menu: '' }); return; }
  const by = e.key === 'ArrowDown' ? 1 : e.key === 'ArrowUp' ? -1 : 0;
  // only along the list he can see
  if (by && shell.view === 'build' && !(shell.back && ['team', 'start'].includes(shell.back.kind)) && shell.panel && shell.panel.kind === 'player' && !/^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) && board.walk(by)) e.preventDefault();
}, true);
document.addEventListener('click', (e) => { if (board.state.menu && !e.target.closest('.pop,[aria-expanded=true]')) board.setState({ menu: '' }); });
