"""The season's schedule, scores and box scores.

Main source: BartTorvik's women's file

    https://barttorvik.com/ncaaw/{season}_super_sked.csv

One row per game, no header. It feeds three things: the in-house rating
(sources/inhouse.py), the team pages' stats and game logs (team_details.py)
and the game predictions (predictions.py). It is downloaded at most once per
run (`fetch_raw` remembers it), and the last good copy is kept in
data/latest/ for up to `stale_max_days` in case Torvik refuses a request.
The file has no tip-off times, only dates (US Eastern).

Backup: when Torvik refuses and there is no recent saved copy, ESPN's
women's scoreboard supplies dates, sites and final scores (see
`fetch_espn`). It has no possessions or box scores, so in that case the
in-house rating assumes ASSUMED_POSS possessions a game and the team pages
show no season stats or four factors.
"""

from __future__ import annotations

import ast
import csv
import json
import datetime as dt
import io
import logging
from pathlib import Path
from typing import Any

import requests

from . import DATA_DIR, eastern_date, manual
from .fetching import fetch_bytes

log = logging.getLogger("ncaawbb")

URL = "https://barttorvik.com/ncaaw/{season}_super_sked.csv"
ESPN_URL = ("https://site.api.espn.com/apis/site/v2/sports/basketball/womens-college-basketball/scoreboard"
            "?dates={dates}&groups=50&limit=400")
ESPN_CACHE = "schedule_espn.json"
ESPN_CHUNK_DAYS = 1      # days per scoreboard request (ESPN rejects date ranges for this feed)
ESPN_LOOKBACK_DAYS = 3   # with a saved copy, refresh only recent and upcoming days
ESPN_LOOKAHEAD_DAYS = 7
ASSUMED_POSS = 70.0      # possessions per game when the source gives none (about the D1 average)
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
    # "inhouse" knows Torvik's spellings and ESPN team ids (the ESPN backup)
    ids = dict(zip(names, crosswalk.resolve("inhouse", names).team_ids))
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


# ------------------------------------------------------------------ ESPN backup

def _espn_teams() -> dict[str, str]:
    """ESPN team id -> conference, for D1 teams (from data/teams.csv)."""
    out = {}
    with open(DATA_DIR / "teams.csv", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if row.get("espn_id"):
                out[row["espn_id"]] = row.get("conference", "")
    return out


def _slim(event: dict) -> dict:
    """Keep only what parse_espn reads (the full events are large)."""
    c = event["competitions"][0]
    status = (c.get("status") or event.get("status") or {}).get("type") or {}
    return {
        "id": str(event["id"]), "date": event.get("date"),
        "neutral": bool(c.get("neutralSite")), "conf": bool(c.get("conferenceCompetition")),
        "state": status.get("state"), "completed": bool(status.get("completed")),
        "teams": [{"side": t.get("homeAway"), "id": str((t.get("team") or {}).get("id")),
                   "name": (t.get("team") or {}).get("displayName"), "score": t.get("score")}
                  for t in c.get("competitors", [])],
    }


def parse_espn(raw: bytes) -> list[dict[str, Any]]:
    """ESPN backup -> games in the same shape as parse(); team names are ESPN team ids."""
    data = json.loads(raw)
    d1 = _espn_teams()
    games = []
    for e in data["events"].values() if isinstance(data["events"], dict) else data["events"]:
        teams = {t["side"]: t for t in e["teams"]}
        if set(teams) != {"home", "away"}:
            continue
        away, home = teams["away"], teams["home"]
        played = e["completed"] and e["state"] == "post"
        try:
            pts1, pts2 = int(float(away["score"])), int(float(home["score"]))
        except (TypeError, ValueError):
            played, pts1, pts2 = False, None, None
        games.append({
            "id": f"espn-{e['id']}", "date": eastern_date(e["date"] or "") or e["date"][:10],
            "team1": away["id"], "team2": home["id"],
            "conf1": d1.get(away["id"], ""), "conf2": d1.get(home["id"], ""),
            "d1_1": away["id"] in d1, "d1_2": home["id"] in d1,
            "neutral": e["neutral"], "conf": e["conf"], "played": played,
            "pts1": pts1 if played else None, "pts2": pts2 if played else None,
            "poss": ASSUMED_POSS if played else None, "box": None,
        })
    return games


def _season_start(season: int) -> dt.date:
    return dt.date(season - 1, 11, 1)


def fetch_espn(season: int, today: dt.date, cache_dir: Path, session: requests.Session | None = None) -> bytes:
    """Scores from ESPN's scoreboard, merged into a saved copy.

    With a saved copy for this season, only the last few days and the next
    week are requested; otherwise the season so far is back-filled.
    Returns JSON bytes {"source": "espn", "events": {id: slim event}}.
    """
    path = cache_dir / ESPN_CACHE
    events: dict[str, dict] = {}
    have_copy = False
    if path.exists():
        saved = json.loads(path.read_text())
        if saved.get("season") == season:
            events, have_copy = saved["events"], True
    start = today - dt.timedelta(days=ESPN_LOOKBACK_DAYS) if have_copy else _season_start(season)
    end = today + dt.timedelta(days=ESPN_LOOKAHEAD_DAYS)
    day = start
    while day <= end:
        stop = min(day + dt.timedelta(days=ESPN_CHUNK_DAYS - 1), end)
        dates = day.strftime("%Y%m%d") + ("" if stop == day else "-" + stop.strftime("%Y%m%d"))
        for e in json.loads(fetch_bytes(ESPN_URL.format(dates=dates), session)).get("events", []):
            events[str(e["id"])] = _slim(e)
        day = stop + dt.timedelta(days=1)
    body = json.dumps({"source": "espn", "season": season, "events": events}).encode()
    cache_dir.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)
    return body


def parse_any(raw: bytes) -> list[dict[str, Any]]:
    """Torvik CSV or the ESPN backup's JSON."""
    return parse_espn(raw) if raw.lstrip()[:1] == b"{" else parse(raw)


# ------------------------------------------------------------------ choosing a source

_settings: dict[str, Any] = {"cache_dir": None, "today": None, "max_days": 3}
_chosen: dict[str, tuple[bytes, str]] = {}


def configure(cache_dir: Path, today: dt.date, max_days: int = 3) -> None:
    """Called by the pipeline before a run: where saved copies live, and today's date."""
    _settings.update(cache_dir=cache_dir, today=today, max_days=max_days)
    _chosen.clear()


def get_raw(url: str, season: int, session: requests.Session | None = None) -> tuple[bytes, str]:
    """The best schedule available, once per run, and where it came from.

    1. A file uploaded to data/manual/ today or yesterday -> "manual (<date>)"
    2. Torvik's file today                                -> "ok"
    3. The newer of an upload (<= 7 days) and Torvik's saved copy (<= max_days)
                                                          -> "manual (<date>)" / "stale (<date>)"
    4. ESPN's scoreboard                                  -> "espn backup"
    Raises if none of them works.
    """
    key = url.format(season=season)
    if key in _chosen:
        return _chosen[key]
    cache_dir = _settings["cache_dir"]
    today = _settings["today"] or dt.date.today()
    upload = manual.find("schedule", season, today, manual.run_max_days())
    if upload:
        try:
            parse(upload[0])
        except Exception as exc:  # noqa: BLE001 - a broken upload is skipped, not fatal
            log.error("manual upload %s_super_sked.csv can't be read (%s); ignored", season, exc)
            upload = None
    if upload and manual.is_fresh(upload[1], today):
        _chosen[key] = (upload[0], f"manual ({upload[1].isoformat()})")
        return _chosen[key]
    try:
        raw = fetch_raw(key, session)
        parse(raw)  # check it before saving it
        if cache_dir:
            cache_dir.mkdir(parents=True, exist_ok=True)
            (cache_dir / CACHE_NAME).write_bytes(raw)
            (cache_dir / (CACHE_NAME + ".date")).write_text(today.isoformat())
        result = (raw, "ok")
    except Exception as exc:  # noqa: BLE001 - try the fallbacks
        options = []
        if upload:
            options.append((upload[1], upload[0], f"manual ({upload[1].isoformat()})"))
        if cache_dir:
            cache, stamp = cache_dir / CACHE_NAME, cache_dir / (CACHE_NAME + ".date")
            if cache.exists() and stamp.exists():
                day = dt.date.fromisoformat(stamp.read_text().strip())
                if (today - day).days <= _settings["max_days"]:
                    options.append((day, cache.read_bytes(), f"stale ({day.isoformat()})"))
        if options:
            day, raw, status = max(options, key=lambda o: o[0])
            log.warning("schedule failed (%s); using %s", exc, status)
            result = (raw, status)
        else:
            log.warning("schedule failed (%s); trying ESPN's scoreboard", exc)
            raw = fetch_espn(season, today, cache_dir or Path("."), session)
            if len(parse_espn(raw)) < 100:
                raise ValueError("ESPN backup: too few games") from exc
            result = (raw, "espn backup")
    _chosen[key] = result
    return result


def load(
    season: int,
    today: dt.date,
    cache_dir: Path,
    session: requests.Session | None = None,
    fixtures: Path | None = None,
    max_days: int = 3,
    url: str = URL,
) -> tuple[list[dict], str]:
    """Parsed games plus where they came from: 'ok', 'stale (<date>)' or 'espn backup'."""
    if fixtures:
        import gzip

        path = sorted(fixtures.glob("sked_*"))[0]
        raw = path.read_bytes()
        return parse(gzip.decompress(raw) if path.suffix == ".gz" else raw), "ok"
    if _settings["cache_dir"] != cache_dir or _settings["today"] != today:
        configure(cache_dir, today, max_days)
    raw, status = get_raw(url, season, session)
    return parse_any(raw), status
