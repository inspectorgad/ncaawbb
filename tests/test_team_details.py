import pandas as pd
import pytest

from ncaawbb import schedule, team_details
from ncaawbb.crosswalk import Crosswalk

TEAMS = pd.DataFrame({"team_id": ["a", "b"], "name": ["A", "B"]})


def box(**kw):
    base = {k: 0 for k in schedule.BOX_STATS}
    return base | kw


def game(gid, date, home, away, hp=None, ap=None, neutral=False, conf=False, hbox=None, abox=None,
         poss=70.0, away_name=None):
    final = hp is not None
    return {
        "id": gid, "date": date, "home": home, "away": away,
        "home_name": home.upper() if home else "Home U", "away_name": away_name or (away.upper() if away else "Visitors"),
        "neutral": neutral, "conf": conf, "status": "final" if final else "scheduled",
        "home_pts": hp, "away_pts": ap, "poss": poss if final else None,
        "box": {"home": hbox, "away": abox} if final and hbox else None,
    }


def test_stats_and_four_factors_from_box_scores():
    a = box(fgm=25, fga=60, tpm=5, tpa=20, ftm=10, fta=15, oreb=10, dreb=25, reb=35, ast=15, stl=8, blk=4, tov=14, pts=65)
    b = box(fgm=20, fga=55, tpm=4, tpa=16, ftm=12, fta=16, oreb=8, dreb=20, reb=28, ast=10, stl=6, blk=2, tov=18, pts=56)
    out = team_details.build([game("1", "2026-11-10", "a", "b", 65, 56, hbox=a, abox=b, poss=70.0)], TEAMS)
    ff = {f["key"]: f for f in out["a"]["four_factors"]}
    assert ff["efg"]["off"] == pytest.approx(round(100 * 27.5 / 60, 1))
    assert ff["tov"]["off"] == pytest.approx(20.0) and ff["tov"]["def"] == pytest.approx(round(100 * 18 / 70, 1))
    assert ff["orb"]["off"] == pytest.approx(round(100 * 10 / 30, 1))
    assert ff["ftr"]["off"] == pytest.approx(25.0)
    stats = {s["key"]: s for s in out["a"]["stats"]}
    assert stats["ppg"]["team"] == 65 and stats["ppg"]["opp"] == 56
    assert stats["ts_pct"]["team"] == pytest.approx(round(100 * 65 / (2 * (60 + 0.44 * 15)), 1))
    assert stats["ppg"]["team_rank"] == 1 and stats["ppg"]["opp_rank"] == 1  # fewer points allowed than B
    assert out["a"]["pace"]["value"] == 70.0


def test_non_d1_games_are_logged_but_not_in_stats():
    games = [
        game("1", "2026-11-03", "a", None, 99, 30, hbox=box(pts=99, fga=80, fgm=45), abox=box(pts=30, fga=60, fgm=12),
             away_name="Hannibal-La Grange"),
        game("2", "2026-11-12", "a", "b"),  # not played yet
    ]
    out = team_details.build(games, TEAMS)
    assert out["a"]["games_played"] == 1 and out["a"]["stat_games"] == 0
    first, second = out["a"]["games"]
    assert first["opp"] is None and first["opp_name"] == "Hannibal-La Grange" and first["result"] == "W"
    assert second["status"] == "scheduled" and second["result"] is None and second["site"] == "H"
    assert out["b"]["games"][0]["site"] == "A"


def test_dates_are_kept_as_eastern_dates():
    """Torvik gives the Eastern calendar date; a late tip-off must not move to the next day."""
    out = team_details.build([game("1", "2026-11-18", "a", "b", neutral=True)], TEAMS)
    g = out["a"]["games"][0]
    assert g["date"] == "2026-11-18" and g["start"] is None and g["site"] == "N"


def test_fixture_build():
    import gzip
    from pathlib import Path

    raw = gzip.decompress((Path(__file__).parent / "fixtures" / "sked_torvik_2027.csv.gz").read_bytes())
    cw = Crosswalk.load()
    games = schedule.resolve(schedule.parse(raw), cw)
    out = team_details.build(games, cw.teams)
    assert len(out) == 363
    sc = out["south-carolina"]
    assert sc["games_played"] == 9 and len(sc["four_factors"]) == 4
    efg = next(f for f in sc["four_factors"] if f["key"] == "efg")
    assert 40 < efg["off"] < 70 and efg["off_rank"] <= 50
    assert all(g["opp"] is None or g["opp"] in out for g in sc["games"])


def test_schedule_falls_back_to_a_recent_saved_copy(tmp_path, monkeypatch):
    import datetime as dt
    import gzip
    from pathlib import Path

    from ncaawbb.fetching import FetchError

    raw = gzip.decompress((Path(__file__).parent / "fixtures" / "sked_torvik_2027.csv.gz").read_bytes())
    day = dt.date(2026, 12, 1)
    monkeypatch.setattr(schedule, "fetch_raw", lambda url, session=None: raw)
    _, status = schedule.load(2027, day, tmp_path)
    assert status == "ok"

    def refuse(url, session=None):
        raise FetchError("403")

    monkeypatch.setattr(schedule, "fetch_raw", refuse)
    games, status = schedule.load(2027, day + dt.timedelta(days=2), tmp_path)
    assert status == "stale (2026-12-01)" and len(games) > 5000
    with pytest.raises(FetchError):
        schedule.load(2027, day + dt.timedelta(days=4), tmp_path)


def test_a_failed_schedule_download_is_not_retried_in_the_same_run(monkeypatch):
    from ncaawbb.fetching import FetchError

    calls = []

    def refuse(url, session=None):
        calls.append(url)
        raise FetchError("403")

    monkeypatch.setattr(schedule, "fetch_bytes", refuse)
    monkeypatch.setattr(schedule, "_memo", {})
    for _ in range(2):  # the in-house rating, then the team pages
        with pytest.raises(FetchError):
            schedule.fetch_raw("https://barttorvik.com/ncaaw/2027_super_sked.csv")
    assert len(calls) == 1
