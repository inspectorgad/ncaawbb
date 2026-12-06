"""Torvik files uploaded by hand to data/manual/ (see data/manual/README.md).

Torvik refuses GitHub's servers, so its two women's files can be downloaded
in a browser and committed to data/manual/ with their original names:

    data/manual/<season>_team_results.csv   (the T-Rank ratings)
    data/manual/<season>_super_sked.csv     (the schedule, scores and box scores)

A file's date is the date of the commit that last changed it (US Eastern),
read from git; the daily workflow checks out the full history for this.

  * Uploaded within PREFER_DAYS (today or yesterday): used straight away,
    without asking Torvik first (which would only wait out its 403 retries).
  * Older, up to MAX_DAYS: used only if downloading from Torvik fails.
  * Older than that: ignored.
"""

from __future__ import annotations

import datetime as dt
import logging
import subprocess
from pathlib import Path

from . import DATA_DIR, EASTERN, PROJECT_ROOT

log = logging.getLogger("ncaawbb")

MANUAL_DIR = DATA_DIR / "manual"
PREFER_DAYS = 1
MAX_DAYS = 7
FILES = {"team_results": "{season}_team_results.csv", "schedule": "{season}_super_sked.csv"}


def uploaded_on(path: Path) -> dt.date | None:
    """Eastern date of the last commit that changed `path`; None if git can't say.

    A file that exists but isn't committed yet (a local run) counts as today.
    """
    try:
        out = subprocess.run(
            ["git", "log", "-1", "--format=%cI", "--", str(path)],
            cwd=PROJECT_ROOT, capture_output=True, text=True, timeout=20, check=True,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    if not out:
        return dt.datetime.now(EASTERN).date() if path.exists() else None
    return dt.datetime.fromisoformat(out).astimezone(EASTERN).date()


def find(kind: str, season: int, today: dt.date, max_days: int = MAX_DAYS,
         folder: Path | None = None) -> tuple[bytes, dt.date] | None:
    """The uploaded file of this kind, if there is one no older than max_days."""
    path = (folder or MANUAL_DIR) / FILES[kind].format(season=season)
    if not path.exists():
        return None
    day = uploaded_on(path)
    if day is None:
        log.warning("manual upload %s: can't tell when it was uploaded; ignored", path.name)
        return None
    age = (today - day).days
    if age > max_days:
        log.info("manual upload %s is from %s (%d days old); ignored", path.name, day, age)
        return None
    return path.read_bytes(), day


_run = {"today": None, "max_days": MAX_DAYS}


def configure(today: dt.date, max_days: int = MAX_DAYS) -> None:
    """Called by the pipeline before a run."""
    _run.update(today=today, max_days=max_days)


def run_today() -> dt.date:
    return _run["today"] or dt.datetime.now(EASTERN).date()


def run_max_days() -> int:
    return int(_run["max_days"])


def is_fresh(day: dt.date, today: dt.date) -> bool:
    return (today - day).days <= PREFER_DAYS
