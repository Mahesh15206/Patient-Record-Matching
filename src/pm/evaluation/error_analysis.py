"""Error analysis for false merges and missed links (Member 2)."""

from __future__ import annotations

from collections import Counter
from itertools import combinations
from typing import Any

import pandas as pd


def _source_pair(src_l: Any, src_r: Any) -> str:
    a, b = str(src_l or "unknown"), str(src_r or "unknown")
    return " - ".join(sorted([a, b]))


def _disagreeing_fields(rec_l: dict[str, Any], rec_r: dict[str, Any]) -> list[str]:
    disagreed: list[str] = []
    for field in ("first_name", "last_name", "dob", "gender", "phone", "address_norm"):
        v_l = rec_l.get(field)
        v_r = rec_r.get(field)
        if pd.notna(v_l) and pd.notna(v_r) and str(v_l) and str(v_r) and str(v_l) != str(v_r):
            disagreed.append(field)
    return disagreed or ["missing_or_ambiguous_fields"]


def _format_record_summary(rec: dict[str, Any]) -> dict[str, Any]:
    return {
        "record_id": rec.get("record_id"),
        "source": rec.get("source"),
        "full_name": rec.get("full_name"),
        "dob": str(rec.get("dob")) if rec.get("dob") is not None else None,
        "gender": rec.get("gender"),
        "phone": rec.get("phone"),
        "address_norm": rec.get("address_norm"),
    }


def analyze_errors(
    pred: pd.DataFrame,
    truth: pd.DataFrame,
    records: pd.DataFrame,
    scored_pairs: pd.DataFrame | None = None,
    max_examples: int = 10,
) -> dict[str, Any]:
    """Break down false merges and missed links by source pair and disagreeing field."""
    merged = pred[["record_id", "entity_id"]].merge(
        truth[["record_id", "entity_id"]],
        on="record_id",
        suffixes=("_pred", "_true"),
    )
    if merged.empty:
        return {
            "false_merges_count": 0,
            "missed_links_count": 0,
            "false_merges_by_source_pair": {},
            "missed_links_by_source_pair": {},
            "false_merges_by_field": {},
            "missed_links_by_field": {},
            "false_merge_examples": [],
            "missed_link_examples": [],
        }

    pred_map = dict(zip(merged["record_id"].astype(str), merged["entity_id_pred"]))
    true_map = dict(zip(merged["record_id"].astype(str), merged["entity_id_true"]))
    hh_map = (
        dict(zip(truth["record_id"].astype(str), truth["household_id"].astype(str)))
        if "household_id" in truth.columns
        else {}
    )

    rec_lookup = {str(row["record_id"]): row for row in records.to_dict(orient="records")}
    prob_lookup: dict[tuple[str, str], float] = {}
    if scored_pairs is not None and not scored_pairs.empty:
        for row in scored_pairs.itertuples(index=False):
            key = (
                min(str(row.record_id_l), str(row.record_id_r)),
                max(str(row.record_id_l), str(row.record_id_r)),
            )
            prob_lookup[key] = float(row.prob)

    pred_pairs: set[tuple[str, str]] = set()
    for _, grp in merged.groupby("entity_id_pred"):
        ids = sorted(grp["record_id"].astype(str).tolist())
        for a, b in combinations(ids, 2):
            pred_pairs.add((a, b))

    true_pairs: set[tuple[str, str]] = set()
    for _, grp in merged.groupby("entity_id_true"):
        ids = sorted(grp["record_id"].astype(str).tolist())
        for a, b in combinations(ids, 2):
            true_pairs.add((a, b))

    false_merges = sorted(pred_pairs - true_pairs)
    missed_links = sorted(true_pairs - pred_pairs)

    fm_src: Counter[str] = Counter()
    fm_fld: Counter[str] = Counter()
    fm_examples: list[dict[str, Any]] = []
    same_hh_fm = 0
    namesake_fm = 0
    for a, b in false_merges:
        rec_l = rec_lookup.get(a, {"record_id": a})
        rec_r = rec_lookup.get(b, {"record_id": b})
        sp = _source_pair(rec_l.get("source"), rec_r.get("source"))
        fields = _disagreeing_fields(rec_l, rec_r)
        fm_src[sp] += 1
        for f in fields:
            fm_fld[f] += 1
        same_hh = bool(hh_map and hh_map.get(a) and hh_map.get(a) == hh_map.get(b))
        is_namesake = bool(
            not same_hh
            and rec_l.get("full_name")
            and rec_l.get("full_name") == rec_r.get("full_name")
        )
        if same_hh:
            same_hh_fm += 1
        elif is_namesake:
            namesake_fm += 1
        if len(fm_examples) < max_examples:
            fm_examples.append(
                {
                    "left": _format_record_summary(rec_l),
                    "right": _format_record_summary(rec_r),
                    "prob": prob_lookup.get((a, b)),
                    "disagreed_fields": fields,
                    "same_household_lookalike": same_hh,
                    "namesake": is_namesake,
                    "true_entities": [true_map.get(a), true_map.get(b)],
                }
            )

    ml_src: Counter[str] = Counter()
    ml_fld: Counter[str] = Counter()
    ml_examples: list[dict[str, Any]] = []
    for a, b in missed_links:
        rec_l = rec_lookup.get(a, {"record_id": a})
        rec_r = rec_lookup.get(b, {"record_id": b})
        sp = _source_pair(rec_l.get("source"), rec_r.get("source"))
        fields = _disagreeing_fields(rec_l, rec_r)
        ml_src[sp] += 1
        for f in fields:
            ml_fld[f] += 1
        if len(ml_examples) < max_examples:
            ml_examples.append(
                {
                    "left": _format_record_summary(rec_l),
                    "right": _format_record_summary(rec_r),
                    "prob": prob_lookup.get((a, b)),
                    "disagreed_fields": fields,
                    "pred_entities": [pred_map.get(a), pred_map.get(b)],
                }
            )

    return {
        "false_merges_count": len(false_merges),
        "missed_links_count": len(missed_links),
        "same_household_false_merges": same_hh_fm,
        "namesake_false_merges": namesake_fm,
        "false_merges_by_source_pair": dict(fm_src),
        "missed_links_by_source_pair": dict(ml_src),
        "false_merges_by_field": dict(fm_fld),
        "missed_links_by_field": dict(ml_fld),
        "false_merge_examples": fm_examples,
        "missed_link_examples": ml_examples,
    }
