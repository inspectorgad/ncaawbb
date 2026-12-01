"""Warren Nolan women's NET page (HTML table)."""

from __future__ import annotations

import datetime as dt
import re

import pandas as pd

from .base import Source, html_table, split_record

MONTHS = {m: i for i, m in enumerate(
    ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"], 1)}


def _recent(month: int, day: int, today: dt.date) -> dt.date:
    """The most recent such date on or before today (the page gives no year)."""
    year = today.year if (month, day) <= (today.month, today.day) else today.year - 1
    return dt.date(year, month, day)


def _dates(text: str, pattern: str, today: dt.date) -> list[dt.date]:
    out = []
    for m in re.finditer(pattern + r"\s*(?:<[^>]+>\s*)*(?:[A-Z]{3},\s*)?([A-Z]{3})\s+(\d{1,2})", text):
        if m.group(1) in MONTHS:
            out.append(_recent(MONTHS[m.group(1)], int(m.group(2)), today))
    return out


class WarrenNolan(Source):
    name = "warrennolan"
    raw_extension = "html"

    @staticmethod
    def parse(raw: bytes) -> pd.DataFrame:
        t = html_table(raw, {"Team", "Record", "NET Rank"})
        out = pd.DataFrame(
            {
                "source_name": t["Team"].astype(str).str.strip(),
                "record": t["Record"].astype(str),
                "net_rank": pd.to_numeric(t["NET Rank"], errors="coerce"),
            }
        )
        out["wins"], out["losses"] = split_record(out["record"])
        return out.reset_index(drop=True)

    @staticmethod
    def data_through(raw: bytes, today: dt.date) -> dt.date | None:
        """Latest of 'NET Rank updated for games through MAR 15th' and
        '"NET Delta" is the change ... since SUN, NOV 29th'.

        The women's page has kept a stale 'games through' line (MAR 15th
        in Nov 2026) while its table and its delta date were current, so
        the newer of the two dates is used.
        """
        text = raw.decode("utf-8", errors="replace")
        dates = _dates(text, r"games through", today) + _dates(text, r"NET Ranking since", today)
        return max(dates) if dates else None
