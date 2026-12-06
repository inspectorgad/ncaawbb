import gzip
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"
# Saved on 2026-12-01 (2026-27 season).
FILES = {
    "torvik": "torvik_2027_team_results.csv.gz",
    "warrennolan": "warrennolan_2027_net.html.gz",
    "warrennolan_elo": "warrennolan_elo_2027.html.gz",
    "inhouse": "sked_torvik_2027.csv.gz",  # the in-house rating is fit to Torvik's schedule file
    "ncaa_net": "ncaa_net.html.gz",
    "warrennolan_polls": "warrennolan_polls_2027.html.gz",  # saved before the first 2026-27 NET: last season's final
}


@pytest.fixture(scope="session")
def fixtures_dir() -> Path:
    return FIXTURES


@pytest.fixture(scope="session")
def raw():
    """raw[source] -> decompressed bytes of the saved download."""
    return {name: gzip.decompress((FIXTURES / f).read_bytes()) for name, f in FILES.items()}


@pytest.fixture(autouse=True)
def no_manual_uploads(tmp_path_factory, monkeypatch):
    """Tests never see real files uploaded to data/manual/."""
    from ncaawbb import manual

    monkeypatch.setattr(manual, "MANUAL_DIR", tmp_path_factory.mktemp("manual"))
