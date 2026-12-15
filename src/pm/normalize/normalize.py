"""Normalisation (Member 1): common raw columns (from ingest.adapters) -> NormalizedRecords (contract 3.1).

Every rule here is a small pure function in names.py, dates.py or phones_address.py, so it can be unit tested.
"""
from __future__ import annotations

import json
import logging

import pandas as pd

from pm.contracts import NORMALIZED_COLUMNS, check_columns
from pm.normalize import dates, names
from pm.normalize import phones_address as pa

log = logging.getLogger(__name__)

# Extra (non-contract) columns passed through when present.
PASSTHROUGH = ["true_entity_id", "raw_json"]


def _col(raw: pd.DataFrame, name: str) -> pd.Series:
    return raw[name] if name in raw.columns else pd.Series([None] * len(raw), index=raw.index, dtype="object")


def _names(raw: pd.DataFrame) -> pd.DataFrame:
    """Use split first/middle/last columns when present, else split the full-name field."""
    first = _col(raw, "first_name").map(names.clean_name)
    middle = _col(raw, "middle_name").map(names.clean_name)
    last = _col(raw, "last_name").map(names.clean_name)
    split = _col(raw, "full_name").map(names.split_full_name)
    use_split = first.isna() & last.isna()
    first = first.where(~use_split, split.map(lambda t: t[0]))
    middle = middle.where(~use_split, split.map(lambda t: t[1]))
    last = last.where(~use_split, split.map(lambda t: t[2]))
    out = pd.DataFrame({"first_name": first, "middle_name": middle, "last_name": last}, index=raw.index)
    out["full_name"] = [
        " ".join(p for p in (f, m, la) if p) or None for f, m, la in zip(first, middle, last)
    ]
    out["name_tokens_sorted"] = out["full_name"].map(lambda s: " ".join(sorted(s.split())) if s else None)
    out["first_canonical"] = first.map(names.canonical_first)
    out["first_metaphone"] = out["first_canonical"].map(names.metaphone)
    out["last_metaphone"] = last.map(names.metaphone)
    return out


def _key(*parts) -> str | None:
    """Join key parts with '|'; None if any part is missing."""
    if any(p is None or (isinstance(p, float) and p != p) or p == "" for p in parts):
        return None
    return "|".join(str(p) for p in parts)


def _names_key(first: str | None, last: str | None) -> str | None:
    codes = [names.metaphone(names.canonical_first(n)) for n in (first, last) if n]
    if len(codes) != 2 or None in codes:
        return None
    return "|".join(sorted(codes))


def _dob_part(d) -> str:
    if dates.is_ambiguous(d):
        a, b = sorted([d, dates.swapped(d)])
        return f"{a}~{b}"
    return str(d)


def add_block_keys(df: pd.DataFrame) -> pd.DataFrame:
    """Blocking keys (see docs/data_model.md). A pair becomes a candidate if it shares ANY key."""
    by = df["birth_year"].astype("object").where(df["birth_year"].notna(), None)

    df["bk_lastmeta_by"] = [_key(m, y) for m, y in zip(df["last_metaphone"], by)]
    # month-day only, so a record with the birth year off by one still meets its twin record
    df["bk_firstmeta_md"] = [
        _key(m, d.strftime("%m-%d")) if m and d else None for m, d in zip(df["first_metaphone"], df["dob"])
    ]
    df["bk_phone"] = df["phone"].map(lambda p: p[-7:] if p else None)
    # sorted phonetic codes of (canonical first, last): catches swapped parts, nicknames and missing DOB
    df["bk_names"] = [_names_key(f, la) for f, la in zip(df["first_name"], df["last_name"])]
    # DOB + sorted initials: initials survive most typos; ambiguous DOBs use a swap-symmetric form,
    # so 1990-04-03 and 1990-03-04 produce the same key
    df["bk_dob_initials"] = [
        _key(_dob_part(d), "".join(sorted(f[:1] + la[:1]))) if d and f and la else None
        for d, f, la in zip(df["dob"], df["first_canonical"], df["last_name"])
    ]
    df["bk_email"] = df["email"]
    df["bk_member"] = df["member_no_partial"].map(lambda m: m if m and len(m) >= 4 else None)
    df["bk_post_initials"] = [
        _key(p, "".join(sorted(f[:1] + la[:1]))) if p and f and la else None
        for p, f, la in zip(df["postcode"], df["first_canonical"], df["last_name"])
    ]
    return df


def normalize_df(raw: pd.DataFrame, source: str | None = None) -> pd.DataFrame:
    """Turn common raw columns into NormalizedRecords. Unparseable values become None, never errors."""
    out = _names(raw)
    out.insert(0, "record_id", raw["record_id"].astype(str))
    out.insert(1, "source", _col(raw, "source").fillna(source or "unknown").astype(str))

    out["dob"] = dates.parse_dates(_col(raw, "dob_raw"))
    out["dob_ambiguous"] = out["dob"].map(dates.is_ambiguous)
    out["birth_year"] = pd.array([d.year if d else None for d in out["dob"]], dtype="Int64")
    out["gender"] = _col(raw, "gender_raw").map(pa.clean_gender)
    out["phone"] = _col(raw, "phone_raw").map(pa.clean_phone)
    out["address_norm"] = _col(raw, "address_raw").map(pa.clean_address)
    out["postcode"] = [pa.extract_postcode(a, p) for a, p in zip(out["address_norm"], _col(raw, "postcode_raw"))]
    out["member_no_partial"] = _col(raw, "member_no_raw").map(pa.clean_member_no)
    out["record_date"] = dates.parse_dates(_col(raw, "record_date_raw"))
    out["email"] = _col(raw, "email_raw").map(pa.clean_email)
    out = add_block_keys(out)

    if "true_entity_id" in raw.columns:
        out["true_entity_id"] = raw["true_entity_id"].astype(str)
    out["raw_json"] = raw.drop(columns=["true_entity_id"], errors="ignore").apply(
        lambda r: json.dumps({k: (None if pd.isna(v) else str(v)) for k, v in r.items()}), axis=1
    )

    log.info("normalised %d records: %d without DOB, %d without phone, %d without last name",
             len(out), out["dob"].isna().sum(), out["phone"].isna().sum(), out["last_name"].isna().sum())
    extra = [c for c in PASSTHROUGH if c in out.columns]
    return check_columns(out[NORMALIZED_COLUMNS + extra], NORMALIZED_COLUMNS, "NormalizedRecords")
