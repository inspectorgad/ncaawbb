"""Per-team season stats, four factors and game log, from BartTorvik's schedule file.

Writes site/data/team/<team_id>.json, loaded only by that team's page.
Never fails the daily run: errors are logged and reported in meta.json.

The schedule file (see ncaawbb.schedule) holds every game of the season with
its date, site and, once played, the final score and both teams' box scores.
It is the same download the in-house rating uses, so this costs no extra
request. Season stats and four factors use games against D1 opponents only
(games against non-D1 schools would flatter everyone); the game log lists
every game. The file has dates but no tip-off times.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
from pathlib import Path
from typing import Any

import pandas as pd
import requests

from . import predictions, schedule

log = logging.getLogger("ncaawbb")


def _pct(made: float, att: float) -> float | None:
    return 100.0 * made / att if att else None


def _per(total: float, games: int) -> float | None:
    return total / games if games else None


# (key, label, getter(team_totals, opp_totals, games) -> value, higher_is_better)
SEASON_STATS = [
    ("ppg", "Points", lambda t, o, g: _per(t["pts"], g), True),
    ("fg_pct", "Field goal %", lambda t, o, g: _pct(t["fgm"], t["fga"]), True),
    ("two_pct", "2-point %", lambda t, o, g: _pct(t["fgm"] - t["tpm"], t["fga"] - t["tpa"]), True),
    ("three_pct", "3-point %", lambda t, o, g: _pct(t["tpm"], t["tpa"]), True),
    ("three_pa", "3-point attempts", lambda t, o, g: _per(t["tpa"], g), True),
    ("ft_pct", "Free throw %", lambda t, o, g: _pct(t["ftm"], t["fta"]), True),
    ("ts_pct", "True shooting %", lambda t, o, g: _pct(t["pts"], 2 * (t["fga"] + 0.44 * t["fta"])), True),
    ("reb", "Rebounds", lambda t, o, g: _per(t["reb"], g), True),
    ("oreb", "Offensive rebounds", lambda t, o, g: _per(t["oreb"], g), True),
    ("ast", "Assists", lambda t, o, g: _per(t["ast"], g), True),
    ("tov", "Turnovers", lambda t, o, g: _per(t["tov"], g), False),
    ("stl", "Steals", lambda t, o, g: _per(t["stl"], g), True),
    ("blk", "Blocks", lambda t, o, g: _per(t["blk"], g), True),
]
# For the opponents' column, "better" flips: fewer opponent points is better, etc.

# (key, label, getter(team, opp) -> value); team/opp are totals with "poss"
FOUR_FACTORS = [
    ("efg", "Effective FG %", lambda t, o: _pct(t["fgm"] + 0.5 * t["tpm"], t["fga"])),
    ("tov", "Turnover %", lambda t, o: _pct(t["tov"], t["poss"])),
    ("orb", "Offensive rebound %", lambda t, o: _pct(t["oreb"], t["oreb"] + o["dreb"])),
    ("ftr", "Free throw rate", lambda t, o: _pct(t["fta"], t["fga"])),
]
# offense: high efg/orb/ftr good, low tov good; defense (opponents): the reverse
FF_OFF_HIGHER_BETTER = {"efg": True, "tov": False, "orb": True, "ftr": True}


def _rank(values: pd.Series, higher_is_better: bool) -> pd.Series:
    return values.rank(ascending=not higher_is_better, method="min")


def _totals() -> dict[str, float]:
    return {k: 0.0 for k in schedule.BOX_STATS} | {"poss": 0.0}


def build(
    games: list[dict], teams: pd.DataFrame, preds: dict[str, dict[str, dict]] | None = None,
) -> dict[str, dict]:
    """Resolved games (schedule.resolve) -> {team_id: {"stats", "four_factors", "games", ...}}.

    preds: team_id -> game id -> that team's prediction (from predictions.team_view).
    """
    preds = preds or {}
    ids = list(teams["team_id"])
    totals = {t: {"team": _totals(), "opp": _totals(), "games": 0} for t in ids}
    played = {t: 0 for t in ids}
    for g in games:
        if g["status"] != "final":
            continue
        for side in ("home", "away"):
            if g[side] in played:
                played[g[side]] += 1
        if not (g["home"] in totals and g["away"] in totals and g.get("box")):
            continue  # stats: D1-vs-D1 games with a box score only
        for side, other in (("home", "away"), ("away", "home")):
            acc = totals[g[side]]
            acc["games"] += 1
            for k in schedule.BOX_STATS:
                acc["team"][k] += g["box"][side].get(k) or 0
                acc["opp"][k] += g["box"][other].get(k) or 0
            acc["team"]["poss"] += g.get("poss") or 0
            acc["opp"]["poss"] += g.get("poss") or 0

    rows = {}
    for tid, acc in totals.items():
        n, t, o = acc["games"], acc["team"], acc["opp"]
        row = {"games": n, "pace": _per(t["poss"], n)}
        for key, _, get, _ in SEASON_STATS:
            row[f"t_{key}"], row[f"o_{key}"] = (get(t, o, n), get(o, t, n)) if n else (None, None)
        for key, _, get in FOUR_FACTORS:
            row[f"off_{key}"], row[f"def_{key}"] = (get(t, o), get(o, t)) if n else (None, None)
        rows[tid] = row
    df = pd.DataFrame.from_dict(rows, orient="index").apply(pd.to_numeric, errors="coerce")

    ranks = {}
    for key, _, _, higher in SEASON_STATS:
        ranks[f"t_{key}"] = _rank(df[f"t_{key}"], higher)
        ranks[f"o_{key}"] = _rank(df[f"o_{key}"], not higher)
    for key, _, _ in FOUR_FACTORS:
        ranks[f"off_{key}"] = _rank(df[f"off_{key}"], FF_OFF_HIGHER_BETTER[key])
        ranks[f"def_{key}"] = _rank(df[f"def_{key}"], not FF_OFF_HIGHER_BETTER[key])
    ranks["pace"] = _rank(df["pace"], True)

    def num(v: Any, digits: int = 1) -> Any:
        return None if v is None or pd.isna(v) else round(float(v), digits)

    out: dict[str, dict] = {}
    for team_id, row in df.iterrows():
        out[team_id] = {
            "games_played": played[team_id],
            "stat_games": int(row["games"]),
            "pace": {"value": num(row["pace"]), "rank": num(ranks["pace"][team_id], 0)},
            "stats": [
                {
                    "key": key, "label": label,
                    "team": num(row[f"t_{key}"]), "team_rank": num(ranks[f"t_{key}"][team_id], 0),
                    "opp": num(row[f"o_{key}"]), "opp_rank": num(ranks[f"o_{key}"][team_id], 0),
                    "higher_is_better": higher,
                }
                for key, label, _, higher in SEASON_STATS
            ],
            "four_factors": [
                {
                    "key": key, "label": label,
                    "off": num(row[f"off_{key}"]), "off_rank": num(ranks[f"off_{key}"][team_id], 0),
                    "def": num(row[f"def_{key}"]), "def_rank": num(ranks[f"def_{key}"][team_id], 0),
                }
                for key, label, _ in FOUR_FACTORS
            ],
            "games": [],
        }

    for g in sorted(games, key=lambda g: (g["date"], str(g["id"]))):
        for side, other in (("home", "away"), ("away", "home")):
            team_id = g[side]
            if team_id is None or team_id not in out:
                continue
            pts, opp_pts = g[f"{side}_pts"], g[f"{other}_pts"]
            final = g["status"] == "final" and pts is not None and opp_pts is not None
            out[team_id]["games"].append(
                {
                    "id": g["id"],
                    "date": g["date"],        # Eastern calendar date, as Torvik gives it
                    "start": None,            # no tip-off times in the schedule file
                    "opp": g[other],          # None = non-D1
                    "opp_name": g[f"{other}_name"],
                    "site": "N" if g["neutral"] else ("H" if side == "home" else "A"),
                    "conf": bool(g["conf"]),
                    "status": g["status"],
                    "result": ("W" if pts > opp_pts else "L") if final else None,
                    "score": f"{pts}-{opp_pts}" if final else None,
                    "note": None,
                    "pred": preds.get(team_id, {}).get(
                        predictions.game_key(g["date"], g["home"], g["away"]) if g["home"] and g["away"] else ""),
                }
            )
    return out


def write(details: dict[str, dict], out_dir: Path, as_of: str) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("*.json"):
        old.unlink()
    for team_id, block in details.items():
        (out_dir / f"{team_id}.json").write_text(
            json.dumps({"as_of": as_of, **block}, separators=(",", ":"), ensure_ascii=False)
        )


def run(
    season: int,
    today: dt.date,
    crosswalk,
    out_dir: Path,
    cache_dir: Path,
    session: requests.Session | None = None,
    fixtures: Path | None = None,
    url: str = schedule.URL,
    max_days: int = 3,
    table: pd.DataFrame | None = None,
    now: dt.datetime | None = None,
    prediction_settings: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build and write the per-team files; returns a status dict for meta.json.

    With the composite `table`, also runs the game predictions (games.json);
    their status is returned under "predictions".
    """
    pred_status: dict[str, Any] = {"status": "not_run"}
    try:
        raw_games, sched_status = schedule.load(season, today, cache_dir, session, fixtures, max_days, url)
        games = schedule.resolve(raw_games, crosswalk)
        team_preds = None
        if table is not None:
            try:
                pred_status, team_preds = predictions.run(
                    season, today, now or dt.datetime.now(dt.timezone.utc), games, table,
                    site_data=out_dir.parent, settings=prediction_settings,
                )
            except Exception as exc:  # predictions are extras too
                log.error("predictions failed: %s: %s", type(exc).__name__, exc)
                pred_status = {"status": "failed", "error": f"{type(exc).__name__}: {exc}"}
        details = build(games, crosswalk.teams, team_preds)
        write(details, out_dir, today.isoformat())
        n_games = sum(1 for g in games if g["status"] == "final")
        log.info("team details: %d teams, %d final games (%s)", len(details), n_games, sched_status)
        if sched_status == "espn backup":
            log.warning("team details: ESPN backup has no box scores; season stats and four factors left empty")
        return {"status": "ok", "teams": len(details), "final_games": n_games, "schedule": sched_status,
                "predictions": pred_status}
    except Exception as exc:  # never fail the daily run over extras
        log.error("team details failed: %s: %s", type(exc).__name__, exc)
        return {"status": "failed", "error": f"{type(exc).__name__}: {exc}", "predictions": pred_status}
