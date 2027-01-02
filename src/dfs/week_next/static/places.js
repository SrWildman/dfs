// -- where everything is: one list, read by Find and by the top of Glossary. [title, what is there, other words he might type, where].
// Be generous with the words: he types what he remembers, not the title
const CLEAR = { pos: 'All', tier: 0, f: 'everyone', menu: '' }; // a page he asks for shows everyone: the last filters were for the last question
const toList = (mt) => () => { goPlace('#build/Models'); board.setState({ mt, ...CLEAR }); markPlace(); window.scrollTo(0, 0); };
const toPlace = (hash, id = '') => () => {
  goPlace(hash);
  if (hash.startsWith('#build')) board.setState({ ...CLEAR });
  markPlace(); window.scrollTo(0, 0);
  if (id) landOn(id);
};
// a card further down the page: it can take a moment to be drawn, and he may have moved on by then
function landOn(id) {
  let left = 40;
  const stop = () => { left = 0; };
  const look = () => { const el = $(id); if (left-- <= 0) return; if (el && el.offsetHeight) el.scrollIntoView({ block: 'start' }); else setTimeout(look, 100); };
  // from the next moment on: the Enter that brought him here is not him moving on
  setTimeout(() => { for (const on of ['wheel', 'keydown', 'pointerdown']) window.addEventListener(on, stop, { once: true, passive: true }); look(); }, 0);
}
const toTable = (cs) => () => { goPlace('#build/Table'); board.setState({ cs, sort: 2, desc: true, ...CLEAR }); markPlace(); window.scrollTo(0, 0); };
const toPanel = (kind) => () => open({ kind });
// a list with the page's own filters set for him; a price he asked for that the menu does not have is added to it
const toSlate = ({ view = 'Value', pos = 'All', price = null, f = 'everyone', by = 'ownership', field = null }) => () => {
  if (price && !RNG.some(([t]) => t === price[0])) RNG.splice(6, 1, price); // the one price he typed, after the page's own six
  goPlace('#build' + (view === 'Value' ? '' : '/' + view));
  board.setState({ pos, tier: price ? RNG.findIndex(([t]) => t === price[0]) : 0, f, by, ord: 'best first', menu: '', ...(field ? { field } : {}) });
  markPlace(); window.scrollTo(0, 0);
};
const PLACES = [
  ['The tool\u2019s own picks', [
    ['Cash core', 'Who is in most of the best cash lineups, and the spots still open', 'model models custom core plays picks double up safe lineup optimal open spots', toList('Cash')],
    ['Cash plays and who to skip', 'The plays model\u2019s calls for cash, and the chalk', 'model models avoid stay away fade calls core recommendations suggestions', toList('Cash')],
    ['GPP targets, under-owned, over-owned', 'The plays model\u2019s calls for GPPs', 'model models leverage fade upside calls tournament tourney contrarian underowned overowned low owned picks plays sleepers', toList('GPPs')],
    ['Signals', 'Usage changes, injury help, price drops, projections likely off', 'model models flags tags proj usage injury salary dropped price drop watch trending tips custom', toList('Signals')],
    ['Suggested starting pool', 'Players the tool would add to your pool', 'favorites likes best plays add all recommended suggestions who should play', toPanel('start')],
    ['Likely lineups and your rules', 'The lineup the field will have, and everything you told the builder', 'builds builder build optimal optimizer default rules exposure always never use lock ban adjust settings max maximum', toPlace('#more/Builds')]]],
  ['Players', [
    ['Value', 'Points above what his salary buys', 'price salary best cheap bang buck home main slate players build pool projections', toPlace('#build')],
    ['Value against ownership', 'Everyone on one chart', 'map leverage chart graph scatter dots plot contrarian', toPlace('#build/Map')],
    ['Ownership', 'Cash or GPP, most owned first', 'chalk popular owned field percent projected cash gpp most highest', toPlace('#build/Ownership')],
    ['Chalk you don\u2019t have', 'Popular in cash and not in your cash pool', 'missing chalk not in my pool most owned popular gaps cash', toSlate({ view: 'Ownership', f: 'chalk not in my cash pool', field: 'cash' })],
    ['Who moved in the last sync', 'Projections up or down a point or more', 'movers changes changed risers fallers new different update since yesterday', toSlate({ f: 'who moved in the last sync' })],
    ['Workload', 'Carries and targets, by position', 'usage touches opportunity volume carries targets snaps', toPlace('#build/Workload')],
    ['FLEX', 'Running backs, receivers and tight ends against each other', 'flex compare positions together', toSlate({ pos: 'FLEX' })],
    ['Every number, in a table', 'Sort any column', 'sheet spreadsheet edge raw finder columns sort data stats boom bust rate floor ceiling list everything red zone redzone air yards depth chart', toPlace('#build/Table')],
    ['Our projection against the sources', 'TFFB, FantasyPros, ESPN, Sleeper and props side by side', 'projections calpts espn sleeper tffb compare comparison difference disagree sources model props prop player', toTable('projection')],
    ['Who is out', 'Injuries by team, and who it helps', 'injury injuries injured hurt news questionable doubtful inactive inactives status report practice ruled players player pool', toPanel('out')]]],
  ['Games and teams', [
    ['Games', 'Totals, spreads, pace scores, weather and news', 'game lines odds vegas betting total totals over under spread weather wind rain dome gps pace shootout matchup matchups schedule news slate highest', toPlace('#build/Games')],
    ['Stacks', 'Which ones win, and who goes with each quarterback', 'stacking bring back correlation pair pairs qb game gpp', toPlace('#build/Stacks')],
    ['Team usage', 'Who gets the ball, week by week', 'targets carries snaps share shares touches team red zone redzone looks', toPlace('#more/Usage')]]],
  ['Sunday', [
    ['Lock and your lineups', 'What to fix, swaps and late games', 'late swap swaps inactives pivots exposure entries todo to-do checklist before kickoff sunday games options', toPlace('#lock')]]],
  ['Results and money', [
    ['How last week went', 'Every contest against its cash line, and why', 'close closed results result recap review score scores last previous week won lost postmortem field cash line cutline needed', toPlace('#close')],
    ['Color Wars', 'The week\u2019s scores and the season standings', 'colour colors war red orange blue green black white purple jersey fun', toPlace('#close', 'color-wars')],
    ['Which contests pay you', 'Return by contest type, head-to-heads, and how the winners build', 'contest rake roi h2h head to head winning winners lineups gpp plan enter best hundo hundos double ups', toPlace('#more/Contests')],
    ['Bankroll', 'Balance by week and where it came from', 'money budget balance profit loss bank cash deposits bets betting season winnings up down ahead', toPlace('#more/Bankroll')],
    ['Season-long leagues', 'Playoff odds, pickups and trades', 'sleeper league trades trade playoffs odds fantasy redraft waivers waiver wire pickups', toPlace('#more/Leagues')]]],
  ['How it works', [
    ['What each number means', 'And whether it has been proven', 'glossary help meaning define definition explain boom bust wopr epa leverage signals record proven trust', toPlace('#more/Glossary', 'number-words')],
    ['Where the data came from', 'Each source and when it last synced', 'sources source when sync synced updated fresh stale old failed broken health error work', toPlace('#more/Sources')],
    ['Sync', 'The command that reads everything again, ready to run', 'refresh update reload pull latest data fresh', () => open({ kind: 'run', command: 'dfs sync' })],
    ['Commands', 'Everything you can run', 'run command sync build close start week record actions buttons terminal', toPlace('#more/Run')]]],
];
const SPOTS = PLACES.flatMap(([, l]) => l).map(([title, what, more, go]) => ({ title, what, go, names: plain(title).split(' ').filter((w) => !FILLER.has(w)), more: plain(more).split(' ') }));
// the pages that fit what he typed, best first
const places = (typed) => SPOTS.map((z) => ({ ...z, fit: rate(firm(typed), z.names, z.more) })).filter((z) => z.fit >= 0.5).sort((a, b) => b.fit - a.fit || a.names.length - b.names.length);
