"""Check Torvik files downloaded by hand and copy them into data/manual/.

    python -m ncaawbb.tools.ingest_manual FILE [FILE] [--season 2027] [--dry-run]

Each file is recognized by its contents (the T-Rank ratings CSV has a
header row; the schedule file doesn't), so browser renames such as
"2027_super_sked (1).csv" don't matter. Both are parsed with the site's own
parsers and every team name is checked against data/aliases.csv. Prints a
short report and exits non-zero if a file can't be used.
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

from .. import manual, schedule
from ..config import season_for
from ..crosswalk import Crosswalk
from ..schema import validate_wide
from ..sources.torvik import Torvik


def check(raw: bytes, cw: Crosswalk) -> tuple[str, str]:
    """-> (kind, one-line report). Raises ValueError if the file can't be used."""
    head = raw[:200].decode("utf-8", errors="replace").lower()
    if "<html" in head or "<!doctype" in head:
        raise ValueError("this is a web page, not Torvik's CSV (the browser saved the wrong thing)")
    if head.startswith("rank,team"):
        df = Torvik.parse(raw)
        validate_wide(df, "torvik")
        _, unmatched = cw.apply("torvik", df)
        if unmatched:
            raise ValueError(f"team names not in aliases.csv: {unmatched[:10]}")
        top = df.sort_values("rating_rank").iloc[0]
        return "team_results", f"ratings for {len(df)} teams; #1 {top['source_name']} ({top['record']})"
    games = schedule.parse(raw)
    played = [g for g in games if g["played"]]
    if not played:
        raise ValueError("schedule has no completed games")
    names = {g["team1"] for g in games if g["d1_1"]} | {g["team2"] for g in games if g["d1_2"]}
    import pandas as pd
    unmatched = cw.resolve("torvik", pd.Series(sorted(names))).unmatched
    if unmatched:
        raise ValueError(f"team names not in aliases.csv: {unmatched[:10]}")
    last = max(g["date"] for g in played)
    with_box = sum(1 for g in played if g["box"])
    return "schedule", (f"schedule with {len(games)} games, {len(played)} played "
                        f"(through {last}), {with_box} with box scores")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument("--season", type=int, default=season_for(dt.date.today()))
    parser.add_argument("--dry-run", action="store_true", help="check only; don't copy")
    args = parser.parse_args(argv)
    cw = Crosswalk.load()
    ok, seen = True, set()
    for path in args.files:
        try:
            kind, report = check(path.read_bytes(), cw)
        except Exception as exc:  # noqa: BLE001 - report every file
            print(f"NOT USABLE  {path.name}: {exc}")
            ok = False
            continue
        if kind in seen:
            print(f"NOT USABLE  {path.name}: a second {kind} file was given")
            ok = False
            continue
        seen.add(kind)
        target = manual.MANUAL_DIR / manual.FILES[kind].format(season=args.season)
        if not args.dry_run:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(path.read_bytes())
        print(f"OK          {path.name} -> {target.relative_to(manual.MANUAL_DIR.parent.parent)}: {report}")
    missing = set(manual.FILES) - seen
    if missing:
        print(f"note: no {', '.join(sorted(missing))} file given; the old one (if any) stays")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
