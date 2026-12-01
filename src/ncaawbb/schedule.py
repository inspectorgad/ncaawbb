"""The season's schedule, scores and box scores, from BartTorvik's women's file.

    https://barttorvik.com/ncaaw/{season}_super_sked.csv

One row per game, no header. It feeds three things: the in-house rating
(sources/inhouse.py), the team pages' stats and game logs (team_details.py)
and the game predictions (predictions.py). It is downloaded at most once per
run (`fetch_raw` remembers it), and the last good copy is kept in
data/latest/ for up to `stale_max_days` in case Torvik refuses a request.

The file has no tip-off times, only dates (US Eastern).
"""

from __future__ import annotations

import ast
import csv
import datetime as dt
import io
import logging
from pathlib import Path
from typing import Any

import requests

from .fetching import fetch_bytes

log = logging.getLogger("ncaawbb")

URL = "https://barttorvik.com/ncaaw/{season}_super_sked.csv"
CACHE_NAME = "schedule_torvik.csv"

# Column positions, checked against known games (2026-27 file). Column 0 is
# team1 + team2 + date (e.g. "LindenwoodColorado St.11-2"): unique per game.
COL = {
    "date": 1, "conf_text": 2, "matchup": 3, "conf_flag": 6, "neutral": 7,
    "team1": 8, "team2": 14, "played": 23, "poss": 25, "pts1": 27, "pts2": 28,
    "id": 0, "rank1": 46, "rank2": 47, "box": 50,
}
# Box score list: [date, minutes, team1, team2, <15 team1 stats>, <15 team2 stats>, possessions, ...]
BOX_STATS = ["fgm", "fga", "tpm", "tpa", "ftm", "fta", "oreb", "dreb", "reb", "ast", "stl", "blk", "tov", "pf", "pts"]
BOX_T1, BOX_T2 = 4, 4 + len(BOX_STATS)

_memo: dict[str, bytes | Exception] = {}


def fetch_raw(url: str, session: requests.Session | None = None) -> bytes:
    """Download once per run; later calls reuse the same bytes.

    A failure is remembered too: the in-house rating and the team pages both
    ask for this file, and a second try would repeat Torvik's whole 403
    retry cycle (up to 7 minutes of waiting) for nothing.
    """
    if url not in _memo:
        try:
            _memo[url] = fetch_bytes(url, session)
        except Exception as exc:  # noqa: BLE001 - re-raised below, now and on later calls
            _memo[url] = exc
    result = _memo[url]
    if isinstance(result, Exception):
        raise result
    return result


def _num(v: str) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _date(text: str) -> str:
    """'11/2/26' -> '2026-11-02'."""
    return dt.datetime.strptime(text.strip(), "%m/%d/%y").date().isoformat()


def _confs(text: str) -> tuple[str, str]:
    """'OVC at P12' / 'B10 vs. SEC' -> ('OVC', 'P12')."""
    for sep in (" at ", " vs. "):
        if sep in text:
            a, b = text.split(sep, 1)
            return a.strip(), b.strip()
    return "", ""


def _box(text: str, team1: str, team2: str) -> dict[str, dict[str, float]] | None:
    if not text:
        return None
    try:
        box = ast.literal_eval(text)  # a plain Python list literal; literal_eval runs no code
    except (ValueError, SyntaxError):
        return None
    if not isinstance(box, list) or len(box) < BOX_T2 + len(BOX_STATS):
        return None
    first = dict(zip(BOX_STATS, box[BOX_T1:BOX_T1 + len(BOX_STATS)]))
    second = dict(zip(BOX_STATS, box[BOX_T2:BOX_T2 + len(BOX_STATS)]))
    if box[2] == team1 and box[3] == team2:
        return {"team1": first, "team2": second}
    if box[2] == team2 and box[3] == team1:
        return {"team1": second, "team2": first}
    return None


def parse(raw: bytes) -> list[dict[str, Any]]:
    """Raw CSV -> games, each with Torvik's team names.

    team1 is the away team (or the first-listed team at a neutral site);
    team2 is the home team. A rank of 0 means a non-D1 team.
    """
    rows = list(csv.reader(io.StringIO(raw.decode("utf-8", errors="replace"))))
    width = max(COL.values()) + 1
    games = []
    for r in rows:
        if len(r) < width or not r[COL["team1"]]:
            continue
        played = r[COL["played"]] == "1"
        pts1, pts2 = _num(r[COL["pts1"]]), _num(r[COL["pts2"]])
        if played and (pts1 is None or pts2 is None):
            played = False
        games.append({
            "id": r[COL["id"]] or f"{r[COL['team1']]}|{r[COL['team2']]}|{r[COL['date']]}",
            "date": _date(r[COL["date"]]),
            "team1": r[COL["team1"]].strip(),
            "team2": r[COL["team2"]].strip(),
            "conf1": _confs(r[COL["conf_text"]])[0],
            "conf2": _confs(r[COL["conf_text"]])[1],
            "d1_1": (_num(r[COL["rank1"]]) or 0) > 0,
            "d1_2": (_num(r[COL["rank2"]]) or 0) > 0,
            "neutral": r[COL["neutral"]] == "1",
            "conf": r[COL["conf_flag"]] == "1",
            "played": played,
            "pts1": int(pts1) if played else None,
            "pts2": int(pts2) if played else None,
            "poss": _num(r[COL["poss"]]) if played else None,
            "box": _box(r[COL["box"]], r[COL["team1"]].strip(), r[COL["team2"]].strip()) if played else None,
        })
    if len(games) < 1000:
        raise ValueError(f"schedule: only {len(games)} games (file layout changed?)")
    return games


def resolve(games: list[dict], crosswalk) -> list[dict]:
    """Adds home/away team_ids (None for non-D1 or unknown teams) and names.

    The output is the shape team_details and predictions use:
    {id, date, home, away, home_name, away_name, neutral, conf, status,
     home_pts, away_pts, poss, box: {home: {...}, away: {...}}}
    """
    import pandas as pd

    names = pd.Series(sorted({g["team1"] for g in games} | {g["team2"] for g in games}))
    ids = dict(zip(names, crosswalk.resolve("torvik", names).team_ids))
    out = []
    unknown_d1 = set()
    for g in games:
        away, home = ids.get(g["team1"]), ids.get(g["team2"])
        away = away if isinstance(away, str) else None
        home = home if isinstance(home, str) else None
        if g["d1_1"] and away is None:
            unknown_d1.add(g["team1"])
        if g["d1_2"] and home is None:
            unknown_d1.add(g["team2"])
        box = g.get("box")
        out.append({
            "id": g["id"], "date": g["date"],
            "home": home, "away": away, "home_name": g["team2"], "away_name": g["team1"],
            "neutral": g["neutral"], "conf": g["conf"],
            "status": "final" if g["played"] else "scheduled",
            "home_pts": g["pts2"], "away_pts": g["pts1"], "poss": g["poss"],
            "box": {"home": box["team2"], "away": box["team1"]} if box else None,
        })
    if unknown_d1:
        log.warning("schedule: D1 teams not in aliases.csv: %s", sorted(unknown_d1))
    return out


def load(
    season: int,
    today: dt.date,
    cache_dir: Path,
    session: requests.Session | None = None,
    fixtures: Path | None = None,
    max_days: int = 3,
    url: str = URL,
) -> tuple[list[dict], str]:
    """Parsed games plus a status: 'ok', 'stale (<date>)'. Raises if neither works."""
    if fixtures:
        import gzip

        path = sorted(fixtures.glob("sked_*"))[0]
        raw = path.read_bytes()
        return parse(gzip.decompress(raw) if path.suffix == ".gz" else raw), "ok"
    cache = cache_dir / CACHE_NAME
    try:
        raw = fetch_raw(url.format(season=season), session)
        games = parse(raw)
        cache_dir.mkdir(parents=True, exist_ok=True)
        cache.write_bytes(raw)
        (cache_dir / (CACHE_NAME + ".date")).write_text(today.isoformat())
        return games, "ok"
    except Exception as exc:  # noqa: BLE001 - fall back to the saved copy
        stamp = cache_dir / (CACHE_NAME + ".date")
        if cache.exists() and stamp.exists():
            day = dt.date.fromisoformat(stamp.read_text().strip())
            if (today - day).days <= max_days:
                log.warning("schedule failed (%s); using the copy from %s", exc, day)
                return parse(cache.read_bytes()), f"stale ({day.isoformat()})"
        raise
