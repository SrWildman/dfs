"""Part C, C1: joins a free external source (Sleeper, FantasyPros, nflverse
snap counts -- none of which carry a DraftKings player ID) onto DK's own
`Id`, by `(normalized name, team, position)`. One matching function, used
by every source, so a join fix in one place fixes it everywhere.

DSTs match by team only (DK names them by nickname, "Texans"; every free
source names them by team code or full name) -- callers pass `is_dst=True`
for the DST slice of a source's data and this module ignores name/position
entirely for that slice, matching purely on the normalized team code.

`data/raw/`-style local caching is source-specific (see sources/sleeper_
projections.py etc.), not this module's job -- this module is pure and
offline-testable, like derived.py.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import pandas as pd

from dfs.log import get_logger
from dfs.paths import REPO_ROOT

log = get_logger("player_join")

# Committed, hand-maintained residue file for the join misses normalization
# and team/position matching can't fix: apostrophes a source drops, a
# nickname a source uses instead of a legal name, a mid-season trade where
# DK's own Team hasn't caught up yet. Lives outside `data/` (gitignored
# wholesale -- see .gitignore) because this one, unlike everything under
# `data/`, is source code: hand-edited, reviewed, and meant to survive
# `data/`'s own churn. Holds no secrets -- just (DK Id, source, alias
# name) triples.
PLAYER_ALIASES_FILE = REPO_ROOT / "src" / "dfs" / "player_aliases.csv"

_SUFFIXES = {"JR", "SR", "II", "III", "IV", "V"}
# Matches nflverse's own team-code drift already handled at
# sources/nflverse_games.py's NFLVERSE_TO_DK_TEAM -- kept as a SEPARATE
# constant (not imported from there) because it's addressing the same
# real-world fact (nflverse calls the Rams "LA") for a different pair of
# columns, and because nflverse's own `teams.csv` `draft_kings` column
# turned out NOT to be a clean drop-in replacement (see this module's
# `load_team_crosswalk` docstring) -- so there's deliberately no shared
# import to accidentally couple the two if one changes for its own reason.
TEAM_ALIASES = {"LA": "LAR", "JAC": "JAX", "WSH": "WAS", "GBP": "GB", "KAN": "KC", "NWE": "NE", "NOR": "NO"}


def normalize_name(name: object) -> str:
    """casefold, strip punctuation and diacritics, drop suffix tokens
    (Jr/Sr/II/III/IV/V) -- "Michael Pittman Jr." and "Odell Beckham Jr"
    both normalize to a name with no trailing suffix, "gabe davis" and
    "gabriel davis" still don't match (this function doesn't guess
    nicknames; that's what the alias file is for)."""
    if not isinstance(name, str) or not name.strip():
        return ""
    return _normalized(name)


@lru_cache(maxsize=65536)
def _normalized(name: str) -> str:
    """`normalize_name`'s work, once per spelling: a close normalizes the same few thousand player names about
    8 million times (every slot of every lineup in the standings)."""
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    text = text.casefold()
    text = re.sub(r"[^\w\s]", "", text)
    tokens = [t for t in text.split() if t.upper() not in _SUFFIXES]
    return " ".join(tokens)


def adopt_dk_spelling(names: pd.Series, ids: pd.Series, salaries: pd.DataFrame | None) -> pd.Series:
    """`names` with DraftKings' own spelling wherever the row's DK `Id` is in `salaries` (the raw
    draftkings.csv: `ID`, `Name`) and the two spellings are the same player by `normalize_name` -- "Joe
    Milton" becomes "Joe Milton III", "Oronde Gadsden" "Oronde Gadsden II". Plan N: the sheet's
    exact-name lookups (PlayerPoolRaw into TFFBOptoRaw, Player Pool into EdgeRaw) are keyed on what a person
    types or picks from DK's list, so a source's own suffix-less spelling read #N/A. A name that differs in
    more than punctuation or a suffix is left alone, never guessed."""
    if salaries is None or salaries.empty or "ID" not in salaries or "Name" not in salaries:
        return names
    dk_ids = pd.to_numeric(salaries["ID"], errors="coerce")
    dk = dict(zip(dk_ids, salaries["Name"].astype(str).str.strip(), strict=True))
    keys = pd.to_numeric(ids, errors="coerce")
    out = names.copy()
    for index, (name, key) in enumerate(zip(names, keys, strict=True)):
        theirs = dk.get(key)
        same_player = isinstance(name, str) and normalize_name(theirs) == normalize_name(name)
        if theirs and theirs != name and same_player:
            out.iloc[index] = theirs
    return out


def normalize_team(team: object) -> str:
    """Uppercased team code, with the handful of confirmed source-side
    drifts in `TEAM_ALIASES` rewritten to DK's own code. Add to that dict
    only once a real drift is confirmed against a real pull -- don't guess
    ahead of what's actually been seen (same discipline nflverse_games.py's
    own crosswalk uses)."""
    if not isinstance(team, str) or not team.strip():
        return ""
    code = team.strip().upper()
    return TEAM_ALIASES.get(code, code)


# Sleeper and nflverse call a fullback "FB" and (nflverse) some backs "HB";
# DraftKings calls all of them "RB". Round 5 item 6: without this, Kyle
# Juszczyk, Hunter Luepke, Alec Ingold, Samaje Perine and Chase Brown never
# joined. `DB` (Sleeper's label for the two-way Travis Hunter) is deliberately
# NOT here -- see CONTRIBUTING.md's Round 5 item 6 entry.
POSITION_ALIASES = {"FB": "RB", "HB": "RB"}


def normalize_position(position: object) -> str:
    code = str(position).strip().upper()
    return POSITION_ALIASES.get(code, code)


def join_key(name: object, team: object, position: object) -> str:
    """The (normalized name, team, position) tuple as a single string key --
    never name alone (same-name players exist across teams/positions)."""
    return f"{normalize_name(name)}|{normalize_team(team)}|{normalize_position(position)}"


def _last_name_key(name: object, team: object, position: object) -> str:
    """Nickname-fallback key: last name + team + position. `normalize_name`
    already dropped Jr/III, so "Kenneth Walker III" -> last token "walker"."""
    tokens = normalize_name(name).split()
    last = tokens[-1] if tokens else ""
    return f"{last}|{normalize_team(team)}|{normalize_position(position)}"


FIRST_NAME_MIN_COMMON = 3


def first_names_compatible(a: object, b: object) -> bool:
    """Could these be one person's first names? Equal, one a prefix of the other (`josh`/`joshua`), or sharing
    their first `FIRST_NAME_MIN_COMMON` letters (`gabe`/`gabriel`, `kenny`/`kenneth`). `mike`/`mark` are not.
    The nickname fallback below requires this on top of last name + team + position."""
    first_a, first_b = (normalize_name(x).split()[:1] for x in (a, b))
    if not first_a or not first_b:
        return False
    fa, fb = first_a[0], first_b[0]
    if fa == fb or fa.startswith(fb) or fb.startswith(fa):
        return True
    return len(fa) >= FIRST_NAME_MIN_COMMON and fa[:FIRST_NAME_MIN_COMMON] == fb[:FIRST_NAME_MIN_COMMON]


def dst_join_key(team: object) -> str:
    """DSTs match by team only -- DK's own DST `Name` is a nickname
    ("Texans"), not the source's team code/full name, so there is no
    normalized-name field in common to match on."""
    return f"DST|{normalize_team(team)}"


@dataclass
class PlayerAlias:
    """One override row: "this source's name for this DK player is `alias_name`".

    The DK player is named by `dk_id` OR by `dk_name`. DK's `ID` column is the
    per-slate draftable id and changes every week (Hollywood Brown was
    43727757 in Week 1, 44758767 in Week 9), so an id row works for one slate
    only. A `dk_name` row (DK's own spelling, matched after `normalize_name`)
    keeps working every week; use it for anything meant to last."""

    dk_id: str
    source: str
    alias_name: str
    dk_name: str = ""


def load_player_aliases(path: Path | None = None) -> list[PlayerAlias]:
    """The hand-maintained override file, or an empty list if it doesn't
    exist yet (a fresh checkout before anyone's needed an override) --
    never an error; this file starts empty and grows only as real misses
    turn up."""
    path = path or PLAYER_ALIASES_FILE
    if not path.exists():
        return []
    df = pd.read_csv(path, dtype=str).fillna("")
    return [
        PlayerAlias(row["dk_id"], row["source"], row["alias_name"], row.get("dk_name", ""))
        for _, row in df.iterrows()
    ]


@dataclass
class JoinResult:
    matched: (
        pd.DataFrame
    )  # dk_frame's own rows/columns, plus every source_frame column, for matched players only
    pool_total: int
    pool_matched: int
    unmatched_pool_names: list[str] = field(default_factory=list)
    # {position: (matched, pool_total)} -- C1's own required "per source,
    # per position" breakdown, over the same rosterable-pool population.
    by_position: dict[str, tuple[int, int]] = field(default_factory=dict)


def join_source_to_dk(
    dk_frame: pd.DataFrame,
    source_frame: pd.DataFrame,
    *,
    source_name_col: str,
    source_team_col: str,
    source_position_col: str,
    source: str,
    dk_id_col: str = "Id",
    dk_name_col: str = "Name",
    dk_team_col: str = "Team",
    dk_position_col: str = "Position",
    pool_mask: pd.Series | None = None,
    expect_dst: bool = True,
) -> JoinResult:
    """Match every `source_frame` row to a DK player Id in `dk_frame`.

    Primary match: `(normalized name, team, position)`, DSTs by team alone
    (`dk_position_col == "DST"`). Residue goes through `PLAYER_ALIASES_FILE`
    next, keyed by DK Id: an alias row says "this source's normalized name
    for this DK Id is `alias_name`", so a row that still doesn't match by
    key gets one more chance via the alias's own normalized name.

    `pool_mask` (aligned to `dk_frame`'s index) restricts what counts
    toward `pool_matched`/`pool_total`/`unmatched_pool_names`/`by_position`
    to the rosterable pool (`VAL_ADJ_ROSTERABLE_TOP_N`) -- per C1, a missed
    third-string TE is noise, a missed starter is a bug. When omitted,
    every `dk_frame` row counts.

    Third and last chance (Round 5 item 6): a nickname fallback -- `Josh`
    vs `Joshua`, `Kenny` vs `Kenneth`. An unmatched DK player matches a source
    row by LAST NAME + TEAM + POSITION only when exactly one unmatched DK
    player and exactly one unclaimed source row share that key on the slate
    AND their first names are compatible (`first_names_compatible`: a last
    name alone never matches). Every match is logged at INFO, and a candidate
    refused for its first name is logged too, so neither a wrong match nor a
    miss is silent.

    `expect_dst=False` for a source that never carries defenses (snap counts):
    DSTs are left out of the pool counts and the unmatched report rather than
    listing all 32 as misses.

    Never fails silently: an unmatched ROSTERABLE player is named in
    `unmatched_pool_names`, meant to be printed and/or written to a file
    by the caller on every sync (see C1's own "never fail silently" rule)."""
    dk = dk_frame.copy()
    is_dst = dk[dk_position_col].astype(str).str.upper() == "DST"
    dk["_join_key"] = [
        dst_join_key(t) if dst else join_key(n, t, p)
        for dst, n, t, p in zip(is_dst, dk[dk_name_col], dk[dk_team_col], dk[dk_position_col], strict=True)
    ]

    src = source_frame.copy()
    src_is_dst = src[source_position_col].astype(str).str.upper() == "DST"
    src["_join_key"] = [
        dst_join_key(t) if dst else join_key(n, t, p)
        for dst, n, t, p in zip(
            src_is_dst, src[source_name_col], src[source_team_col], src[source_position_col], strict=True
        )
    ]

    # A source listing the same player twice (a duplicate Sleeper row, 2026-10-08) would fan the left join out
    # to more rows than DK has and break every positional mask below; keep the first row and say so.
    repeated = src["_join_key"].duplicated()
    if repeated.any():
        log.warning(
            "%s: %d duplicate source row(s) for the same player (kept the first): %s",
            source,
            int(repeated.sum()),
            ", ".join(sorted(set(src.loc[repeated, source_name_col].astype(str)))[:8]),
        )
        src = src[~repeated].reset_index(drop=True)
        src_is_dst = src_is_dst[~repeated.to_numpy()].reset_index(drop=True)

    merged = dk.merge(src, on="_join_key", how="left", suffixes=("", "_src"), indicator=True)
    unmatched_mask = merged["_merge"] == "left_only"

    if unmatched_mask.any():
        aliases = [a for a in load_player_aliases() if a.source == source]
        alias_by_id = {a.dk_id: a.alias_name for a in aliases if a.dk_id}
        alias_by_dk_name = {normalize_name(a.dk_name): a.alias_name for a in aliases if a.dk_name}
        if alias_by_id or alias_by_dk_name:
            src_by_alias_key: dict[str, pd.Series] = {}
            for _, row in src.iterrows():
                src_by_alias_key.setdefault(normalize_name(row[source_name_col]), row)
            for idx in merged.index[unmatched_mask]:
                dk_id = str(merged.at[idx, dk_id_col])
                alias_name = alias_by_id.get(dk_id)
                if alias_name is None:
                    alias_name = alias_by_dk_name.get(normalize_name(merged.at[idx, dk_name_col]))
                if alias_name is None:
                    continue
                src_row = src_by_alias_key.get(normalize_name(alias_name))
                if src_row is None:
                    continue
                for col in src.columns:
                    if col == "_join_key":
                        continue
                    target_col = col if col not in dk.columns else f"{col}_src"
                    merged.at[idx, target_col] = src_row[col]
                merged.at[idx, "_merge"] = "both"

    unmatched_mask = merged["_merge"] == "left_only"
    if unmatched_mask.any():
        claimed = set(merged.loc[merged["_merge"] == "both", "_join_key"])
        unclaimed_src = src[~src["_join_key"].isin(set(dk["_join_key"])) & ~src_is_dst]
        src_by_last: dict[str, list[pd.Series]] = {}
        for _, row in unclaimed_src.iterrows():
            key = _last_name_key(row[source_name_col], row[source_team_col], row[source_position_col])
            src_by_last.setdefault(key, []).append(row)
        dk_by_last: dict[str, list[int]] = {}
        for idx in merged.index[unmatched_mask]:
            if str(merged.at[idx, dk_position_col]).upper() == "DST":
                continue
            key = _last_name_key(
                merged.at[idx, dk_name_col], merged.at[idx, dk_team_col], merged.at[idx, dk_position_col]
            )
            dk_by_last.setdefault(key, []).append(idx)
        for key, dk_idxs in dk_by_last.items():
            candidates = src_by_last.get(key, [])
            if len(dk_idxs) != 1 or len(candidates) != 1 or candidates[0]["_join_key"] in claimed:
                continue
            idx, src_row = dk_idxs[0], candidates[0]
            if not first_names_compatible(merged.at[idx, dk_name_col], src_row[source_name_col]):
                log.info(
                    "%s: nickname fallback REFUSED DK %r -> source %r (same last name + team + position, "
                    "but the first names differ)",
                    source,
                    merged.at[idx, dk_name_col],
                    src_row[source_name_col],
                )
                continue
            for col in src.columns:
                if col == "_join_key":
                    continue
                target_col = col if col not in dk.columns else f"{col}_src"
                merged.at[idx, target_col] = src_row[col]
            merged.at[idx, "_merge"] = "both"
            claimed.add(src_row["_join_key"])
            log.info(
                "%s: nickname fallback matched DK %r -> source %r (last name + team + position + first name)",
                source,
                merged.at[idx, dk_name_col],
                src_row[source_name_col],
            )

    matched_mask = merged["_merge"] == "both"
    merged = merged.drop(columns=["_join_key", "_merge"])

    if pool_mask is not None:
        in_pool = pool_mask.reindex(dk_frame.index, fill_value=False).to_numpy()
    else:
        in_pool = pd.Series(True, index=dk_frame.index).to_numpy()
    if not expect_dst:
        in_pool = in_pool & (dk_frame[dk_position_col].astype(str).str.upper() != "DST").to_numpy()
    matched_arr = matched_mask.to_numpy()

    by_position: dict[str, tuple[int, int]] = {}
    for pos in sorted(dk_frame[dk_position_col].unique()):
        if pos == "DST" and not expect_dst:
            continue
        pos_mask = (dk_frame[dk_position_col] == pos).to_numpy() & in_pool
        by_position[pos] = (int((matched_arr & pos_mask).sum()), int(pos_mask.sum()))

    unmatched_pool_names = dk_frame.loc[(~matched_arr) & in_pool, dk_name_col].tolist()

    return JoinResult(
        matched=merged[matched_arr].reset_index(drop=True),
        pool_total=int(in_pool.sum()),
        pool_matched=int((matched_arr & in_pool).sum()),
        unmatched_pool_names=unmatched_pool_names,
        by_position=by_position,
    )


def match_rate_report(results: dict[str, JoinResult]) -> pd.DataFrame:
    """C1's own required output, as a printable table: match rate per
    source, per position, over the rosterable pool -- one row per (source,
    position), built straight from each `JoinResult.by_position`."""
    rows = [
        {
            "Source": source,
            "Position": pos,
            "Matched": matched,
            "Pool": pool_total,
            "Rate": round(100 * matched / pool_total, 1) if pool_total else 0.0,
        }
        for source, result in results.items()
        for pos, (matched, pool_total) in sorted(result.by_position.items())
    ]
    return pd.DataFrame(rows)
