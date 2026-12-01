"""Estimate the prediction settings from this season's completed games.

    python -m ncaawbb.tools.calibrate [--fixtures DIR] [--date YYYY-MM-DD]

Runs the pipeline (into a temporary folder), re-predicts every completed
D1-vs-D1 game at a neutral site with today's ratings (margin_scale 1), and
fits by least squares

    actual home margin = margin_scale * predicted margin + home_court * (not neutral)

margin_sd is the standard deviation of the misses left over. Today's ratings
already know these results, so the misses are smaller than real
before-the-game misses: margin_sd is also printed with a rough +15%
allowance, which is the value to use. Copy the values into
config/weights.yaml; the live record on the Games tab is the real test.
"""

from __future__ import annotations

import argparse
import datetime as dt
import tempfile
from pathlib import Path

import numpy as np

from .. import pipeline, schedule
from ..config import load_sources_config
from ..crosswalk import Crosswalk
from ..predictions import Model

IN_SAMPLE_ALLOWANCE = 1.15


def estimate(games: list[dict], model: Model) -> dict[str, float]:
    rows, y = [], []
    for g in games:
        if g["status"] == "final" and model.has(g["home"]) and model.has(g["away"]):
            p = model.predict(g["home"], g["away"], neutral=True)
            rows.append([p["h"] - p["a"], 0.0 if g["neutral"] else 1.0])
            y.append(g["home_pts"] - g["away_pts"])
    if len(y) < 50:
        raise SystemExit(f"only {len(y)} completed D1 games; too few to estimate")
    X, y = np.array(rows), np.array(y, dtype=float)
    (scale, home), *_ = np.linalg.lstsq(X, y, rcond=None)
    sd = float(np.std(y - X @ np.array([scale, home])))
    return {"games": len(y), "home_games": int(X[:, 1].sum()), "margin_scale": float(scale),
            "home_court": float(home), "margin_sd": sd, "margin_sd_adjusted": sd * IN_SAMPLE_ALLOWANCE}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--fixtures", type=Path)
    parser.add_argument("--date", type=dt.date.fromisoformat)
    args = parser.parse_args(argv)
    today = args.date or dt.date.today()
    with tempfile.TemporaryDirectory() as tmp:
        paths = pipeline.Paths(cache=Path(tmp) / "cache", site_data=Path(tmp) / "site", raw=None)
        table, _ = pipeline.run(fixtures=args.fixtures, paths=paths, today=today)
        cfg = load_sources_config(today=today)
        raw, _ = schedule.load(cfg["season"], today, paths.cache, fixtures=args.fixtures)
    games = schedule.resolve(raw, Crosswalk.load())
    r = estimate(games, Model(table, {"margin_scale": 1.0}))
    print(f"{r['games']} completed D1 games ({r['home_games']} not at a neutral site)")
    print(f"margin_scale: {r['margin_scale']:.2f}")
    print(f"home_court:   {r['home_court']:.2f} points")
    print(f"margin_sd:    {r['margin_sd']:.2f} as measured, {r['margin_sd_adjusted']:.2f} with the in-sample allowance")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
