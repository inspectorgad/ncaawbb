import datetime as dt
import json

import pandas as pd
import pytest

from ncaawbb import EASTERN, pipeline, predictions


@pytest.fixture
def model():
    table = pd.DataFrame(
        {"adj_o": [115.0, 100.0, 105.0], "adj_d": [95.0, 110.0, 105.0], "tempo": [70.0, 66.0, 68.0]},
        index=["good", "bad", "avg"],
    )
    return predictions.Model(table, {"home_court": 3.0, "margin_sd": 11.0})


def game(gid, home, away, date, status="scheduled", hp=None, ap=None, neutral=False):
    return {"id": gid, "date": date, "home": home, "away": away, "home_name": str(home), "away_name": str(away),
            "neutral": neutral, "conf": False, "status": status, "home_pts": hp, "away_pts": ap}


def et(y, m, d, h):
    return dt.datetime(y, m, d, h, tzinfo=EASTERN)


def test_better_team_is_favored_and_home_court_counts(model):
    neutral = model.predict("good", "bad", neutral=True)
    home = model.predict("good", "bad", neutral=False)
    assert neutral["p"] > 0.9 and neutral["h"] > neutral["a"]
    assert home["h"] - home["a"] == pytest.approx(neutral["h"] - neutral["a"] + 3.0, abs=0.15)
    flipped = model.predict("bad", "good", neutral=True)
    assert flipped["p"] == pytest.approx(1 - neutral["p"], abs=0.002)


def test_margin_scale_stretches_the_gap_not_the_total(model):
    wide = predictions.Model(model.ratings, {"home_court": 3.0, "margin_sd": 11.0, "margin_scale": 1.5})
    a, b = model.predict("good", "bad", True), wide.predict("good", "bad", True)
    assert b["h"] - b["a"] == pytest.approx(1.5 * (a["h"] - a["a"]), abs=0.15)
    assert b["h"] + b["a"] == pytest.approx(a["h"] + a["a"], abs=0.15)


def test_even_teams_at_neutral_site_are_a_coin_flip(model):
    assert model.predict("avg", "avg", neutral=True)["p"] == pytest.approx(0.5)


def test_freeze_rule():
    assert predictions.can_predict("2026-11-21", et(2026, 11, 20, 23))
    assert predictions.can_predict("2026-11-21", et(2026, 11, 21, 6))       # morning run on game day
    assert not predictions.can_predict("2026-11-21", et(2026, 11, 21, 11))  # backup run: frozen
    assert not predictions.can_predict("2026-11-20", et(2026, 11, 21, 6))


def test_prediction_freezes_on_game_day_and_is_graded(model):
    entries = predictions.update({}, [game(9, "good", "bad", "2026-11-21")], model, et(2026, 11, 21, 6), "2026-11-21")
    key = predictions.game_key("2026-11-21", "good", "bad")
    made = dict(entries[key])
    assert made["date"] == "2026-11-21" and made["made"] == "2026-11-21"

    # ratings change after the cut-off: the stored prediction must not move
    other = predictions.Model(model.ratings.assign(adj_o=[100.0, 115.0, 105.0]))
    entries = predictions.update(entries, [game(9, "good", "bad", "2026-11-21")], other, et(2026, 11, 21, 11), "2026-11-21")
    assert entries[key] == made
    entries = predictions.update(entries, [game(9, "good", "bad", "2026-11-21", "final", 80, 70)], other,
                                 et(2026, 11, 22, 6), "2026-11-22")
    assert {k: v for k, v in entries[key].items() if k != "final"} == made
    assert entries[key]["final"] == [80, 70]


def test_past_and_non_d1_games_are_never_predicted(model):
    now = et(2026, 11, 21, 6)
    games = [game(1, "good", "bad", "2026-11-20", "final", 80, 70),
             game(2, "good", "bad", "2026-11-20"),          # missed date, no score yet
             game(3, "good", None, "2026-11-22")]           # non-D1 opponent
    assert predictions.update({}, games, model, now, "2026-11-21") == {}


def test_record_and_calibration():
    entries = {
        "1": {"date": "2026-11-18", "home": "a", "away": "b", "h": 75, "a": 65, "p": 0.82, "final": [70, 60]},
        "2": {"date": "2026-11-19", "home": "a", "away": "b", "h": 70, "a": 72, "p": 0.45, "final": [80, 70]},
        "3": {"date": "2026-11-19", "home": "a", "away": "b", "h": 60, "a": 70, "p": 0.18, "final": [60, 70]},
        "4": {"date": "2026-11-20", "home": "a", "away": "b", "h": 70, "a": 60, "p": 0.8},  # not played yet
    }
    rec = predictions.summary(entries, "2026-11-20")
    assert rec["overall"] == {"games": 3, "correct": 2, "pct": 0.667}
    assert rec["margin_error"] == pytest.approx((0 + 12 + 0) / 3, abs=0.05)
    by_range = {c["range"]: c for c in rec["calibration"]}
    assert by_range["80–90%"] == {"range": "80–90%", "games": 2, "expected": 0.82, "actual": 1.0}
    assert by_range["50–60%"]["actual"] == 0.0


def test_team_view_is_from_each_side():
    entries = {"5": {"date": "2026-11-19", "home": "a", "away": "b", "h": 75.4, "a": 65.2, "p": 0.8,
                     "final": [60, 70]}}
    view = predictions.team_view(entries)
    assert view["a"]["5"] == {"score": "75-65", "win": 0.8, "correct": False}
    assert view["b"]["5"] == {"score": "65-75", "win": 0.2, "correct": False}


def test_pipeline_writes_games_and_team_predictions(fixtures_dir, tmp_path):
    paths = pipeline.Paths(cache=tmp_path / "cache", site_data=tmp_path / "site", raw=None)
    pipeline.run(fixtures=fixtures_dir, paths=paths, today=dt.date(2026, 12, 1))
    site = tmp_path / "site"
    body = json.loads((site / "games.json").read_text())
    assert body["model"] == {"home_court": 2.6, "margin_sd": 12.0, "margin_scale": 1.5}
    predicted = [g for g in body["games"] if "pred" in g]
    assert predicted and all(g["date"] >= "2026-12-01" for g in predicted)  # 6 AM ET run: today's games too
    assert all(g.get("home") and g.get("away") for g in predicted)
    assert json.loads((site / "history" / "predictions.json").read_text())["season"] == 2027
    sc = json.loads((site / "team" / "south-carolina.json").read_text())
    upcoming = [g for g in sc["games"] if g["status"] == "scheduled" and g["opp"] and g["date"] >= "2026-12-01"]
    week = [g for g in upcoming if g["date"] <= "2026-12-08"]
    assert week and all(g["pred"] and 0 <= g["pred"]["win"] <= 1 for g in week)
    assert all(g["pred"] is None for g in upcoming if g["date"] > "2026-12-08")  # beyond the next week
    meta = json.loads((site / "meta.json").read_text())
    assert meta["team_details"]["predictions"]["status"] == "ok"


def test_calibrate_estimates(fixtures_dir):
    from ncaawbb.tools import calibrate
    import gzip
    from ncaawbb import schedule
    from ncaawbb.crosswalk import Crosswalk

    games = schedule.resolve(schedule.parse(gzip.decompress((fixtures_dir / "sked_torvik_2027.csv.gz").read_bytes())),
                             Crosswalk.load())
    # a model where everyone is equal: no signal, so the fit is all home court and noise
    ids = Crosswalk.load().teams["team_id"]
    flat = pd.DataFrame({"adj_o": 100.0, "adj_d": 100.0, "tempo": 70.0}, index=ids)
    r = calibrate.estimate(games, predictions.Model(flat))
    assert r["games"] > 1000 and r["home_court"] > 0 and r["margin_sd"] > 10


def test_missing_tempo_uses_the_d1_average():
    table = pd.DataFrame({"adj_o": [110.0, 100.0], "adj_d": [95.0, 105.0], "tempo": [float("nan")] * 2},
                         index=["x", "y"])
    m = predictions.Model(table)
    assert m.has("x") and (m.ratings["tempo"] == predictions.DEFAULT_TEMPO).all()
    assert m.predict("x", "y", neutral=True)["p"] > 0.5


def test_same_game_from_two_schedule_sources_is_one_entry(model):
    """Torvik's file and the ESPN backup give a game different ids, and may list a
    neutral-site game's teams the other way round: still one prediction, graded right."""
    now = et(2026, 12, 6, 6)
    torvik = game("LindenwoodColorado St.12-7", "good", "bad", "2026-12-07", neutral=True)
    espn = game("espn-401", "bad", "good", "2026-12-07", neutral=True)
    entries = predictions.update({}, [torvik], model, now, "2026-12-06")
    entries = predictions.update(entries, [espn], model, now, "2026-12-06")
    assert len(entries) == 1
    e = next(iter(entries.values()))
    final = game("espn-401", "bad", "good", "2026-12-07", "final", 60, 75, neutral=True)  # bad 60, good 75
    predictions.update(entries, [final], model, et(2026, 12, 8, 6), "2026-12-08")
    assert e["final"] == ([75, 60] if e["home"] == "good" else [60, 75])
    row = predictions.site_games([final], entries)[0]
    assert row["pred"]["p"] < 0.5  # from the listed home team's (bad's) side


def test_only_the_next_week_is_predicted(model):
    now = et(2026, 12, 6, 6)
    games = [game(1, "good", "bad", "2026-12-13"), game(2, "good", "bad", "2026-12-14")]
    entries = predictions.update({}, games, model, now, "2026-12-06")
    assert [e["date"] for e in entries.values()] == ["2026-12-13"]


def test_old_logs_are_rekeyed_and_duplicates_merged(tmp_path):
    log = {"season": 2027, "games": {
        "espn-1": {"date": "2026-12-01", "home": "a", "away": "b", "h": 70, "a": 60, "p": 0.8, "final": [70, 61]},
        "Ab12-1": {"date": "2026-12-01", "home": "b", "away": "a", "h": 60, "a": 70, "p": 0.2},
    }}
    path = tmp_path / "predictions.json"
    path.write_text(json.dumps(log))
    entries = predictions.load_log(path, 2027)
    assert list(entries) == [predictions.game_key("2026-12-01", "a", "b")]
    assert entries[predictions.game_key("2026-12-01", "a", "b")]["final"] == [70, 61]
