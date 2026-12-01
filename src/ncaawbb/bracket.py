"""Our projected NCAA tournament field and seeds (there is no free women's consensus).

Clearly our projection, not bracketology:

1. Selection score = the average of a team's Predictive and Resume z-scores
   (whichever it has if only one).
2. Automatic bids: each conference's best team by that score, standing in
   for the conference tournament champion.
3. At-large bids: the best remaining teams by the same score, until the
   field has FIELD_SIZE (68) teams.
4. First Four: the four lowest at-large teams and the four lowest automatic
   qualifiers play in pairs; each pair takes one bracket slot.
5. Seeds: the 64 slots, best first, four per seed line.

Teams still moving up to D1 can't play in the tournament; this ignores that.
"""

from __future__ import annotations

import pandas as pd

FIELD_SIZE = 68
FIRST_FOUR_PAIRS = 2  # pairs of at-large teams, and again of automatic qualifiers
BUBBLE_OUT = 8        # teams listed as first/next four out


def selection_score(table: pd.DataFrame) -> pd.Series:
    return table[["pred_z", "res_z"]].mean(axis=1, skipna=True)


def project(table: pd.DataFrame, teams: pd.DataFrame) -> dict[str, dict]:
    """Composite table + teams.csv -> {team_id: proj block}. Empty if no scores."""
    score = selection_score(table).dropna()
    if score.empty:
        return {}
    conf = teams.set_index("team_id")["conference"].reindex(score.index)
    ranked = score.sort_values(ascending=False)
    autos = [ids.index[0] for _, ids in ranked.groupby(conf.reindex(ranked.index), sort=False)
             if len(ids)]
    autos = sorted(autos, key=lambda t: -score[t])
    n_at_large = max(0, FIELD_SIZE - len(autos))
    pool = [t for t in ranked.index if t not in set(autos)]
    at_large, out = pool[:n_at_large], pool[n_at_large:n_at_large + BUBBLE_OUT]

    ff_at_large = at_large[-2 * FIRST_FOUR_PAIRS:] if len(at_large) >= 2 * FIRST_FOUR_PAIRS else []
    ff_auto = autos[-2 * FIRST_FOUR_PAIRS:] if len(autos) >= 2 * FIRST_FOUR_PAIRS else []
    singles = [t for t in autos + at_large if t not in set(ff_at_large) | set(ff_auto)]
    slots = [([t], score[t]) for t in singles]
    for group in (ff_at_large, ff_auto):
        for i in range(0, len(group), 2):
            pair = group[i:i + 2]
            slots.append((pair, sum(score[t] for t in pair) / len(pair)))
    slots.sort(key=lambda s: -s[1])

    out_blocks: dict[str, dict] = {}
    order = {t: i for i, t in enumerate(sorted(autos + at_large, key=lambda t: -score[t]), 1)}
    for i, (members, _) in enumerate(slots):
        for t in members:
            out_blocks[t] = {
                "seed": min(16, i // 4 + 1),
                "auto": t in autos,
                "first_four": len(members) > 1,
                "order": order[t],
            }
    # the bubble: last four at-large in, then the first eight out
    for i, t in enumerate(ff_at_large, 1):
        out_blocks[t] |= {"bubble": "Last four in", "bubble_rank": i}
    for i, t in enumerate(out, 1):
        out_blocks[t] = {"bubble": "First four out" if i <= 4 else "Next four out", "bubble_rank": 4 + i}
    return out_blocks
