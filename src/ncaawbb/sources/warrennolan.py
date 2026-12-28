"""Warren Nolan women's pages (HTML tables): NET, ELO and the polls."""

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
        # The Dec 2026 redesign renamed the column "NET Rank" -> "Rank".
        try:
            t, col = html_table(raw, {"Team", "Record", "NET Rank"}), "NET Rank"
        except ValueError:
            t, col = html_table(raw, {"Team", "Record", "Rank"}), "Rank"
        out = pd.DataFrame(
            {
                "source_name": t["Team"].astype(str).str.strip(),
                "record": t["Record"].astype(str),
                "net_rank": pd.to_numeric(t[col], errors="coerce"),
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


class WarrenNolanElo(Source):
    """Warren Nolan's chess-style ELO: built from wins and losses only (no margins)."""

    name = "warrennolan_elo"
    raw_extension = "html"

    @staticmethod
    def parse(raw: bytes) -> pd.DataFrame:
        t = html_table(raw, {"Team", "Record", "ELO", "Rank"})
        out = pd.DataFrame(
            {
                "source_name": t["Team"].astype(str).str.strip(),
                "record": t["Record"].astype(str),
                "elo": pd.to_numeric(t["ELO"], errors="coerce"),
                "elo_rank": pd.to_numeric(t["Rank"], errors="coerce"),
            }
        )
        out["wins"], out["losses"] = split_record(out["record"])
        return out.reset_index(drop=True)


class WarrenNolanPolls(Source):
    """AP and Coaches polls (top 25 only). Display only, not in the composite."""

    name = "warrennolan_polls"
    raw_extension = "html"
    min_teams = 25  # only ranked teams are listed

    @staticmethod
    def parse(raw: bytes) -> pd.DataFrame:
        import io

        tables = pd.read_html(io.StringIO(raw.decode("utf-8", errors="replace")))
        rows: dict[str, dict] = {}
        found = False
        for t in tables:
            if not isinstance(t.columns, pd.MultiIndex):
                continue
            poll = str(t.columns[0][0])
            key = "ap" if poll.startswith("AP") else "coaches" if poll.startswith("Coaches") else None
            if key is None:
                continue
            found = True
            t = t.droplevel(0, axis=1)
            if not {"Rank", "Team", "Pts"} <= set(t.columns):
                continue
            for r in t.itertuples(index=False):
                rank = pd.to_numeric(getattr(r, "Rank"), errors="coerce")
                if pd.isna(rank) or rank > 25:
                    continue
                # "South Carolina  (33)": the number is first-place votes
                name = re.sub(r"\s*\(\d+\)\s*$", "", str(getattr(r, "Team"))).strip()
                row = rows.setdefault(name, {"source_name": name})
                row[f"{key}_rank"] = int(rank)
                row[f"{key}_points"] = pd.to_numeric(getattr(r, "Pts"), errors="coerce")
                prev = pd.to_numeric(getattr(r, "Prev", None), errors="coerce")
                row[f"{key}_prev_rank"] = None if pd.isna(prev) else int(prev)
        if not found:
            raise ValueError("warrennolan polls: no AP or Coaches table")
        cols = ["source_name"] + [f"{p}_{k}" for p in ("ap", "coaches") for k in ("rank", "points", "prev_rank")]
        out = pd.DataFrame(list(rows.values()))
        for c in cols:
            if c not in out.columns:
                out[c] = None
        return out[cols].reset_index(drop=True)
