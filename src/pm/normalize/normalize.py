"""Normalisation (Member 1). Produces NormalizedRecords (contract 3.1).

TEMPORARY STAND-IN: lowercases names and parses dates so Member 2 can start on features.
Member 1 replaces the body with the full rules from PROJECT_PLAN.md section 4.2.
"""
from __future__ import annotations

import pandas as pd

from pm.contracts import BLOCK_KEYS, NORMALIZED_COLUMNS, check_columns


def normalize_df(raw: pd.DataFrame, source: str) -> pd.DataFrame:
    """Map common raw columns (from ingest.adapters) to NormalizedRecords."""
    out = pd.DataFrame(index=raw.index)
    out["record_id"] = raw["record_id"].astype(str)
    out["source"] = raw.get("source", source)
    for col in ("first_name", "middle_name", "last_name"):
        out[col] = raw.get(col, pd.Series(None, index=raw.index)).astype("string").str.strip().str.lower()
    out["full_name"] = (
        out[["first_name", "middle_name", "last_name"]].fillna("").agg(" ".join, axis=1).str.split().str.join(" ")
    )
    out["name_tokens_sorted"] = out["full_name"].str.split().apply(lambda t: " ".join(sorted(t)) if t else None)
    out["first_canonical"] = out["first_name"]
    out["first_metaphone"] = None
    out["last_metaphone"] = None
    out["dob"] = pd.to_datetime(raw.get("dob_raw"), errors="coerce").dt.date
    out["dob_ambiguous"] = False
    out["birth_year"] = pd.to_datetime(raw.get("dob_raw"), errors="coerce").dt.year.astype("Int64")
    out["gender"] = "U"
    out["phone"] = None
    out["address_norm"] = None
    out["postcode"] = None
    out["member_no_partial"] = None
    out["record_date"] = None
    for key in BLOCK_KEYS:
        out[key] = None
    out["bk_lastmeta_by"] = out["last_name"].str[:4] + "|" + out["birth_year"].astype("string")
    return check_columns(out[NORMALIZED_COLUMNS], NORMALIZED_COLUMNS, "NormalizedRecords")
