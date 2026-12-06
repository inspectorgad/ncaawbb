"""BartTorvik (T-Rank) team results CSV."""

from __future__ import annotations

import io

import pandas as pd
import requests

from .. import manual
from ..fetching import fetch_bytes
from .base import Source

# CSV column -> our metric name
COLUMNS = {
    "team": "source_name",
    "conf": "conference",
    "record": "record",
    "rank": "rating_rank",  # T-Rank overall (by Barthag)
    "adjoe": "adj_o",
    "oe Rank": "adj_o_rank",
    "adjde": "adj_d",
    "de Rank": "adj_d_rank",
    "barthag": "barthag",
    "adjt": "tempo",
    "sos": "sos",
    "ncsos": "sos_noncon",
    "consos": "sos_conf",
    "WAB": "wab",
    "WAB Rk": "wab_rank",
    "proj. W": "proj_wins",
    "Proj. L": "proj_losses",
}


class Torvik(Source):
    name = "torvik"
    raw_extension = "csv"

    def fetch(self, session: requests.Session | None = None) -> bytes:
        """Torvik's CSV; a recent file uploaded to data/manual/ wins (see ncaawbb.manual)."""
        today = manual.run_today()
        upload = manual.find("team_results", self.season, today, manual.run_max_days())
        self.note = None
        if upload and manual.is_fresh(upload[1], today):
            self.note = f"manual upload from {upload[1]}"
            return upload[0]
        try:
            return fetch_bytes(self.url, session)
        except Exception:
            if upload:
                self.note = f"manual upload from {upload[1]} (Torvik unreachable)"
                return upload[0]
            raise

    @staticmethod
    def parse(raw: bytes) -> pd.DataFrame:
        df = pd.read_csv(io.BytesIO(raw))
        missing = set(COLUMNS) - set(df.columns)
        if missing:
            raise ValueError(f"torvik CSV missing columns: {sorted(missing)}")
        out = df[list(COLUMNS)].rename(columns=COLUMNS)
        out["source_name"] = out["source_name"].str.strip()
        out["adj_em"] = out["adj_o"] - out["adj_d"]
        # Rating used in the composite: adjusted efficiency margin.
        out["rating"] = out["adj_em"]
        record = out["record"].str.extract(r"^(\d+)-(\d+)$").astype(float)
        out["wins"], out["losses"] = record[0], record[1]
        return out.reset_index(drop=True)
