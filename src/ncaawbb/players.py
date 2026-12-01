"""Player ratings: a composite of box-score metrics, like the team composite.

Source: ESPN's women's college basketball player statistics (JSON), which
GitHub's servers can reach. It gives each player's games, minutes and box
totals. Players are fetched in pages of 1,000, most minutes per game first,
stopping once a page ends below STOP_MPG (eligible players average about
16+ minutes), so a run makes about three requests.

Torvik's women's player file is empty and CollegeBasketballData has no
women's data, so the men's metrics (win shares, PORPAG, box plus/minus) and
ESPN's PER (all zeros for women) aren't available. The composite uses:

  * Game Score per 40 minutes (Hollinger's Game Score, with rebounds counted
    at 0.4 each because ESPN doesn't split offensive and defensive boards)
  * Scoring value per 40: points scored above what an average eligible
    player would score on the same shots (true-shooting attempts)
  * Steals + blocks per 40, so defense counts for something

Each becomes a z-score among *eligible* players (>= 40% of their team's
minutes, team minutes = 40 x team games played), and the score is their
average. Players are ranked by that score.

Outputs
  * site/data/players.json            the Top 50 (with full breakdowns)
  * "players" in site/data/team/<id>.json   each team's roster with the same fields
"""

from __future__ import annotations

import datetime as dt
import gzip
import json
import logging
from pathlib import Path
from typing import Any

import pandas as pd
import requests

from .fetching import fetch_bytes

log = logging.getLogger("ncaawbb")

URL = ("https://site.web.api.espn.com/apis/common/v3/sports/basketball/womens-college-basketball/statistics/byathlete"
       "?region=us&lang=en&contentorigin=espn&isqualified=false&page={page}&limit=1000"
       "&sort=general.avgMinutes%3Adesc&season={season}&seasontype=2&group=50")
MAX_PAGES = 8
STOP_MPG = 12.0
MIN_SHARE = 0.40         # eligibility: share of team minutes
ROSTER_MIN_SHARE = 0.05  # roster cards list players above this share
TOP_N = 50
STALE_DAYS = 3
CACHE_NAME = "espn_players.json"

# Composite inputs: key -> (label, description, source)
METRICS = {
    "gmsc40": ("Game Score / 40", "Hollinger's one-number box-score production, per 40 minutes "
               "(rebounds at 0.4 each, since offensive and defensive boards aren't split)", "ESPN box totals"),
    "sv40": ("Scoring value / 40", "Points per 40 minutes above what an average eligible player would score "
             "on the same shots", "ESPN box totals"),
    "stk40": ("Steals + blocks / 40", "Defensive plays per 40 minutes", "ESPN box totals"),
}
STAT_FIELDS = {
    "general": {"gamesPlayed": "games", "minutes": "min", "rebounds": "reb", "fouls": "pf"},
    "offensive": {"points": "pts", "fieldGoalsMade": "fgm", "fieldGoalsAttempted": "fga",
                  "threePointFieldGoalsMade": "tpm", "threePointFieldGoalsAttempted": "tpa",
                  "freeThrowsMade": "ftm", "freeThrowsAttempted": "fta", "assists": "ast", "turnovers": "tov"},
    "defensive": {"steals": "stl", "blocks": "blk"},
}


# ------------------------------------------------------------------ helpers

def _r(v: Any, d: int = 1) -> Any:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if f != f else round(f, d)


def _div(a: float, b: float) -> float | None:
    return a / b if b else None


# ------------------------------------------------------------------ parsing

def parse(raw: bytes) -> list[dict]:
    """One ESPN page -> [{id, name, espn_team_id, pos, games, min, pts, ...}]."""
    data = json.loads(raw)
    names = {c["name"]: c["names"] for c in data.get("categories", [])}
    missing = [f"{cat}.{f}" for cat, fields in STAT_FIELDS.items() for f in fields if f not in names.get(cat, [])]
    if missing:
        raise ValueError(f"espn players: missing fields {missing}")
    rows = []
    for a in data.get("athletes", []):
        ath = a.get("athlete") or {}
        values = {c["name"]: c.get("values") or [] for c in a.get("categories", [])}
        row = {"id": str(ath.get("id")), "name": ath.get("displayName"), "espn_team_id": str(ath.get("teamId")),
               "pos": (ath.get("position") or {}).get("abbreviation") or None}
        for cat, fields in STAT_FIELDS.items():
            vals = values.get(cat, [])
            for field, key in fields.items():
                i = names[cat].index(field)
                row[key] = float(vals[i]) if i < len(vals) and vals[i] is not None else 0.0
        rows.append(row)
    return rows


def page_count(raw: bytes) -> int:
    return int((json.loads(raw).get("pagination") or {}).get("pages") or 1)


# ------------------------------------------------------------------ building

def build(rows: list[dict], teams: pd.DataFrame, team_games: dict[str, int]) -> list[dict]:
    """All D1 players with ratings; eligible ones get a composite score and rank."""
    by_espn = {str(r.espn_id): r.team_id for r in teams.itertuples() if str(r.espn_id)}
    players = []
    seen = set()
    for p in rows:
        tid = by_espn.get(p["espn_team_id"])
        if tid is None or p["min"] <= 0 or p["id"] in seen:
            continue  # non-D1 players appear when they've faced a D1 team
        seen.add(p["id"])
        players.append({**p, "team_id": tid})

    eligible = []
    for p in players:
        team_min = 40.0 * team_games.get(p["team_id"], 0)
        p["share"] = p["min"] / team_min if team_min else 0.0
        p["eligible"] = p["share"] >= MIN_SHARE
        if p["eligible"]:
            eligible.append(p)
    # league-average true shooting among eligible players, for scoring value
    tsa = lambda p: p["fga"] + 0.44 * p["fta"]  # noqa: E731
    avg_ts = _div(sum(p["pts"] for p in eligible), 2 * sum(tsa(p) for p in eligible)) or 0.5

    for p in players:
        per40 = 40.0 / p["min"]
        gmsc = (p["pts"] + 0.4 * p["fgm"] - 0.7 * p["fga"] - 0.4 * (p["fta"] - p["ftm"]) + 0.4 * p["reb"]
                + p["stl"] + 0.7 * p["ast"] + 0.7 * p["blk"] - 0.4 * p["pf"] - p["tov"])
        p["raw"] = {
            "gmsc40": gmsc * per40,
            "sv40": (p["pts"] - 2 * avg_ts * tsa(p)) * per40,
            "stk40": (p["stl"] + p["blk"]) * per40,
        }

    stats = {}
    for k in METRICS:
        vals = pd.Series([p["raw"][k] for p in eligible], dtype=float)
        stats[k] = (vals.mean(), vals.std(ddof=0)) if len(vals) > 1 else (None, None)
        for p, rk in zip(eligible, vals.rank(ascending=False, method="min")):
            p.setdefault("_rank", {})[k] = int(rk)

    out = []
    for p in players:
        g = p["games"] or 0
        per = lambda v: _r(v / g) if g else None  # noqa: E731
        metrics, zs = {}, []
        for k in METRICS:
            v = p["raw"][k]
            mu, sd = stats[k]
            z = (v - mu) / sd if mu is not None and sd else None
            if p["eligible"] and z is not None:
                zs.append(z)
            metrics[k] = {"value": _r(v, 2), "z": _r(z, 2), "rank": p.get("_rank", {}).get(k) if p["eligible"] else None}
        out.append({
            "id": p["id"], "name": p["name"], "team_id": p["team_id"], "pos": p["pos"],
            "role": None, "yr": None, "ht": None, "num": None,
            "games": int(g), "mpg": per(p["min"]), "min_pct": _r(p["share"] * 100),
            "pts": per(p["pts"]), "reb": per(p["reb"]), "ast": per(p["ast"]),
            "stl": per(p["stl"]), "blk": per(p["blk"]), "tov": per(p["tov"]),
            "ts": _r(100 * _div(p["pts"], 2 * tsa(p))) if tsa(p) else None,
            "efg": _r(100 * _div(p["fgm"] + 0.5 * p["tpm"], p["fga"])) if p["fga"] else None,
            "fg3": _r(100 * _div(p["tpm"], p["tpa"])) if p["tpa"] else None,
            "fg3a": per(p["tpa"]),
            "ft": _r(100 * _div(p["ftm"], p["fta"])) if p["fta"] else None,
            "metrics": metrics,
            "score": _r(sum(zs) / len(zs), 3) if p["eligible"] and zs else None,
            "n_metrics": len(zs) if p["eligible"] else 0,
            "eligible": p["eligible"],
        })
    scored = sorted((p for p in out if p["score"] is not None), key=lambda p: -p["score"])
    for i, p in enumerate(scored, 1):
        p["rank"] = i
    for p in out:
        p.setdefault("rank", None)
    return out


# ------------------------------------------------------------------ fetching & writing

def fetch(season: int, session: requests.Session | None = None) -> list[dict]:
    """Pages sorted by minutes per game, until a page ends below STOP_MPG."""
    rows: list[dict] = []
    page, pages = 1, 1
    while page <= min(pages, MAX_PAGES):
        raw = fetch_bytes(URL.format(page=page, season=season), session)
        if page == 1:
            pages = page_count(raw)
        batch = parse(raw)
        rows += batch
        if not batch or (batch[-1]["min"] / max(batch[-1]["games"], 1)) < STOP_MPG:
            break
        page += 1
    if len(rows) < 500:
        raise ValueError(f"espn players: only {len(rows)} players")
    return rows


def _load(season: int, today: dt.date, cache_dir: Path, session) -> tuple[list[dict], str]:
    """Fresh ESPN rows, else the saved copy up to STALE_DAYS old."""
    cache = cache_dir / CACHE_NAME
    try:
        rows = fetch(season, session)
        cache_dir.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"date": today.isoformat(), "rows": rows}))
        return rows, "ok"
    except Exception as exc:  # noqa: BLE001 - fall back to the saved copy
        if cache.exists():
            saved = json.loads(cache.read_text())
            day = dt.date.fromisoformat(saved["date"])
            if (today - day).days <= STALE_DAYS:
                log.warning("espn players failed (%s); using the copy from %s", exc, day)
                return saved["rows"], f"stale ({day.isoformat()})"
        raise


def write(players: list[dict], site_data: Path, as_of: str, season: int, sources: dict) -> None:
    top = sorted((p for p in players if p["rank"]), key=lambda p: p["rank"])[:TOP_N]
    eligible = sum(1 for p in players if p["eligible"])
    doc = {
        "as_of": as_of, "season": season, "eligible": eligible, "min_share": MIN_SHARE,
        "sources": sources,
        "metrics": [{"key": k, "label": v[0], "desc": v[1], "source": v[2]} for k, v in METRICS.items()],
        "top": top,
    }
    (site_data / "players.json").write_text(json.dumps(doc, separators=(",", ":"), ensure_ascii=False))
    by_team: dict[str, list[dict]] = {}
    for p in players:
        if (p["min_pct"] or 0) >= ROSTER_MIN_SHARE * 100:
            by_team.setdefault(p["team_id"], []).append(p)
    team_dir = site_data / "team"
    for tid, roster in by_team.items():
        path = team_dir / f"{tid}.json"
        doc_t = json.loads(path.read_text()) if path.exists() else {"as_of": as_of}
        doc_t["players"] = sorted(roster, key=lambda p: -(p["min_pct"] or 0))
        team_dir.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(doc_t, separators=(",", ":"), ensure_ascii=False))


def team_games_played(team_dir: Path) -> dict[str, int]:
    """Games played per team, from the team files team_details just wrote."""
    out = {}
    for path in team_dir.glob("*.json"):
        try:
            out[path.stem] = int(json.loads(path.read_text()).get("games_played") or 0)
        except (OSError, ValueError):
            continue
    return out


def run(season: int, today: dt.date, crosswalk, site_data: Path, cache_dir: Path,
        session: requests.Session | None = None, fixtures: Path | None = None) -> dict[str, Any]:
    """Build and write player ratings; never fails the daily run."""
    try:
        team_games = team_games_played(site_data / "team")
        if not team_games:
            raise ValueError("no team files (team details failed), so team minutes are unknown")
        if fixtures:
            path = next(fixtures.glob("espn_players*"))
            raw = path.read_bytes()
            rows, status = parse(gzip.decompress(raw) if path.suffix == ".gz" else raw), "ok"
        else:
            rows, status = _load(season, today, cache_dir, session)
        players = build(rows, crosswalk.teams, team_games)
        sources = {"espn": status}
        write(players, site_data, today.isoformat(), season, sources)
        n_elig = sum(1 for p in players if p["eligible"])
        log.info("players: %d rated, %d eligible (%s)", len(players), n_elig, status)
        return {"status": "ok", "players": len(players), "eligible": n_elig, **sources}
    except Exception as exc:  # noqa: BLE001 - extras never fail the run
        log.error("players failed: %s: %s", type(exc).__name__, exc)
        return {"status": "failed", "error": f"{type(exc).__name__}: {exc}"}
