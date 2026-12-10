"""Bankroll health for the Week page (Plan K item 1): the curve by week, weekly spend against the bankroll,
and the stake guide from `stakes.py`'s own rules.

**Where the numbers come from.** The Season tab (one row a week: Cash / GPP / Betting / Other net and risked,
the Ending Bankroll; columns found by their header names) and the Bankroll tab's top block (Starting Bankroll,
Weekly Budget, Weekly Cost, Budget, Deposited, % Budget Remaining; each found by its label, the value in the
cell to its right). The Week page reads no sheet, so the commands that already talk to the live sheet leave
them as an input (`save`, fail-soft): `dfs sync`, `dfs contests plan`, `dfs bankroll stakes` and `dfs week
close`.

**The stake guide.** No new rule. When `[stakes]` holds Sam's own rules (`max_pct_bankroll_per_week`,
`max_entry_fee_pct`), the guide a week is that percentage of the Starting Bankroll ("your rules"), and when
the Weekly Budget is above it the payload carries one plain sentence saying so (`over`), shown once. Without
them the guide IS the Weekly Budget on the Bankroll tab (Sam, 2026-11-06: "We have the weekly budget on the
bankroll tab, we should use that"), shown with its share of the bankroll; `stakes.propose` is not used here.
The week's cash, GPP and betting dollars are the Bankroll tab's STAKES block's (`read_stakes`, saved with the
rest); `stakes.week_money` is the one function that hands them out.

`payload` is pure; `read_sheet` and `save` are the only I/O.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from dfs import slate_chain, stakes

SLATE_ROWS_SPARE = 12  # Season rows read past `last_row`, for the secondary slates' rows

# Season tab headers (sheet_season_view.py builds them; found by name, never by letter)
SEASON_HEADERS = {
    "week": "Week",
    "cash_net": "Cash Net",
    "gpp_net": "GPP Net",
    "betting_net": "Betting Net",
    "other_net": "Other Net",
    "total_net": "Total Net",
    "ending": "Ending Bankroll",
    "cash_risked": "Cash Risked",
    "gpp_risked": "GPP Risked",
    "betting_risked": "Betting Risked",
    "other_risked": "Other Risked",
}
# Bankroll tab labels whose value sits in the next cell to the right
BLOCK_LABELS = (
    "Starting Bankroll",
    "Ending Bankroll",
    "Budget",
    "Deposited",
    "Withdrawn",
    "% Budget Remaining",
    "Weekly Budget",
    "Weekly Cost",
)
BLOCK_SCAN = "A1:L20"  # the area the labels are looked for in (labels, not positions, decide)
# the STAKES block's own plan (`sheet_stakes.build_layout`), by label -> the key saved
STAKES_LABELS = {
    "Weekly budget": "budget",
    "Cash amount": stakes.CASH,
    "GPP amount": stakes.GPP,
    "Betting amount": stakes.BETTING,
}
SERIES = (  # (key, label): the curve's lines, cumulative net by week
    ("dfs", "NFL DFS"),
    ("betting", "Betting"),
    ("other", "Other sports"),
    ("total", "Total"),
)


def number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int | float):
        return None if value != value else float(value)
    text = str(value).replace("$", "").replace(",", "").strip()
    pct = text.endswith("%")
    text = text.rstrip("%").strip()
    neg = text.startswith("(") and text.endswith(")")
    text = text.strip("()")
    try:
        out = float(text)
    except ValueError:
        return None
    out = -out if neg else out
    return out / 100 if pct else out


def season_rows(grid: list[list[Any]]) -> list[dict]:
    """The Season tab's weeks as dicts (`SEASON_HEADERS` keys), from a grid whose first row is the header.
    Only weeks with something in them: a net or an Ending Bankroll."""
    if not grid:
        return []
    header = [str(h).strip() for h in grid[0]]
    at = {key: header.index(name) for key, name in SEASON_HEADERS.items() if name in header}
    if "week" not in at:
        return []
    out = []
    for row in grid[1:]:

        def cell(key: str, row: list = row) -> float | None:
            i = at.get(key)
            return number(row[i]) if i is not None and i < len(row) and row[i] not in ("", None) else None

        i = at["week"]
        parsed = slate_chain.parse_label(row[i]) if i < len(row) else None
        if parsed is None:
            continue
        rec = {key: cell(key) for key in SEASON_HEADERS if key != "week"}
        # A secondary slate's row ("12 Thu", `slate_chain`) is a row of its own, in date order.
        rec["week"], rec["slate"] = parsed
        rec["label"] = slate_chain.season_label(*parsed)
        filled = [rec[k] for k in ("cash_net", "gpp_net", "betting_net", "other_net", "ending")]
        if all(v is None for v in filled):
            continue
        out.append(rec)
    return out


def block_values(grid: list[list[Any]]) -> dict[str, float]:
    """Each `BLOCK_LABELS` label found in the grid, with the number in the cell to its right."""
    out: dict[str, float] = {}
    for row in grid:
        for i, cell in enumerate(row[:-1]):
            label = str(cell).strip()
            if label in BLOCK_LABELS and label not in out:
                value = number(row[i + 1])
                if value is not None:
                    out[label] = value
    return out


def stakes_values(grid: list[list[Any]]) -> dict[str, float]:
    """The STAKES block's plan rows (`STAKES_LABELS`): the budget it was built on, and the dollars it gives
    cash, GPPs and betting. Empty when the tab has no block."""
    out: dict[str, float] = {}
    for row in grid:
        label = str(row[0]).split(" (")[0].strip() if row else ""  # "Weekly budget (B6)"
        key = STAKES_LABELS.get(label)
        value = number(row[1]) if key and len(row) > 1 else None
        if value is not None and key not in out:
            out[key] = value
    return out


@dataclass(frozen=True)
class Guide:
    source: str  # "your rules" | "Weekly Budget" | "none"
    pct_week: float | None  # percent of the bankroll a week
    pct_entry: float | None
    week: float | None  # dollars a week
    entry: float | None
    lines: list[str]  # where the guide came from


RULES, BUDGET, NONE = "your rules", "Weekly Budget", "none"


def stake_guide(cfg: stakes.StakesConfig, bankroll: float | None, budget: float | None) -> Guide:
    """The guide from Sam's `[stakes]` rules when set, else his Weekly Budget on the Bankroll tab."""
    has = bankroll is not None and bankroll > 0
    if cfg.max_pct_bankroll_per_week is not None:
        source, pct_week, pct_entry = RULES, cfg.max_pct_bankroll_per_week, cfg.max_entry_fee_pct
        week = round(bankroll * pct_week / 100, 2) if has else None
        lines = [f"[stakes] in config.toml: at most {pct_week:g}% of the Starting Bankroll a week."]
    elif budget is not None:
        source, pct_entry, week = BUDGET, cfg.max_entry_fee_pct, round(budget, 2)
        pct_week = round(budget / bankroll * 100, 1) if has else None
        lines = ["The Weekly Budget on the Bankroll tab, split the way its STAKES block splits it."]
    else:
        return Guide(
            NONE,
            None,
            None,
            None,
            None,
            ["No Weekly Budget on the Bankroll tab, and no [stakes] rules."],
        )
    entry = round(bankroll * pct_entry / 100, 2) if has and pct_entry is not None else None
    return Guide(source, pct_week, pct_entry, week, entry, lines)


def curve(rows: list[dict]) -> list[dict]:
    """Cumulative net by week for each series, the Ending Bankroll, and the week's spend as a share of the
    bankroll it started with (the previous week's Ending Bankroll; None for the first week)."""
    out = []
    cum = dict.fromkeys(("dfs", "betting", "other", "total"), 0.0)
    prev_end = None
    for r in sorted(rows, key=lambda r: slate_chain.position(r["week"], r.get("slate", "main"))):
        dfs = (r.get("cash_net") or 0.0) + (r.get("gpp_net") or 0.0)
        bet = r.get("betting_net") or 0.0
        other = r.get("other_net") or 0.0
        cum["dfs"] += dfs
        cum["betting"] += bet
        cum["other"] += other
        cum["total"] += dfs + bet + other
        risked = sum(r.get(k) or 0.0 for k in ("cash_risked", "gpp_risked", "betting_risked", "other_risked"))
        out.append(
            {
                "week": r["week"],
                "label": r.get("label", str(r["week"])),
                # where the point sits on the chart: a Thursday slate a little before its week's Sunday
                "x": r["week"]
                + (slate_chain.DAY_ORDER[r.get("slate", "main")] - slate_chain.DAY_ORDER["main"]) / 7,
                "net": {"dfs": dfs, "betting": bet, "other": other, "total": dfs + bet + other},
                "cum": {k: round(v, 2) for k, v in cum.items()},
                "ending": r.get("ending"),
                "risked": round(risked, 2),
                "start": prev_end,
                "spend_share": (risked / prev_end) if prev_end and prev_end > 0 else None,
            }
        )
        if r.get("ending") is not None:
            prev_end = r["ending"]
    return out


def money(value: float | None) -> str:
    return "-" if value is None else (f"-${-value:,.2f}" if value < 0 else f"${value:,.2f}")


def over_sentence(budget: float | None, bankroll: float | None, guide: Guide) -> str:
    """One plain sentence when the Weekly Budget is above Sam's own `[stakes]` rule ("" when it is not, when
    either is unknown, or when the guide is the Weekly Budget itself)."""
    if guide.source != RULES or budget is None or guide.week is None or budget <= guide.week + 1e-9:
        return ""
    times = budget / guide.week if guide.week > 0 else None
    return (
        f"Your Weekly Budget {money(budget)} is above what a {money(bankroll)} bankroll supports under "
        f"your {guide.pct_week:g}%-a-week rule ({money(guide.week)})"
        + (f": {times:.0f} times the guide." if times and times >= 2 else ".")
    )


def payload(
    rows: list[dict],
    block: dict[str, float],
    cfg: stakes.StakesConfig,
    *,
    sheet: str = "",
    stakes_block: dict[str, float] | None = None,
) -> dict:
    """What the Week page shows (pure): the curve, the bankroll block, the guide and the over sentence."""
    bankroll = block.get("Starting Bankroll")
    budget = block.get("Weekly Budget")
    cost = block.get("Weekly Cost")
    guide = stake_guide(cfg, bankroll, budget)
    return {
        "sheet": sheet,
        "curve": curve(rows),
        "block": block,
        "bankroll": bankroll,
        "budget": budget,
        "cost": cost,
        "stakes": stakes_block or {},  # the STAKES block's split (`stakes.week_money` reads it)
        "budget_left": None if budget is None else round(budget - (cost or 0.0), 2),
        "season_left": block.get("% Budget Remaining"),
        "guide": {
            "source": guide.source,
            "pct_week": guide.pct_week,
            "pct_entry": guide.pct_entry,
            "week": guide.week,
            "entry": guide.entry,
            "lines": guide.lines,
        },
        "over": over_sentence(budget, bankroll, guide),
    }


# -- I/O ----------------------------------------------------------------------------------------------------


def read_sheet(client, cfg) -> tuple[list[dict], dict[str, float]]:  # noqa: ANN001 - SheetsClient, Config
    """The Season tab's rows and the Bankroll block's labelled values (read only)."""
    from dfs.sheets import column_letter

    season = cfg.season
    width = column_letter(len(SEASON_HEADERS) + 12)
    # past `last_row`: a secondary slate's row moves the last weeks down (`slate_chain`); rows that are not a
    # slate's ("Year to date", ...) are skipped by their label
    last = season.last_row + SLATE_ROWS_SPARE
    grid = client.read_range_unformatted(season.tab, f"A{season.header_row}:{width}{last}")
    block = client.read_range_unformatted(cfg.bankroll.tab, BLOCK_SCAN)
    return season_rows(grid), block_values(block)


def read_stakes(client, tab: str) -> dict[str, float]:  # noqa: ANN001 - SheetsClient
    """The Bankroll tab's STAKES block's plan rows (read only); empty when they cannot be read."""
    from dfs.sheet_stakes import STAKES_FIRST_COLUMN, STAKES_MAX_ROWS
    from dfs.sheets import column_index, column_letter

    last = column_letter(column_index(STAKES_FIRST_COLUMN) + 1)
    try:
        return stakes_values(
            client.read_range_unformatted(tab, f"{STAKES_FIRST_COLUMN}1:{last}{STAKES_MAX_ROWS}")
        )
    except Exception:  # noqa: BLE001 - the rest of the bankroll still saves
        return {}


def save(client, cfg, *, season: int, week: int) -> bool:  # noqa: ANN001
    """Read the sheet and leave the `bankroll` input for the Week page. Never raises: False when it could
    not."""
    try:
        from dfs import week_inputs

        rows, block = read_sheet(client, cfg)
        title, _ = client.describe()
        body = payload(
            rows, block, cfg.stakes, sheet=title, stakes_block=read_stakes(client, cfg.bankroll.tab)
        )
        return week_inputs.save_input("bankroll", body, season=season, week=week)
    except Exception:  # noqa: BLE001 - a command never fails over the page
        return False


def save_for_config(cfg, *, season: int, week: int) -> bool:  # noqa: ANN001 - Config
    """`save` on config.toml's own sheet (for callers that hold no client). Never raises."""
    try:
        from dfs.sheets import SheetsClient

        return save(SheetsClient(cfg.google_sheets), cfg, season=season, week=week)
    except Exception:  # noqa: BLE001 - a command never fails over the page
        return False
