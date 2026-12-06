"""Game predictions (winner, win %, score) and their running accuracy record.

Model, from the composite's cross-source offense, defense and tempo:

    possessions = tempo_home * tempo_away / avg_tempo
    points_home = adj_o_home * adj_d_away / avg_eff * possessions / 100
    (and the same for the away team). The gap between the two is then
    stretched by margin_scale around their total (women's ratings, early in
    the season, under-state margins; see tools/calibrate.py), and the home
    team gets +home_court/2, the away team -home_court/2 unless neutral.
    win % for home = Phi(margin / margin_sd)

Predictions are kept in site/data/history/predictions.json, which the daily
workflow commits. The women's schedule file has dates but no tip-off times,
so a game's prediction is refreshed on every run up to FREEZE_HOUR (10 AM
Eastern) on game day, then frozen; once the game is final it is graded. The
morning run (about 6 AM ET) always makes the final prediction; the backup run
(about 11:45 AM ET) leaves that day's games alone, since some tip off at 11.
Only predictions made before that cut-off count toward the record.

site/data/games.json (rebuilt every run) is what the Games tab reads.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import math
from pathlib import Path
from statistics import NormalDist
from typing import Any

import pandas as pd

from . import EASTERN

log = logging.getLogger("ncaawbb")
_NORMAL = NormalDist()

DEFAULTS = {"home_court": 3.0, "margin_sd": 12.5, "margin_scale": 1.0}
DEFAULT_TEMPO = 70.0  # possessions per 40 minutes, about the D1 women's average
FREEZE_HOUR = 10  # Eastern; no game-day refresh from this hour on
PREDICT_DAYS = 7  # predict games up to this many days ahead (the schedule file holds the whole season)


def game_key(date: str, team_a: str, team_b: str) -> str:
    """A game's id in the prediction log: its date and the two teams, in a fixed order.

    The schedule's own ids differ between Torvik's file and the ESPN backup,
    and the two can list a neutral-site game's teams the other way round, so
    neither is used. Two D1 teams don't meet twice on one day.
    """
    a, b = sorted((team_a, team_b))
    return f"{date}|{a}|{b}"


def _key(g: dict) -> str | None:
    return game_key(g["date"], g["home"], g["away"]) if g.get("home") and g.get("away") else None
BUCKETS = [(0.5, 0.6), (0.6, 0.7), (0.7, 0.8), (0.8, 0.9), (0.9, 1.01)]


def can_predict(game_date: str, now: dt.datetime) -> bool:
    """True until FREEZE_HOUR (Eastern) on the game's date."""
    local = now.astimezone(EASTERN)
    today = local.date().isoformat()
    return game_date > today or (game_date == today and local.hour < FREEZE_HOUR)


class Model:
    def __init__(self, table: pd.DataFrame, settings: dict[str, Any] | None = None):
        cfg = {**DEFAULTS, **(settings or {})}
        self.home_court = float(cfg["home_court"])
        self.margin_sd = float(cfg["margin_sd"])
        self.margin_scale = float(cfg["margin_scale"])
        missing = [c for c in ("adj_o", "adj_d") if c not in table.columns]
        if missing:
            raise ValueError(f"composite has no {missing}")
        ratings = table[["adj_o", "adj_d"]].copy()
        # tempo comes from Torvik only; on a day without it, every team plays at the D1 average
        tempo = table["tempo"] if "tempo" in table.columns else pd.Series(float("nan"), index=table.index)
        ratings["tempo"] = tempo.fillna(tempo.mean() if tempo.notna().any() else DEFAULT_TEMPO)
        self.ratings = ratings.dropna()
        if self.ratings.empty:
            raise ValueError("composite has no offense/defense ratings today")
        self.avg_eff = (self.ratings["adj_o"].mean() + self.ratings["adj_d"].mean()) / 2
        self.avg_tempo = self.ratings["tempo"].mean()

    def has(self, team_id: str | None) -> bool:
        return team_id is not None and team_id in self.ratings.index

    def predict(self, home: str, away: str, neutral: bool) -> dict[str, float]:
        h, a = self.ratings.loc[home], self.ratings.loc[away]
        poss = h["tempo"] * a["tempo"] / self.avg_tempo
        ph = h["adj_o"] * a["adj_d"] / self.avg_eff * poss / 100
        pa = a["adj_o"] * h["adj_d"] / self.avg_eff * poss / 100
        if self.margin_scale != 1.0:
            total, gap = ph + pa, (ph - pa) * self.margin_scale
            ph, pa = (total + gap) / 2, (total - gap) / 2
        if not neutral:
            ph, pa = ph + self.home_court / 2, pa - self.home_court / 2
        p_home = _NORMAL.cdf((ph - pa) / self.margin_sd)
        return {"h": round(ph, 1), "a": round(pa, 1), "p": round(p_home, 3)}


# ---------------------------------------------------------------- log

def load_log(path: Path, season: int) -> dict[str, dict]:
    """The season's predictions, keyed by game_key (older logs keyed by schedule ids are re-keyed)."""
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    if data.get("season") != season:
        return {}
    out: dict[str, dict] = {}
    for e in data.get("games", {}).values():
        key = game_key(e["date"], e["home"], e["away"])
        # if the same game was logged twice under two schedule ids, keep the graded / earlier one
        if key not in out or ("final" in e and "final" not in out[key]):
            out[key] = e
    return out


def update(
    entries: dict[str, dict],
    games: list[dict],
    model: Model,
    now: dt.datetime,
    as_of: str,
) -> dict[str, dict]:
    """Refresh predictions for games not yet frozen; record final scores.

    games: resolved schedule games (ncaawbb.schedule.resolve).
    """
    last_day = (now.astimezone(EASTERN).date() + dt.timedelta(days=PREDICT_DAYS)).isoformat()
    for g in games:
        key = _key(g)
        if key is None:
            continue  # non-D1 opponent: no ratings
        home, away = g["home"], g["away"]
        if (g["status"] == "scheduled" and g["date"] <= last_day and can_predict(g["date"], now)
                and model.has(home) and model.has(away)):
            entries[key] = {
                "date": g["date"], "home": home, "away": away,
                "neutral": bool(g["neutral"]), **model.predict(home, away, bool(g["neutral"])),
                "made": as_of,
            }
        elif key in entries and g["status"] == "final":
            hp, ap = g["home_pts"], g["away_pts"]
            if hp is not None and ap is not None:
                e = entries[key]
                # store the score from the logged home team's side
                entries[key]["final"] = [hp, ap] if e["home"] == home else [ap, hp]
    return entries


def write_log(path: Path, season: int, entries: dict[str, dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    body = {"season": season, "games": dict(sorted(entries.items(), key=lambda kv: (kv[1]["date"], kv[0])))}
    path.write_text(json.dumps(body, separators=(",", ":")))


# ---------------------------------------------------------------- record

def _graded(entries: dict[str, dict]) -> list[dict]:
    return [e for e in entries.values() if e.get("final") and e["final"][0] != e["final"][1]]


def summary(entries: dict[str, dict], today: str) -> dict[str, Any]:
    graded = _graded(entries)
    week_ago = (dt.date.fromisoformat(today) - dt.timedelta(days=7)).isoformat()

    def record(rows: list[dict]) -> dict[str, Any]:
        right = sum(1 for e in rows if (e["p"] >= 0.5) == (e["final"][0] > e["final"][1]))
        return {"games": len(rows), "correct": right,
                "pct": round(right / len(rows), 3) if rows else None}

    out: dict[str, Any] = {"overall": record(graded), "last_7_days": record([e for e in graded if e["date"] > week_ago])}
    if graded:
        out["margin_error"] = round(
            sum(abs((e["h"] - e["a"]) - (e["final"][0] - e["final"][1])) for e in graded) / len(graded), 1)
        out["total_error"] = round(
            sum(abs((e["h"] + e["a"]) - sum(e["final"])) for e in graded) / len(graded), 1)
    calib = []
    for lo, hi in BUCKETS:
        rows = [e for e in graded if lo <= max(e["p"], 1 - e["p"]) < hi]
        fav_won = sum(1 for e in rows if (e["p"] >= 0.5) == (e["final"][0] > e["final"][1]))
        calib.append({
            "range": f"{round(lo * 100)}–{min(round(hi * 100), 100)}%",
            "games": len(rows),
            "expected": round(sum(max(e["p"], 1 - e["p"]) for e in rows) / len(rows), 3) if rows else None,
            "actual": round(fav_won / len(rows), 3) if rows else None,
        })
    out["calibration"] = calib
    return out


# ---------------------------------------------------------------- site

def site_games(games: list[dict], entries: dict[str, dict]) -> list[dict]:
    """Every game with a D1 team, with its prediction when there is one."""
    rows = []
    for g in sorted(games, key=lambda g: (g["date"], str(g["id"]))):
        home, away = g["home"], g["away"]
        if home is None and away is None:
            continue
        e = entries.get(_key(g) or "")
        if e and e["home"] != home:  # logged the other way round: flip to this game's home team
            e = {**e, "h": e["a"], "a": e["h"], "p": round(1 - e["p"], 3)}
        final = g["status"] == "final" and g["home_pts"] is not None
        row = {
            "id": g["id"],
            "date": g["date"],
            "home": home, "away": away,
            # names only for non-D1 opponents; the page looks D1 teams up by id
            "home_name": None if home else g["home_name"],
            "away_name": None if away else g["away_name"],
            "neutral": bool(g["neutral"]),
            "conf": bool(g["conf"]),
            "status": g["status"],
            "score": [g["home_pts"], g["away_pts"]] if final else None,
            "pred": {k: e[k] for k in ("h", "a", "p")} if e else None,
        }
        # drop empty fields to keep the file small (it holds the whole season)
        rows.append({k: v for k, v in row.items() if v not in (None, False)})
    return rows


def team_view(entries: dict[str, dict]) -> dict[str, dict[str, dict]]:
    """team_id -> game id -> the prediction from that team's side."""
    out: dict[str, dict[str, dict]] = {}
    for gid, e in entries.items():
        for side, p in (("home", e["p"]), ("away", 1 - e["p"])):
            mine, theirs = (e["h"], e["a"]) if side == "home" else (e["a"], e["h"])
            view = {"score": f"{round(mine)}-{round(theirs)}", "win": round(p, 3)}
            if e.get("final") and e["final"][0] != e["final"][1]:
                won = (e["final"][0] > e["final"][1]) == (side == "home")
                view["correct"] = (p >= 0.5) == won
            out.setdefault(e[side], {})[gid] = view
    return out


def run(
    season: int,
    today: dt.date,
    now: dt.datetime,
    games: list[dict],
    table: pd.DataFrame,
    site_data: Path,
    settings: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, dict[str, dict]]]:
    """Update the log, write games.json; returns (status for meta, team_view)."""
    model = Model(table, settings)
    log_path = site_data / "history" / "predictions.json"
    entries = update(load_log(log_path, season), games, model, now, today.isoformat())
    write_log(log_path, season, entries)
    record = summary(entries, today.isoformat())
    body = {
        "as_of": today.isoformat(),
        "model": {"home_court": model.home_court, "margin_sd": model.margin_sd, "margin_scale": model.margin_scale},
        "record": record,
        "games": site_games(games, entries),
    }
    (site_data / "games.json").write_text(json.dumps(body, separators=(",", ":"), ensure_ascii=False))
    upcoming = sum(1 for e in entries.values() if not e.get("final") and e["date"] >= today.isoformat())
    log.info("predictions: %d upcoming, record %s", upcoming, record["overall"])
    return {"status": "ok", "upcoming": upcoming, **record["overall"]}, team_view(entries)
