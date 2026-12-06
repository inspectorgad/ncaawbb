import datetime as dt
import json

import pandas as pd
import pytest

from ncaawbb import pipeline
from ncaawbb.fetching import FetchError, fetch_bytes
from ncaawbb.schema import to_long

TODAY = dt.date(2026, 12, 1)  # the day the fixtures were saved


def make_paths(tmp_path):
    return pipeline.Paths(cache=tmp_path / "cache", site_data=tmp_path / "site", raw=None)


def copy_fixtures(src, dst, drop=()):
    dst.mkdir()
    for f in src.iterdir():
        if not any(f.name.startswith(d) for d in drop):
            (dst / f.name).write_bytes(f.read_bytes())
    return dst


def test_offline_run(fixtures_dir, tmp_path):
    paths = make_paths(tmp_path)
    table, statuses = pipeline.run(fixtures=fixtures_dir, paths=paths, today=TODAY)
    status = {s.source: s.status for s in statuses}
    assert status == {
        "torvik": "ok", "warrennolan_elo": "ok", "inhouse": "ok", "warrennolan": "ok",
        # saved NCAA page is last season's final NET: skipped, not failed
        "ncaa_net": "not_current",
        "warrennolan_polls": "ok",
    }
    assert len(table) == 363
    assert (table["pred_n"] == 3).all()   # Torvik, Warren Nolan ELO, in-house
    assert (table["res_n"] == 2).all()    # Warren Nolan NET + Torvik WAB

    latest = json.loads((paths.site_data / "latest.json").read_text())
    assert latest["as_of"] == TODAY.isoformat() and len(latest["teams"]) == 363
    top = latest["teams"][0]
    assert top["id"] == "south-carolina" and top["pred"]["rank"] == 1
    assert set(top["stats"]) == {"adj_em", "adj_o", "adj_d", "tempo", "sos"}
    assert {"torvik", "warrennolan_elo", "inhouse", "warrennolan", "warrennolan_polls"} == set(top["sources"])
    assert top["sources"]["warrennolan_polls"]["ap_rank"] == 1
    assert top["record"] == "9-0"
    assert top["proj"]["seed"] == 1
    assert sum(1 for t in latest["teams"] if (t["proj"] or {}).get("seed")) == 68

    sc = json.loads((paths.site_data / "team" / "south-carolina.json").read_text())
    assert sc["games_played"] == 9 and len(sc["four_factors"]) == 4
    assert len(list((paths.site_data / "team").glob("*.json"))) == 363

    meta = json.loads((paths.site_data / "meta.json").read_text())
    assert meta["team_details"]["status"] == "ok" and meta["team_details"]["schedule"] == "ok"
    assert meta["players"]["status"] == "ok" and meta["players"]["espn"] == "ok"
    assert len(json.loads((paths.site_data / "players.json").read_text())["top"]) == 50
    assert sc["players"] and sc["players"][0]["team_id"] == "south-carolina"
    assert meta["weights"]["trim_min_inputs"] == 4
    history = json.loads((paths.site_data / "history" / f"{TODAY}.json").read_text())
    assert history["fields"][0] == "pred_rank" and len(history["teams"]) == 363
    assert json.loads((paths.site_data / "history" / "index.json").read_text()) == [TODAY.isoformat()]
    assert (paths.cache / "torvik.csv").exists()
    assert not (paths.cache / "ncaa_net.csv").exists()


def test_broken_source_falls_back_to_recent_cache(fixtures_dir, tmp_path):
    paths = make_paths(tmp_path)
    pipeline.run(fixtures=fixtures_dir, paths=paths, today=TODAY)  # fills the cache

    broken = copy_fixtures(fixtures_dir, tmp_path / "fx", drop=("torvik",))
    (broken / "torvik_broken.csv").write_text("rank,team\n1,Kansas\n")
    _, statuses = pipeline.run(fixtures=broken, paths=paths, today=TODAY + dt.timedelta(days=2))
    torvik = next(s for s in statuses if s.source == "torvik")
    assert torvik.status == "stale" and torvik.data_date == TODAY.isoformat()
    assert "missing columns" in torvik.error

    # too old: dropped instead
    _, statuses = pipeline.run(fixtures=broken, paths=paths, today=TODAY + dt.timedelta(days=4))
    assert next(s for s in statuses if s.source == "torvik").status == "failed"


def test_main_exit_code(fixtures_dir, tmp_path, monkeypatch):
    paths = make_paths(tmp_path)
    fresh_paths = pipeline.Paths
    monkeypatch.setattr(pipeline, "Paths", lambda: paths)
    assert pipeline.main(["--fixtures", str(fixtures_dir), "--date", "2026-12-01"]) == 0
    broken = copy_fixtures(fixtures_dir, tmp_path / "fx", drop=("torvik", "warrennolan", "ncaa_net"))
    for name in ("torvik", "warrennolan", "ncaa_net"):
        (broken / f"{name}_broken.txt").write_text("nothing useful")
    # same cache dir: Torvik, Warren Nolan NET, ELO and polls run on saved data (stale), which is fine;
    # only ncaa_net (never saved) has nothing
    assert pipeline.main(["--fixtures", str(broken), "--date", "2026-12-02"]) == 0
    # empty cache: three sources with no data at all is too many
    fresh = fresh_paths(cache=tmp_path / "fresh" / "cache", site_data=tmp_path / "fresh" / "site", raw=None)
    monkeypatch.setattr(pipeline, "Paths", lambda: fresh)
    assert pipeline.main(["--fixtures", str(broken), "--date", "2026-12-02"]) == 1


def test_bot_check_page_is_a_fetch_error():
    class Resp:
        content = b"<html><title>Just a moment...</title></html>"

        def raise_for_status(self):
            pass

    class Session:
        def get(self, url, timeout, headers=None):
            return Resp()

    with pytest.raises(FetchError, match="bot check"):
        fetch_bytes("https://example.com", Session())


def _status_session(codes):
    """Fake session returning the given HTTP status codes in order."""
    import requests

    class Resp:
        def __init__(self, code):
            self.status_code, self.content = code, b"ok"

        def raise_for_status(self):
            if self.status_code >= 400:
                raise requests.HTTPError(f"{self.status_code} Client Error", response=self)

    class Session:
        calls = 0

        def get(self, url, timeout, headers=None):
            Session.calls += 1
            return Resp(codes.pop(0))

    return Session()


def test_torvik_403_is_retried(monkeypatch):
    from ncaawbb import fetching
    waits = []
    monkeypatch.setattr(fetching, "_sleep", waits.append)
    session = _status_session([403, 403, 200])
    assert fetch_bytes("https://barttorvik.com/ncaaw/2027_team_results.csv", session) == b"ok"
    assert waits == list(fetching.FORBIDDEN_RETRY_DELAYS)


def test_torvik_403_gives_up_after_retries(monkeypatch):
    from ncaawbb import fetching
    monkeypatch.setattr(fetching, "_sleep", lambda s: None)
    session = _status_session([403, 403, 403, 200])
    with pytest.raises(FetchError, match="403"):
        fetch_bytes("https://barttorvik.com/x.csv", session)
    assert session.calls == 3


def test_403_elsewhere_is_not_retried(monkeypatch):
    from ncaawbb import fetching
    monkeypatch.setattr(fetching, "_sleep", lambda s: pytest.fail("should not wait"))
    session = _status_session([403, 200])
    with pytest.raises(FetchError, match="403"):
        fetch_bytes("https://example.com/x", session)
    assert session.calls == 1


def test_to_long_keeps_rank_only_metrics():
    wide = pd.DataFrame({"team_id": ["a"], "source_name": ["A"], "rating": [5.0],
                         "rating_rank": [1], "sor_rank": [7]})
    long = to_long(wide, "x", "2026-11-18").set_index("metric")
    assert long.loc["rating", "rank"] == 1
    assert long.loc["sor_rank", "value"] == 7


@pytest.mark.live
def test_live_sources(tmp_path):
    _, statuses = pipeline.run(paths=make_paths(tmp_path))
    assert [s.source for s in statuses if s.status not in ("ok", "not_current")] == []


def test_missing_setup_is_not_a_failure(fixtures_dir, tmp_path, monkeypatch):
    """A source that raises NotConfigured (e.g. a missing API key) is reported, not failed."""
    from ncaawbb.fetching import NotConfigured
    from ncaawbb.sources import REGISTRY

    def no_key(self, session=None):
        raise NotConfigured("SOME_API_KEY is not set")

    monkeypatch.setattr(REGISTRY["torvik"], "fetch", no_key)
    cfg = pipeline.load_sources_config(today=TODAY)
    cfg["sources"] = {"torvik": cfg["sources"]["torvik"]}
    _, statuses = pipeline.collect(cfg, pipeline.Crosswalk.load(), TODAY, make_paths(tmp_path))
    assert statuses[0].status == "not_configured"


def test_history_index_lists_only_dates_across_runs(fixtures_dir, tmp_path):
    """Regression: the second run used to add "index" itself to index.json."""
    paths = make_paths(tmp_path)
    pipeline.run(fixtures=fixtures_dir, paths=paths, today=TODAY)
    pipeline.run(fixtures=fixtures_dir, paths=paths, today=TODAY + dt.timedelta(days=1))
    index = json.loads((paths.site_data / "history" / "index.json").read_text())
    assert index == ["2026-12-01", "2026-12-02"]


def test_fixture_lookup_keeps_similar_source_names_apart(fixtures_dir):
    assert pipeline.find_fixture(fixtures_dir, "warrennolan").name.startswith("warrennolan_2027")
    assert pipeline.find_fixture(fixtures_dir, "warrennolan_elo").name.startswith("warrennolan_elo")
    assert pipeline.find_fixture(fixtures_dir, "sked").name.startswith("sked_torvik")


def test_first_run_with_torvik_down_uses_the_espn_backup(fixtures_dir, tmp_path, monkeypatch):
    """The first live run: Torvik refuses everything and nothing is saved yet.

    The in-house rating, team pages, predictions and players must still work
    from ESPN's scores; only Torvik's own columns (Tempo, box-score stats) are empty.
    """
    import gzip

    from ncaawbb import players, schedule
    from ncaawbb.crosswalk import Crosswalk
    from ncaawbb.sources import REGISTRY

    cw = Crosswalk.load()
    espn_id = dict(zip(cw.teams["team_id"], cw.teams["espn_id"]))
    torvik_games = schedule.parse(gzip.decompress((fixtures_dir / "sked_torvik_2027.csv.gz").read_bytes()))
    names = pd.Series(sorted({g["team1"] for g in torvik_games} | {g["team2"] for g in torvik_games}))
    tid = dict(zip(names, cw.resolve("torvik", names).team_ids))
    to_espn = lambda name: espn_id.get(tid.get(name), f"x{abs(hash(name)) % 10**6}")  # noqa: E731
    events = {}
    for i, g in enumerate(torvik_games):
        events[str(i)] = {
            "id": str(i), "date": f"{g['date']}T17:00Z", "neutral": g["neutral"], "conf": g["conf"],
            "state": "post" if g["played"] else "pre", "completed": g["played"],
            "teams": [{"side": "home", "id": to_espn(g["team2"]), "name": g["team2"], "score": g["pts2"]},
                      {"side": "away", "id": to_espn(g["team1"]), "name": g["team1"], "score": g["pts1"]}],
        }
    espn_raw = json.dumps({"source": "espn", "season": 2027, "events": events}).encode()

    def refuse(*a, **k):
        raise FetchError("403 Client Error: Forbidden")

    pages = {name: (fixtures_dir / f).read_bytes() for name, f in {
        "warrennolan": "warrennolan_2027_net.html.gz", "warrennolan_elo": "warrennolan_elo_2027.html.gz",
        "ncaa_net": "ncaa_net.html.gz", "warrennolan_polls": "warrennolan_polls_2027.html.gz"}.items()}
    for name, raw in pages.items():
        monkeypatch.setattr(REGISTRY[name], "fetch", lambda self, session=None, raw=raw: gzip.decompress(raw))
    monkeypatch.setattr(REGISTRY["torvik"], "fetch", refuse)
    monkeypatch.setattr(schedule, "fetch_raw", refuse)
    monkeypatch.setattr(schedule, "fetch_espn", lambda *a, **k: espn_raw)
    monkeypatch.setattr(players, "fetch", lambda season, session=None: players.parse(
        gzip.decompress((fixtures_dir / "espn_players_2027.json.gz").read_bytes())))

    paths = make_paths(tmp_path)
    table, statuses = pipeline.run(paths=paths, today=TODAY)
    status = {s.source: s for s in statuses}
    assert status["torvik"].status == "failed"
    assert status["inhouse"].status == "ok" and "ESPN" in status["inhouse"].note
    assert (table["pred_n"] == 2).all()                       # ELO + in-house
    assert table["adj_o"].notna().all() and table["sos_rank"].notna().all()  # from the in-house rating
    assert table["tempo"].isna().all()                        # Torvik only
    meta = json.loads((paths.site_data / "meta.json").read_text())
    assert meta["team_details"]["schedule"] == "espn backup"
    assert meta["team_details"]["predictions"]["status"] == "ok"
    assert meta["players"]["status"] == "ok"
    sc = json.loads((paths.site_data / "team" / "south-carolina.json").read_text())
    assert sc["games_played"] == 9 and sc["stat_games"] == 0 and sc["games"][0]["result"] == "W"
