"""Source adapters (Member 1): map each source's columns and formats to the common raw columns.

Adding a new source = one new adapter class + one line in ADAPTERS.
"""
from __future__ import annotations

import pandas as pd

COMMON_RAW_COLUMNS = [
    "record_id", "source", "first_name", "middle_name", "last_name", "full_name",
    "dob_raw", "gender_raw", "phone_raw", "address_raw", "member_no_raw", "record_date_raw",
]


class SourceAdapter:
    name = "generic"
    column_map: dict[str, str] = {}   # source column -> common column

    def to_common(self, df: pd.DataFrame) -> pd.DataFrame:
        out = df.rename(columns=self.column_map).copy()
        for col in COMMON_RAW_COLUMNS:
            if col not in out.columns:
                out[col] = None
        out["source"] = out["source"].fillna(self.name)
        out["record_id"] = self.name + ":" + out["record_id"].astype(str)
        return out[COMMON_RAW_COLUMNS]


# Member 1: add one subclass per source once the real column names are known.
ADAPTERS: dict[str, type[SourceAdapter]] = {"generic": SourceAdapter}


def load_source(path: str, source: str = "auto") -> pd.DataFrame:
    """Read a source file and convert it to the common raw columns."""
    raise NotImplementedError("Member 1: read CSV/JSON, pick adapter by `source` column or file name")
