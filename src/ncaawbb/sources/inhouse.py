"""In-house rating: opponent- and site-adjusted scoring, fit to this season's games.

Built from BartTorvik's women's schedule file (see ncaawbb.schedule), using
every completed game between two D1 teams. When Torvik is unreachable and no
recent copy is saved, ESPN's scores are used instead; they have no
possession counts, so every game is taken to have schedule.ASSUMED_POSS. For each game, each team's points
per 100 possessions is modelled as

    points per 100 = average + offense(team) + defense(opponent) +/- home/2

where `defense` is points allowed above average (lower is better) and the
home team gets +home/2, the away team -home/2 (nothing at neutral sites).
Each team's offense and defense are its conference's average plus its own
deviation. Both are fit by ridge regression: the penalty pulls a team toward
its conference early in the season (few games) and fades as games build up.

Outputs per team: rating = offense - defense (net points per 100 possessions,
like an efficiency margin), adj_o, adj_d, and sos (average rating of the D1
opponents played so far). It is one predictive input next to the external
ratings, with a lower weight, and never the only input.
"""

from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd
import requests

from .. import schedule
from .base import Source

LAMBDA_TEAM = 2.5   # shrinkage of a team toward its conference (in game-observations)
LAMBDA_CONF = 1.0   # shrinkage of a conference toward the D1 average


def fit(games: list[dict]) -> pd.DataFrame:
    """Torvik-named games -> one row per D1 team (see module docstring)."""
    conf: dict[str, str] = {}
    for g in games:
        if g["d1_1"]:
            conf.setdefault(g["team1"], g["conf1"] or "?")
        if g["d1_2"]:
            conf.setdefault(g["team2"], g["conf2"] or "?")
    teams = sorted(conf)
    confs = sorted(set(conf.values()))
    ti = {t: i for i, t in enumerate(teams)}
    ci = {c: i for i, c in enumerate(confs)}
    n_t, n_c = len(teams), len(confs)
    # columns: [avg, home, off_team..., def_team..., off_conf..., def_conf...]
    OFF_T, DEF_T = 2, 2 + n_t
    OFF_C, DEF_C = 2 + 2 * n_t, 2 + 2 * n_t + n_c
    n_cols = 2 + 2 * n_t + 2 * n_c

    played = [g for g in games if g["played"] and g["d1_1"] and g["d1_2"] and (g["poss"] or 0) > 0]
    rows, y = [], []
    for g in played:
        site = 0.0 if g["neutral"] else 1.0
        for team, opp, pts, sign in ((g["team2"], g["team1"], g["pts2"], 1.0), (g["team1"], g["team2"], g["pts1"], -1.0)):
            x = np.zeros(n_cols)
            x[0] = 1.0
            x[1] = sign * site / 2
            x[OFF_T + ti[team]] = 1.0
            x[OFF_C + ci[conf[team]]] = 1.0
            x[DEF_T + ti[opp]] = 1.0
            x[DEF_C + ci[conf[opp]]] = 1.0
            rows.append(x)
            y.append(100.0 * pts / g["poss"])
    # ridge penalty rows (target 0)
    for start, count, lam in ((OFF_T, n_t, LAMBDA_TEAM), (DEF_T, n_t, LAMBDA_TEAM),
                              (OFF_C, n_c, LAMBDA_CONF), (DEF_C, n_c, LAMBDA_CONF)):
        for k in range(count):
            x = np.zeros(n_cols)
            x[start + k] = np.sqrt(lam)
            rows.append(x)
            y.append(0.0)
    if not played:
        raise ValueError("inhouse: no completed D1-vs-D1 games yet")
    beta, *_ = np.linalg.lstsq(np.vstack(rows), np.array(y), rcond=None)
    avg = beta[0]
    off = np.array([beta[OFF_T + ti[t]] + beta[OFF_C + ci[conf[t]]] for t in teams])
    dfn = np.array([beta[DEF_T + ti[t]] + beta[DEF_C + ci[conf[t]]] for t in teams])
    out = pd.DataFrame({"source_name": teams, "adj_o": avg + off, "adj_d": avg + dfn})
    out["rating"] = out["adj_o"] - out["adj_d"]

    # schedule strength: mean rating of D1 opponents faced so far
    rating = dict(zip(out["source_name"], out["rating"]))
    opps: dict[str, list[float]] = {t: [] for t in teams}
    n_games = {t: 0 for t in teams}
    for g in played:
        opps[g["team1"]].append(rating[g["team2"]])
        opps[g["team2"]].append(rating[g["team1"]])
        n_games[g["team1"]] += 1
        n_games[g["team2"]] += 1
    out["sos"] = [float(np.mean(opps[t])) if opps[t] else np.nan for t in teams]
    out["games"] = [n_games[t] for t in teams]
    out["rating_rank"] = out["rating"].rank(ascending=False, method="min")
    out["adj_o_rank"] = out["adj_o"].rank(ascending=False, method="min")
    out["adj_d_rank"] = out["adj_d"].rank(ascending=True, method="min")
    out["sos_rank"] = out["sos"].rank(ascending=False, method="min")
    return out.sort_values("rating_rank").reset_index(drop=True)


class Inhouse(Source):
    name = "inhouse"
    raw_extension = "csv"
    fixture_name = "sked"  # tests/fixtures/sked_torvik_<season>.csv.gz

    def fetch(self, session: requests.Session | None = None) -> bytes:
        # shared with the team pages; falls back to Torvik's saved copy, then ESPN's scores
        raw, status = schedule.get_raw(self.url_template, self.season, session)
        self.note = None if status == "ok" else (
            "ESPN scores (Torvik unreachable; pace assumed)" if status == "espn backup"
            else f"Torvik's schedule from {status[7:-1]}" if status.startswith("stale")
            else f"manual upload from {status[8:-1]}" if status.startswith("manual") else status)
        return raw

    @staticmethod
    def parse(raw: bytes) -> pd.DataFrame:
        return fit(schedule.parse_any(raw))

    @staticmethod
    def data_through(raw: bytes, today: dt.date) -> dt.date | None:
        dates = [g["date"] for g in schedule.parse_any(raw) if g["played"]]
        return dt.date.fromisoformat(max(dates)) if dates else None
