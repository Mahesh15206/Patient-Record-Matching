"""Shared data contracts between Member 1 (data & retrieval) and Member 2 (matching & serving).

Both members code against these names only. Change this file only in a small PR that both approve.
"""
from __future__ import annotations

import pandas as pd

# 3.1 NormalizedRecords (Member 1 produces, Member 2 consumes)
BLOCK_KEYS: list[str] = [
    "bk_lastmeta_by",    # last-name metaphone + birth year
    "bk_firstmeta_dob",  # first-name metaphone + full DOB
    "bk_phone",          # last 7 phone digits
    "bk_tokens_by",      # first 2 sorted name tokens + birth year (swapped names)
    "bk_dob_swap",       # day/month-swapped DOB + last initial (ambiguous DOBs only)
    "bk_member",         # partial insurance member number
    "bk_post_fi_by",     # postcode + first initial + birth year
]

NORMALIZED_COLUMNS: list[str] = [
    "record_id",
    "source",
    "first_name",
    "middle_name",
    "last_name",
    "full_name",
    "name_tokens_sorted",
    "first_canonical",
    "first_metaphone",
    "last_metaphone",
    "dob",
    "dob_ambiguous",
    "birth_year",
    "gender",
    "phone",
    "address_norm",
    "postcode",
    "member_no_partial",
    "record_date",
    *BLOCK_KEYS,
]

# 3.2 CandidatePairs (Member 1 -> Member 2)
CANDIDATE_COLUMNS: list[str] = ["record_id_l", "record_id_r", "matched_keys"]

# 3.3 ScoredPairs (Member 2 -> Member 1 persist)
SCORED_COLUMNS: list[str] = ["record_id_l", "record_id_r", "prob", "model_version"]

# 3.4 Assignments (Member 2 -> Member 1 persist, predictions file)
ASSIGNMENT_COLUMNS: list[str] = ["record_id", "entity_id", "confidence"]

# 3.5 ReviewItems (Member 2 -> Member 1 persist)
REVIEW_COLUMNS: list[str] = ["record_id_l", "record_id_r", "prob", "reason"]

GENDERS = {"M", "F", "U"}


class ContractError(ValueError):
    """Raised when a DataFrame does not match its contract."""


def check_columns(df: pd.DataFrame, columns: list[str], name: str) -> pd.DataFrame:
    """Fail loudly if required columns are missing. Extra columns are allowed."""
    missing = [c for c in columns if c not in df.columns]
    if missing:
        raise ContractError(f"{name} is missing columns: {missing}")
    return df


def check_pairs(df: pd.DataFrame, name: str = "pairs") -> pd.DataFrame:
    """Pairs must be ordered (left < right), with no self-pairs and no duplicates."""
    if df.empty:
        return df
    if (df["record_id_l"] >= df["record_id_r"]).any():
        raise ContractError(f"{name}: every pair must satisfy record_id_l < record_id_r")
    if df.duplicated(["record_id_l", "record_id_r"]).any():
        raise ContractError(f"{name}: duplicate pairs found")
    return df


def order_pair(a: str, b: str) -> tuple[str, str]:
    """Return a pair in canonical order."""
    return (a, b) if a < b else (b, a)
