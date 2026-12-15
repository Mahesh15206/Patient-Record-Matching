"""Pairwise feature engineering for patient record matching (Member 2)."""

from __future__ import annotations

import datetime as dt
import math
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd
from rapidfuzz import fuzz
from rapidfuzz.distance import JaroWinkler, Levenshtein

FEATURE_COLUMNS: list[str] = [
    # First name
    "first_jw",
    "first_lev",
    "first_exact",
    "first_canonical_eq",
    "first_meta_eq",
    "first_initial_match",
    "first_missing",
    # Last name
    "last_jw",
    "last_lev",
    "last_exact",
    "last_meta_eq",
    "last_contains",
    "last_missing",
    # Swaps & full name
    "name_swapped",
    "full_token_set_ratio",
    "sorted_tokens_eq",
    # Name rarity
    "first_rarity_l",
    "first_rarity_r",
    "first_rarity_min",
    "last_rarity_l",
    "last_rarity_r",
    "last_rarity_min",
    # DOB
    "dob_exact",
    "dob_dm_swap_eq",
    "birth_year_eq",
    "birth_year_diff",
    "dob_one_digit_diff",
    "dob_missing",
    # Gender
    "gender_eq",
    "gender_conflict",
    "gender_missing",
    # Phone
    "phone_exact",
    "phone_last7_eq",
    "phone_edit_dist",
    "phone_missing",
    # Address
    "address_token_set_ratio",
    "postcode_eq",
    "house_num_eq",
    "address_missing",
    # Member number
    "member_exact_or_suffix",
    "member_missing",
    # Email (5th source)
    "email_exact",
    "email_missing",
    # Context
    "same_source",
    "record_date_gap_days",
    "matched_keys_count",
]


@dataclass(frozen=True)
class NameStats:
    """Corpus name frequency statistics for rarity features."""

    first_name_freq: dict[str, float] = field(default_factory=dict)
    last_name_freq: dict[str, float] = field(default_factory=dict)
    min_freq: float = 1e-6

    def to_dict(self) -> dict[str, Any]:
        return {
            "first_name_freq": self.first_name_freq,
            "last_name_freq": self.last_name_freq,
            "min_freq": self.min_freq,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> NameStats:
        return cls(
            first_name_freq={str(k): float(v) for k, v in data.get("first_name_freq", {}).items()},
            last_name_freq={str(k): float(v) for k, v in data.get("last_name_freq", {}).items()},
            min_freq=float(data.get("min_freq", 1e-6)),
        )


def _is_missing(val: Any) -> bool:
    if val is None:
        return True
    if isinstance(val, float) and np.isnan(val):
        return True
    if pd.isna(val):
        return True
    return bool(isinstance(val, str) and val.strip() == "")


def _to_str(val: Any) -> str | None:
    if _is_missing(val):
        return None
    return str(val).strip()


def _to_date(val: Any) -> dt.date | None:
    if _is_missing(val):
        return None
    if isinstance(val, dt.datetime):
        return val.date()
    if isinstance(val, dt.date):
        return val
    ts = pd.to_datetime(val, errors="coerce")
    return None if pd.isna(ts) else ts.date()


def _to_int(val: Any) -> int | None:
    if _is_missing(val):
        return None
    try:
        return int(float(val))
    except (TypeError, ValueError):
        return None


def _house_number(address: str | None) -> str | None:
    if not address:
        return None
    m = re.match(r"^\s*(\d+)\b", address)
    return m.group(1) if m else None


def compute_name_stats(records: pd.DataFrame) -> NameStats:
    """Compute relative first and last name frequencies from training records."""
    if records.empty:
        return NameStats()
    first_vals = [
        str(v).strip().lower()
        for v in records.get("first_name", pd.Series(dtype=object))
        if not _is_missing(v)
    ]
    last_vals = [
        str(v).strip().lower()
        for v in records.get("last_name", pd.Series(dtype=object))
        if not _is_missing(v)
    ]
    n_first = max(len(first_vals), 1)
    n_last = max(len(last_vals), 1)
    first_counts = Counter(first_vals)
    last_counts = Counter(last_vals)
    min_freq = 1.0 / max(n_first, n_last, 1000)
    return NameStats(
        first_name_freq={k: v / n_first for k, v in first_counts.items()},
        last_name_freq={k: v / n_last for k, v in last_counts.items()},
        min_freq=min_freq,
    )


def _rarity(name: str | None, freq_map: dict[str, float], min_freq: float) -> float:
    if not name:
        return float("nan")
    freq = freq_map.get(name.lower(), min_freq)
    return -math.log(max(freq, min_freq))


def _is_initial_match(a: str | None, b: str | None) -> float:
    if not a or not b:
        return 0.0
    if (len(a) == 1 and len(b) > 1 and b.startswith(a)) or (
        len(b) == 1 and len(a) > 1 and a.startswith(b)
    ):
        return 1.0
    return 0.0


def build_features(
    pairs: pd.DataFrame,
    records: pd.DataFrame,
    stats: NameStats | None = None,
) -> pd.DataFrame:
    """One row per candidate pair; keeps record_id_l / record_id_r for joining back."""
    cols = ["record_id_l", "record_id_r", *FEATURE_COLUMNS]
    if pairs.empty:
        return pd.DataFrame(columns=cols)

    active_stats = stats if stats is not None else NameStats()
    # Pre-parse per-record fields once instead of repeating pd.to_datetime per pair
    rec_lookup: dict[str, dict[str, Any]] = {}
    for row in records.to_dict(orient="records"):
        fn = _to_str(row.get("first_name"))
        ln = _to_str(row.get("last_name"))
        dob_val = _to_date(row.get("dob"))
        by_val = _to_int(row.get("birth_year")) or (dob_val.year if dob_val else None)
        addr_val = _to_str(row.get("address_norm"))
        rec_lookup[str(row["record_id"])] = {
            "source": _to_str(row.get("source")),
            "first_name": fn,
            "first_canonical": _to_str(row.get("first_canonical")),
            "first_metaphone": _to_str(row.get("first_metaphone")),
            "last_name": ln,
            "last_metaphone": _to_str(row.get("last_metaphone")),
            "full_name": _to_str(row.get("full_name")),
            "name_tokens_sorted": _to_str(row.get("name_tokens_sorted")),
            "first_rarity": _rarity(fn, active_stats.first_name_freq, active_stats.min_freq),
            "last_rarity": _rarity(ln, active_stats.last_name_freq, active_stats.min_freq),
            "dob": dob_val,
            "dob_str": dob_val.strftime("%Y%m%d") if dob_val else None,
            "birth_year": by_val,
            "gender": (_to_str(row.get("gender")) or "U").upper(),
            "phone": _to_str(row.get("phone")),
            "address_norm": addr_val,
            "house_num": _house_number(addr_val),
            "postcode": _to_str(row.get("postcode")),
            "member_no_partial": _to_str(row.get("member_no_partial")),
            "email": _to_str(row.get("email")),
            "record_date": _to_date(row.get("record_date")),
        }

    rows: list[dict[str, Any]] = []
    for pair in pairs.to_dict(orient="records"):
        id_l = str(pair["record_id_l"])
        id_r = str(pair["record_id_r"])
        l_rec = rec_lookup.get(id_l, {})
        r_rec = rec_lookup.get(id_r, {})

        # First name
        fn_l = l_rec.get("first_name")
        fn_r = r_rec.get("first_name")
        fc_l = l_rec.get("first_canonical")
        fc_r = r_rec.get("first_canonical")
        fm_l = l_rec.get("first_metaphone")
        fm_r = r_rec.get("first_metaphone")

        if fn_l and fn_r:
            first_jw = float(JaroWinkler.similarity(fn_l, fn_r))
            first_lev = float(Levenshtein.normalized_similarity(fn_l, fn_r))
            first_exact = 1.0 if fn_l == fn_r else 0.0
            first_initial_match = _is_initial_match(fn_l, fn_r)
            first_missing = 0.0
        else:
            first_jw = np.nan
            first_lev = np.nan
            first_exact = np.nan
            first_initial_match = 0.0
            first_missing = 1.0

        first_canonical_eq = (
            1.0 if (fc_l and fc_r and fc_l == fc_r) else (0.0 if (fc_l and fc_r) else np.nan)
        )
        first_meta_eq = (
            1.0 if (fm_l and fm_r and fm_l == fm_r) else (0.0 if (fm_l and fm_r) else np.nan)
        )

        # Last name
        ln_l = l_rec.get("last_name")
        ln_r = r_rec.get("last_name")
        lm_l = l_rec.get("last_metaphone")
        lm_r = r_rec.get("last_metaphone")

        if ln_l and ln_r:
            last_jw = float(JaroWinkler.similarity(ln_l, ln_r))
            last_lev = float(Levenshtein.normalized_similarity(ln_l, ln_r))
            last_exact = 1.0 if ln_l == ln_r else 0.0
            last_contains = 1.0 if (ln_l in ln_r or ln_r in ln_l) else 0.0
            last_missing = 0.0
        else:
            last_jw = np.nan
            last_lev = np.nan
            last_exact = np.nan
            last_contains = np.nan
            last_missing = 1.0

        last_meta_eq = (
            1.0 if (lm_l and lm_r and lm_l == lm_r) else (0.0 if (lm_l and lm_r) else np.nan)
        )

        # Swaps & full name
        if fn_l and ln_r and ln_l and fn_r:
            swap_a = JaroWinkler.similarity(fn_l, ln_r)
            swap_b = JaroWinkler.similarity(ln_l, fn_r)
            name_swapped = 1.0 if (swap_a >= 0.85 and swap_b >= 0.85) else 0.0
        else:
            name_swapped = 0.0

        full_l = l_rec.get("full_name")
        full_r = r_rec.get("full_name")
        full_token_set_ratio = (
            float(fuzz.token_set_ratio(full_l, full_r) / 100.0) if (full_l and full_r) else np.nan
        )
        toks_l = l_rec.get("name_tokens_sorted")
        toks_r = r_rec.get("name_tokens_sorted")
        sorted_tokens_eq = (
            1.0 if (toks_l and toks_r and toks_l == toks_r) else (0.0 if (toks_l and toks_r) else np.nan)
        )

        # Rarity
        fr_l = l_rec.get("first_rarity", float("nan"))
        fr_r = r_rec.get("first_rarity", float("nan"))
        lr_l = l_rec.get("last_rarity", float("nan"))
        lr_r = r_rec.get("last_rarity", float("nan"))
        fr_min = np.nanmin([fr_l, fr_r]) if not (np.isnan(fr_l) and np.isnan(fr_r)) else np.nan
        lr_min = np.nanmin([lr_l, lr_r]) if not (np.isnan(lr_l) and np.isnan(lr_r)) else np.nan

        # DOB
        dob_l = l_rec.get("dob")
        dob_r = r_rec.get("dob")
        by_l = l_rec.get("birth_year")
        by_r = r_rec.get("birth_year")

        if dob_l and dob_r:
            dob_exact = 1.0 if dob_l == dob_r else 0.0
            dob_dm_swap_eq = (
                1.0
                if (
                    dob_l != dob_r
                    and dob_l.year == dob_r.year
                    and dob_l.day == dob_r.month
                    and dob_l.month == dob_r.day
                )
                else 0.0
            )
            s_l = l_rec["dob_str"]
            s_r = r_rec["dob_str"]
            digit_diffs = sum(c1 != c2 for c1, c2 in zip(s_l, s_r))
            dob_one_digit_diff = 1.0 if digit_diffs == 1 else 0.0
            dob_missing = 0.0
        else:
            dob_exact = np.nan
            dob_dm_swap_eq = np.nan
            dob_one_digit_diff = np.nan
            dob_missing = 1.0

        if by_l is not None and by_r is not None:
            birth_year_eq = 1.0 if by_l == by_r else 0.0
            birth_year_diff = float(abs(by_l - by_r))
        else:
            birth_year_eq = np.nan
            birth_year_diff = np.nan

        # Gender
        g_l = l_rec.get("gender", "U")
        g_r = r_rec.get("gender", "U")
        if g_l in {"M", "F"} and g_r in {"M", "F"}:
            gender_eq = 1.0 if g_l == g_r else 0.0
            gender_conflict = 1.0 if g_l != g_r else 0.0
            gender_missing = 0.0
        else:
            gender_eq = np.nan
            gender_conflict = 0.0
            gender_missing = 1.0

        # Phone
        ph_l = l_rec.get("phone")
        ph_r = r_rec.get("phone")
        if ph_l and ph_r:
            phone_exact = 1.0 if ph_l == ph_r else 0.0
            phone_last7_eq = 1.0 if ph_l[-7:] == ph_r[-7:] else 0.0
            phone_edit_dist = float(Levenshtein.distance(ph_l, ph_r))
            phone_missing = 0.0
        else:
            phone_exact = np.nan
            phone_last7_eq = np.nan
            phone_edit_dist = np.nan
            phone_missing = 1.0

        # Address
        addr_l = l_rec.get("address_norm")
        addr_r = r_rec.get("address_norm")
        pc_l = l_rec.get("postcode")
        pc_r = r_rec.get("postcode")
        if addr_l and addr_r:
            address_token_set_ratio = float(fuzz.token_set_ratio(addr_l, addr_r) / 100.0)
            h_l = l_rec.get("house_num")
            h_r = r_rec.get("house_num")
            house_num_eq = 1.0 if (h_l and h_r and h_l == h_r) else (0.0 if (h_l and h_r) else np.nan)
            address_missing = 0.0
        else:
            address_token_set_ratio = np.nan
            house_num_eq = np.nan
            address_missing = 1.0

        postcode_eq = 1.0 if (pc_l and pc_r and pc_l == pc_r) else (0.0 if (pc_l and pc_r) else np.nan)

        # Member number
        mem_l = l_rec.get("member_no_partial")
        mem_r = r_rec.get("member_no_partial")
        if mem_l and mem_r:
            member_exact_or_suffix = (
                1.0 if (mem_l == mem_r or mem_l.endswith(mem_r) or mem_r.endswith(mem_l)) else 0.0
            )
            member_missing = 0.0
        else:
            member_exact_or_suffix = np.nan
            member_missing = 1.0

        # Email (5th source: hospital)
        em_l = l_rec.get("email")
        em_r = r_rec.get("email")
        if em_l and em_r:
            email_exact = 1.0 if em_l == em_r else 0.0
            email_missing = 0.0
        else:
            email_exact = np.nan
            email_missing = 1.0

        # Context
        src_l = l_rec.get("source")
        src_r = r_rec.get("source")
        same_source = 1.0 if (src_l and src_r and src_l == src_r) else 0.0

        rd_l = l_rec.get("record_date")
        rd_r = r_rec.get("record_date")
        record_date_gap_days = float(abs((rd_l - rd_r).days)) if (rd_l and rd_r) else np.nan

        mk = _to_str(pair.get("matched_keys"))
        matched_keys_count = float(len([k for k in mk.split(",") if k.strip()])) if mk else 0.0

        rows.append(
            {
                "record_id_l": id_l,
                "record_id_r": id_r,
                "first_jw": first_jw,
                "first_lev": first_lev,
                "first_exact": first_exact,
                "first_canonical_eq": first_canonical_eq,
                "first_meta_eq": first_meta_eq,
                "first_initial_match": first_initial_match,
                "first_missing": first_missing,
                "last_jw": last_jw,
                "last_lev": last_lev,
                "last_exact": last_exact,
                "last_meta_eq": last_meta_eq,
                "last_contains": last_contains,
                "last_missing": last_missing,
                "name_swapped": name_swapped,
                "full_token_set_ratio": full_token_set_ratio,
                "sorted_tokens_eq": sorted_tokens_eq,
                "first_rarity_l": fr_l,
                "first_rarity_r": fr_r,
                "first_rarity_min": fr_min,
                "last_rarity_l": lr_l,
                "last_rarity_r": lr_r,
                "last_rarity_min": lr_min,
                "dob_exact": dob_exact,
                "dob_dm_swap_eq": dob_dm_swap_eq,
                "birth_year_eq": birth_year_eq,
                "birth_year_diff": birth_year_diff,
                "dob_one_digit_diff": dob_one_digit_diff,
                "dob_missing": dob_missing,
                "gender_eq": gender_eq,
                "gender_conflict": gender_conflict,
                "gender_missing": gender_missing,
                "phone_exact": phone_exact,
                "phone_last7_eq": phone_last7_eq,
                "phone_edit_dist": phone_edit_dist,
                "phone_missing": phone_missing,
                "address_token_set_ratio": address_token_set_ratio,
                "postcode_eq": postcode_eq,
                "house_num_eq": house_num_eq,
                "address_missing": address_missing,
                "member_exact_or_suffix": member_exact_or_suffix,
                "member_missing": member_missing,
                "email_exact": email_exact,
                "email_missing": email_missing,
                "same_source": same_source,
                "record_date_gap_days": record_date_gap_days,
                "matched_keys_count": matched_keys_count,
            }
        )

    return pd.DataFrame(rows, columns=cols)
