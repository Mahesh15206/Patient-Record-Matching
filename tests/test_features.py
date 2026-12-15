"""Unit tests for pair feature engineering (Member 2)."""

from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd

from pm.matching.features import build_features, compute_name_stats


def _make_record(
    record_id: str,
    first: str | None,
    last: str | None,
    dob: dt.date | None = dt.date(1990, 4, 3),
    first_canonical: str | None = None,
    gender: str = "M",
    phone: str | None = "5551234567",
) -> dict:
    full = " ".join(p for p in (first, last) if p) or None
    toks = " ".join(sorted(full.split())) if full else None
    return {
        "record_id": record_id,
        "source": "clinic",
        "first_name": first,
        "middle_name": None,
        "last_name": last,
        "full_name": full,
        "name_tokens_sorted": toks,
        "first_canonical": first_canonical or first,
        "first_metaphone": first[:3] if first else None,
        "last_metaphone": last[:3] if last else None,
        "dob": dob,
        "dob_ambiguous": False,
        "birth_year": dob.year if dob else None,
        "gender": gender,
        "phone": phone,
        "address_norm": "12 oak street",
        "postcode": "10001",
        "member_no_partial": "998877",
        "email": None,
        "record_date": dt.date(2024, 1, 1),
    }


def test_swapped_names_flag():
    recs = pd.DataFrame([_make_record("c:1", "john", "doe"), _make_record("l:1", "doe", "john")])
    pairs = pd.DataFrame([{"record_id_l": "c:1", "record_id_r": "l:1", "matched_keys": "bk_names"}])
    feats = build_features(pairs, recs, compute_name_stats(recs))
    assert feats.loc[0, "name_swapped"] == 1.0
    assert feats.loc[0, "sorted_tokens_eq"] == 1.0


def test_nickname_canonical_equal():
    recs = pd.DataFrame(
        [
            _make_record("c:1", "bill", "smith", first_canonical="william"),
            _make_record("l:1", "william", "smith", first_canonical="william"),
        ]
    )
    pairs = pd.DataFrame([{"record_id_l": "c:1", "record_id_r": "l:1", "matched_keys": "bk_lastmeta_by"}])
    feats = build_features(pairs, recs, compute_name_stats(recs))
    assert feats.loc[0, "first_canonical_eq"] == 1.0
    assert feats.loc[0, "first_exact"] == 0.0


def test_missing_dob_nan_and_flag():
    recs = pd.DataFrame(
        [
            _make_record("c:1", "alice", "taylor", dob=None, gender="F"),
            _make_record("l:1", "alice", "taylor", dob=dt.date(1988, 2, 14), gender="F"),
        ]
    )
    pairs = pd.DataFrame([{"record_id_l": "c:1", "record_id_r": "l:1", "matched_keys": "bk_phone"}])
    feats = build_features(pairs, recs, compute_name_stats(recs))
    assert np.isnan(feats.loc[0, "dob_exact"])
    assert feats.loc[0, "dob_missing"] == 1.0


def test_rare_name_has_higher_rarity_than_common_name():
    recs = pd.DataFrame(
        [
            _make_record("c:1", "john", "smith"),
            _make_record("c:2", "john", "smith"),
            _make_record("c:3", "john", "smith"),
            _make_record("c:4", "xylia", "quackenbush"),
        ]
    )
    stats = compute_name_stats(recs)
    pairs = pd.DataFrame(
        [
            {"record_id_l": "c:1", "record_id_r": "c:2", "matched_keys": "bk_lastmeta_by"},
            {"record_id_l": "c:4", "record_id_r": "c:4", "matched_keys": "bk_lastmeta_by"},
        ]
    )
    feats = build_features(pairs, recs, stats)
    assert feats.loc[1, "last_rarity_min"] > feats.loc[0, "last_rarity_min"]


def test_email_exact_and_missing():
    r1 = _make_record("c:1", "alice", "rao")
    r2 = _make_record("h:1", "alice", "rao")
    r3 = _make_record("h:2", "alice", "rao")
    r1["email"] = "alice.rao@example.com"
    r2["email"] = "alice.rao@example.com"
    r3["email"] = "other@example.com"
    recs = pd.DataFrame([r1, r2, r3])
    pairs = pd.DataFrame(
        [
            {"record_id_l": "c:1", "record_id_r": "h:1", "matched_keys": "bk_email"},
            {"record_id_l": "c:1", "record_id_r": "h:2", "matched_keys": "bk_names"},
        ]
    )
    feats = build_features(pairs, recs, compute_name_stats(recs))
    assert feats.loc[0, "email_exact"] == 1.0
    assert feats.loc[0, "email_missing"] == 0.0
    assert feats.loc[1, "email_exact"] == 0.0
