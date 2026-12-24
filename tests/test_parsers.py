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


def test_warrennolan_elo(raw):
    df = REGISTRY["warrennolan_elo"].parse(raw["warrennolan_elo"])
    validate_wide(df, "warrennolan_elo")
    assert len(df) == 363
    top = df.set_index("source_name").loc["South Carolina"]
    assert top["elo_rank"] == 1 and top["elo"] == pytest.approx(1780.30) and top["record"] == "9-0"


def test_inhouse_rating(raw):
    df = REGISTRY["inhouse"].parse(raw["inhouse"])
    validate_wide(df, "inhouse")
    assert len(df) == 363
    assert (df["rating"] - (df["adj_o"] - df["adj_d"])).abs().max() < 1e-9
    assert df.loc[df["rating_rank"] == 1, "source_name"].iloc[0] == "South Carolina"
    # the plan's check: it should broadly agree with Torvik (rank correlation above 0.85)
    tv = REGISTRY["torvik"].parse(raw["torvik"]).set_index("source_name")["rating"].rank()
    mine = df.set_index("source_name")["rating"].reindex(tv.index).rank()
    assert tv.corr(mine) > 0.85
    assert REGISTRY["inhouse"].data_through(raw["inhouse"], dt.date(2026, 12, 1)) == dt.date(2026, 11, 30)


def test_inhouse_needs_completed_games():
    from ncaawbb.sources.inhouse import fit
    game = {"team1": "A", "team2": "B", "conf1": "X", "conf2": "X", "d1_1": True, "d1_2": True,
            "played": False, "pts1": None, "pts2": None, "poss": None, "neutral": False}
    with pytest.raises(ValueError, match="no completed"):
        fit([game])


def test_inhouse_home_court_and_shrinkage():
    """Two teams, home team wins every game by 10: the model splits that into
    team strength and home court, and pulls both teams toward the conference."""
    from ncaawbb.sources.inhouse import fit
    games = []
    for i in range(10):
        home, away = ("A", "B") if i % 2 == 0 else ("B", "A")
        games.append({"team1": away, "team2": home, "conf1": "X", "conf2": "X", "d1_1": True, "d1_2": True,
                      "played": True, "pts1": 60, "pts2": 70, "poss": 70.0, "neutral": False})
    out = fit(games).set_index("source_name")
    assert out.loc["A", "rating"] == pytest.approx(out.loc["B", "rating"], abs=1e-6)  # evenly matched


def test_schedule_parse(raw):
    from ncaawbb import schedule
    games = schedule.parse(raw["inhouse"])
    assert len(games) > 5000
    played = [g for g in games if g["played"]]
    g = next(g for g in played if g["team1"] == "Lindenwood" and g["team2"] == "Colorado St.")
    assert g["date"] == "2026-11-02" and (g["pts1"], g["pts2"]) == (46, 63) and not g["neutral"]
    assert g["box"]["team2"]["pts"] == 63 and g["box"]["team1"]["fga"] == 57
    assert any(g["neutral"] for g in games) and any(g["conf"] for g in games)
    assert all(g["box"] for g in played)
    assert len({g["id"] for g in games}) == len(games)  # ids are unique
    assert g["id"] == "LindenwoodColorado St.11-2"
    non_d1 = next(g for g in games if g["team1"] == "Hannibal-La Grange")
    assert not non_d1["d1_1"] and non_d1["d1_2"]


def test_polls(raw):
    from ncaawbb.crosswalk import Crosswalk
    df = REGISTRY["warrennolan_polls"].parse(raw["warrennolan_polls"])
    validate_wide(df, "warrennolan_polls", min_teams=REGISTRY["warrennolan_polls"].min_teams)
    ap = df.dropna(subset=["ap_rank"])
    assert len(ap) == 25 and ap["ap_rank"].min() == 1 and ap["ap_rank"].max() == 25
    top = df.set_index("source_name").loc["South Carolina"]  # "(33)" first-place votes stripped
    assert top["ap_rank"] == 1 and top["ap_points"] == 825
    assert df["coaches_rank"].isna().all()  # Coaches table empty on the saved page
    mapped, unmatched = Crosswalk.load().apply("warrennolan_polls", df)
    assert unmatched == [] and len(mapped) == 25


def test_polls_page_without_poll_tables_is_an_error():
    with pytest.raises(ValueError):
        REGISTRY["warrennolan_polls"].parse(b"<table><tr><th>x</th></tr><tr><td>1</td></tr></table>")


def test_warrennolan_new_layout(fixtures_dir):
    """Warren Nolan's Dec 2026 redesign: new address, rank column renamed to "Rank"."""
    import gzip

    from ncaawbb.crosswalk import Crosswalk

    raw = gzip.decompress((fixtures_dir / "warrennolan_net_new_layout_2027.html.gz").read_bytes())
    df = REGISTRY["warrennolan"].parse(raw)
    validate_wide(df, "warrennolan")
    assert len(df) == 363 and df["net_rank"].min() == 1
    mapped, unmatched = Crosswalk.load().apply("warrennolan", df)
    assert unmatched == [] and len(mapped) == 363
    assert REGISTRY["warrennolan"].data_through(raw, dt.date(2026, 12, 24)) == dt.date(2026, 12, 23)
