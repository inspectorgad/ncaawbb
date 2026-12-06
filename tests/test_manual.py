import datetime as dt
import gzip
import json

import pytest

from ncaawbb import manual, schedule
from ncaawbb.sources import REGISTRY

TODAY = dt.date(2026, 12, 6)


@pytest.fixture
def uploads(tmp_path, monkeypatch, fixtures_dir):
    monkeypatch.setattr(manual, "MANUAL_DIR", tmp_path)
    days = {}
    monkeypatch.setattr(manual, "uploaded_on", lambda path: days.get(path.name))

    def put(kind, day):
        src = {"team_results": "torvik_2027_team_results.csv.gz", "schedule": "sked_torvik_2027.csv.gz"}[kind]
        name = manual.FILES[kind].format(season=2027)
        (tmp_path / name).write_bytes(gzip.decompress((fixtures_dir / src).read_bytes()))
        days[name] = day
    return put


def refuse(*a, **k):
    from ncaawbb.fetching import FetchError
    raise FetchError("403")


def test_fresh_upload_is_used_without_asking_torvik(uploads, monkeypatch):
    uploads("team_results", TODAY - dt.timedelta(days=1))
    manual.configure(TODAY)
    monkeypatch.setattr("ncaawbb.sources.torvik.fetch_bytes", lambda *a, **k: pytest.fail("asked Torvik"))
    src = REGISTRY["torvik"]("https://barttorvik.com/ncaaw/{season}_team_results.csv", 2027)
    raw = src.fetch()
    assert len(REGISTRY["torvik"].parse(raw)) == 363 and src.note == "manual upload from 2026-12-05"


def test_older_upload_is_only_a_fallback(uploads, monkeypatch):
    uploads("team_results", TODAY - dt.timedelta(days=4))
    manual.configure(TODAY)
    src = REGISTRY["torvik"]("https://barttorvik.com/ncaaw/{season}_team_results.csv", 2027)
    monkeypatch.setattr("ncaawbb.sources.torvik.fetch_bytes", lambda *a, **k: b"live")
    assert src.fetch() == b"live" and src.note is None
    monkeypatch.setattr("ncaawbb.sources.torvik.fetch_bytes", refuse)
    assert src.fetch() != b"live" and "Torvik unreachable" in src.note


def test_too_old_upload_is_ignored(uploads, monkeypatch):
    uploads("team_results", TODAY - dt.timedelta(days=8))
    manual.configure(TODAY)
    monkeypatch.setattr("ncaawbb.sources.torvik.fetch_bytes", refuse)
    with pytest.raises(Exception, match="403"):
        REGISTRY["torvik"]("https://x/{season}", 2027).fetch()


def test_schedule_prefers_a_fresh_upload(uploads, tmp_path, monkeypatch):
    uploads("schedule", TODAY)
    monkeypatch.setattr(schedule, "fetch_raw", lambda *a, **k: pytest.fail("asked Torvik"))
    games, status = schedule.load(2027, TODAY, tmp_path / "cache")
    assert status == "manual (2026-12-06)" and len(games) > 5000


def test_schedule_takes_the_newer_of_upload_and_saved_copy(uploads, tmp_path, monkeypatch):
    uploads("schedule", TODAY - dt.timedelta(days=5))
    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / schedule.CACHE_NAME).write_bytes(b"x")
    (cache / (schedule.CACHE_NAME + ".date")).write_text((TODAY - dt.timedelta(days=6)).isoformat())
    monkeypatch.setattr(schedule, "fetch_raw", refuse)
    games, status = schedule.load(2027, TODAY, cache)
    assert status == "manual (2026-12-01)"


def test_unreadable_upload_is_skipped(tmp_path, monkeypatch):
    monkeypatch.setattr(manual, "MANUAL_DIR", tmp_path)
    monkeypatch.setattr(manual, "uploaded_on", lambda path: TODAY)
    (tmp_path / "2027_super_sked.csv").write_text("<html>Verifying browser</html>")
    events = {str(i): {"id": str(i), "date": "2026-11-20T23:00Z", "neutral": False, "conf": False, "state": "post",
                       "completed": True, "teams": [{"side": "home", "id": "2579", "score": "70"},
                                                    {"side": "away", "id": "52", "score": "60"}]}
              for i in range(150)}
    monkeypatch.setattr(schedule, "fetch_raw", refuse)
    monkeypatch.setattr(schedule, "fetch_espn", lambda *a, **k: json.dumps({"events": events}).encode())
    _, status = schedule.load(2027, TODAY, tmp_path / "cache")
    assert status == "espn backup"


def test_upload_date_comes_from_git(tmp_path):
    # a file outside git history: an uncommitted local file counts as today; a missing one is None
    assert manual.uploaded_on(tmp_path / "nope.csv") is None


def test_ingest_recognizes_files_by_content(tmp_path, monkeypatch, fixtures_dir, capsys):
    from ncaawbb.tools import ingest_manual

    out = tmp_path / "manual"
    monkeypatch.setattr(manual, "MANUAL_DIR", out)
    renamed = tmp_path / "2027_team_results (1).csv"
    renamed.write_bytes(gzip.decompress((fixtures_dir / "torvik_2027_team_results.csv.gz").read_bytes()))
    sked = tmp_path / "download.csv"
    sked.write_bytes(gzip.decompress((fixtures_dir / "sked_torvik_2027.csv.gz").read_bytes()))
    page = tmp_path / "page.csv"
    page.write_text("<!DOCTYPE html><title>Verifying your browser</title>")
    assert ingest_manual.main([str(renamed), str(sked), "--season", "2027"]) == 0
    assert (out / "2027_team_results.csv").read_bytes() == renamed.read_bytes()
    assert (out / "2027_super_sked.csv").read_bytes() == sked.read_bytes()
    assert ingest_manual.main([str(page), "--season", "2027"]) == 1
    assert "web page" in capsys.readouterr().out
