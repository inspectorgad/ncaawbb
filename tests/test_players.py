import gzip
import json

import pandas as pd
import pytest

from ncaawbb import players
from ncaawbb.crosswalk import Crosswalk

TEAMS = pd.DataFrame({"team_id": ["a", "b"], "espn_id": ["1", "2"]})


def row(pid, team, games=10, minutes=300, pts=150, fgm=55, fga=120, tpm=10, tpa=30, ftm=30, fta=40,
        reb=60, ast=30, tov=20, stl=10, blk=5, pf=20):
    return {"id": pid, "name": f"P{pid}", "espn_team_id": team, "pos": "G", "games": games, "min": minutes,
            "pts": pts, "fgm": fgm, "fga": fga, "tpm": tpm, "tpa": tpa, "ftm": ftm, "fta": fta, "reb": reb,
            "ast": ast, "tov": tov, "stl": stl, "blk": blk, "pf": pf}


def test_metrics_and_eligibility():
    rows = [row("1", "1", minutes=300, pts=200), row("2", "1", minutes=100), row("3", "2", minutes=320, stl=30),
            row("4", "99", minutes=400)]  # team 99 is not D1
    out = {p["id"]: p for p in players.build(rows, TEAMS, {"a": 10, "b": 10})}
    assert set(out) == {"1", "2", "3"}
    assert out["1"]["min_pct"] == 75.0 and out["1"]["eligible"]
    assert not out["2"]["eligible"] and out["2"]["rank"] is None and out["2"]["score"] is None
    p1 = out["1"]
    gmsc = 200 + 0.4 * 55 - 0.7 * 120 - 0.4 * 10 + 0.4 * 60 + 10 + 0.7 * 30 + 0.7 * 5 - 0.4 * 20 - 20
    assert p1["metrics"]["gmsc40"]["value"] == pytest.approx(round(gmsc * 40 / 300, 2))
    assert p1["metrics"]["stk40"]["value"] == pytest.approx(round(15 * 40 / 300, 2))
    # same shots, more points -> better scoring value than the average eligible player
    assert p1["metrics"]["sv40"]["value"] > 0 > out["3"]["metrics"]["sv40"]["value"]
    assert p1["ts"] == pytest.approx(round(100 * 200 / (2 * (120 + 0.44 * 40)), 1))
    assert {p["rank"] for p in out.values() if p["eligible"]} == {1, 2}


def test_parse_rejects_a_changed_layout():
    with pytest.raises(ValueError, match="missing fields"):
        players.parse(json.dumps({"categories": [{"name": "general", "names": ["gamesPlayed"]}], "athletes": []}).encode())


def test_fixture_page(fixtures_dir):
    raw = gzip.decompress((fixtures_dir / "espn_players_2027.json.gz").read_bytes())
    rows = players.parse(raw)
    assert len(rows) == 1000 and players.page_count(raw) == 8
    cw = Crosswalk.load()
    built = players.build(rows, cw.teams, {t: 8 for t in cw.teams["team_id"]})
    assert len(built) > 700  # non-D1 players dropped
    top = min((p for p in built if p["rank"]), key=lambda p: p["rank"])
    assert top["score"] > 1.5 and top["n_metrics"] == 3


def test_fetch_stops_once_minutes_drop(monkeypatch):
    pages = []

    def page(n, mpg):
        names = {cat: list(fields) for cat, fields in players.STAT_FIELDS.items()}
        ath = []
        for i in range(300):
            vals = {cat: [0.0] * len(f) for cat, f in names.items()}
            vals["general"][names["general"].index("gamesPlayed")] = 10.0
            vals["general"][names["general"].index("minutes")] = 10.0 * (mpg if i == 299 else 30)
            ath.append({"athlete": {"id": f"{n}-{i}", "teamId": "1"},
                        "categories": [{"name": c, "values": v} for c, v in vals.items()]})
        return json.dumps({"pagination": {"pages": 8},
                           "categories": [{"name": c, "names": f} for c, f in names.items()], "athletes": ath}).encode()

    def fake(url, session=None):
        pages.append(url)
        n = len(pages)
        return page(n, 25 if n < 3 else 8)

    monkeypatch.setattr(players, "fetch_bytes", fake)
    rows = players.fetch(2027)
    assert len(pages) == 3 and len(rows) == 900
    assert "sort=general.avgMinutes" in pages[0] and "page=3" in pages[2]
