import pandas as pd

from ncaawbb import bracket


def make(n_confs=32, per_conf=11):
    ids, confs, z = [], [], []
    k = 0
    for c in range(n_confs):
        for j in range(per_conf):
            ids.append(f"t{k}")
            confs.append(f"c{c}")
            z.append(-(c * 0.1 + j))  # conference c's team j; lower is worse
            k += 1
    table = pd.DataFrame({"pred_z": z, "res_z": z}, index=ids)
    teams = pd.DataFrame({"team_id": ids, "conference": confs})
    return table, teams


def test_field_shape():
    table, teams = make()
    proj = bracket.project(table, teams)
    field = {t: p for t, p in proj.items() if p.get("seed")}
    assert len(field) == 68
    autos = [t for t, p in field.items() if p["auto"]]
    assert len(autos) == 32  # one per conference
    lines = pd.Series([p["seed"] for p in field.values()]).value_counts()
    assert lines.sum() == 68 and (lines >= 4).all() and set(lines.index) == set(range(1, 17))
    assert sum(p["first_four"] for p in field.values()) == 8
    assert lines[16] >= 6  # two First Four pairs of automatic qualifiers land on the 16 line
    assert sum(1 for p in proj.values() if p.get("bubble") == "Last four in") == 4
    assert sum(1 for p in proj.values() if p.get("bubble") in ("First four out", "Next four out")) == 8


def test_every_conference_gets_its_best_team():
    table, teams = make()
    proj = bracket.project(table, teams)
    conf = teams.set_index("team_id")["conference"]
    for c, ids in conf.groupby(conf):
        best = table.loc[ids.index, "pred_z"].idxmax()
        assert proj[best]["auto"]


def test_no_scores_no_field():
    table = pd.DataFrame({"pred_z": [float("nan")], "res_z": [float("nan")]}, index=["a"])
    assert bracket.project(table, pd.DataFrame({"team_id": ["a"], "conference": ["x"]})) == {}
