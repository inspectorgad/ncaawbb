import datetime as dt

import pandas as pd
import pytest

from ncaawbb.schema import ValidationError, validate_wide
from ncaawbb.sources import REGISTRY

NET_SOURCES = ["warrennolan", "ncaa_net"]


def test_torvik_parses_all_teams_and_validates(raw):
    df = REGISTRY["torvik"].parse(raw["torvik"])
    assert len(df) == 363
    validate_wide(df, "torvik")
    assert df.loc[df["rating_rank"] == 1, "barthag"].iloc[0] == pytest.approx(df["barthag"].max())
    assert (df["adj_em"] - (df["adj_o"] - df["adj_d"])).abs().max() < 1e-9
    assert df["tempo"].between(55, 85).all()


def test_torvik_known_values(raw):
    df = REGISTRY["torvik"].parse(raw["torvik"]).set_index("source_name")
    sc = df.loc["South Carolina"]
    assert sc["rating_rank"] == 1
    assert sc["record"] == "9-0"
    assert sc["adj_o"] == pytest.approx(119.5319, abs=1e-3)


def test_torvik_rejects_changed_layout():
    with pytest.raises(ValueError, match="missing columns"):
        REGISTRY["torvik"].parse(b"rank,team\n1,Kansas\n")


def test_validation_catches_bad_data(raw):
    df = REGISTRY["torvik"].parse(raw["torvik"])
    with pytest.raises(ValidationError, match="only 10 teams"):
        validate_wide(df.head(10), "torvik")
    broken = df.copy()
    broken.loc[0, "tempo"] = 200
    with pytest.raises(ValidationError, match="tempo outside"):
        validate_wide(broken, "torvik")
    dup = pd.concat([df, df.head(1)])
    with pytest.raises(ValidationError, match="duplicate"):
        validate_wide(dup, "torvik")


@pytest.mark.parametrize("source", NET_SOURCES)
def test_net_pages(source, raw):
    df = REGISTRY[source].parse(raw[source])
    validate_wide(df, source)
    assert {"source_name", "net_rank", "record", "wins", "losses"} <= set(df.columns)
    assert df["net_rank"].min() == 1


def test_warrennolan_known_values(raw):
    df = REGISTRY["warrennolan"].parse(raw["warrennolan"]).set_index("source_name")
    assert df.loc["Connecticut", "net_rank"] == 1
    assert df.loc["Connecticut", "record"] == "5-3"


def test_ncaa_net_quads(raw):
    df = REGISTRY["ncaa_net"].parse(raw["ncaa_net"]).set_index("source_name")
    assert df.loc["UConn", "net_rank"] == 1
    assert df.loc["UConn", "record"] == "38-1"


def test_data_through_dates(raw):
    today = dt.date(2026, 12, 1)
    assert REGISTRY["ncaa_net"].data_through(raw["ncaa_net"], today) == dt.date(2026, 4, 5)
    # the women's page says "games through MAR 15th" but its NET delta date is current
    assert REGISTRY["warrennolan"].data_through(raw["warrennolan"], today) == dt.date(2026, 11, 29)
    # a December date seen in January belongs to the previous calendar year
    page = b"NET Rank updated for games through <b>DEC 30th</b>"
    assert REGISTRY["warrennolan"].data_through(page, dt.date(2027, 1, 5)) == dt.date(2026, 12, 30)
    stale_only = b"NET Rank updated for games through <b>MAR 15th</b>"
    assert REGISTRY["warrennolan"].data_through(stale_only, today) == dt.date(2026, 3, 15)
    assert REGISTRY["torvik"].data_through(raw["torvik"], today) is None
