"""Human-readable reasons for uncertain pairs (Member 2)."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

_FEATURE_PHRASES: dict[str, tuple[str, str]] = {
    "dob_exact": ("DOB matches", "DOB differs"),
    "dob_dm_swap_eq": ("DOB day/month swapped", "DOB day/month not swapped"),
    "dob_one_digit_diff": ("DOB differs by 1 digit", "DOB differs by >1 digit"),
    "phone_exact": ("phone matches", "phone differs"),
    "phone_last7_eq": ("last 7 phone digits match", "phone suffix differs"),
    "first_jw": ("first name similar", "first name differs"),
    "first_canonical_eq": ("nickname/first name matches", "canonical first name differs"),
    "last_jw": ("last name similar", "last name differs"),
    "name_swapped": ("first/last names appear swapped", "names not swapped"),
    "address_token_set_ratio": ("address similar", "address differs"),
    "postcode_eq": ("postcode matches", "postcode differs"),
    "member_exact_or_suffix": ("member ID matches", "member ID differs"),
    "email_exact": ("email matches", "email differs"),
    "gender_conflict": ("gender matches", "gender conflicts"),
    "same_source": ("same source", "different sources"),
}


def build_review_reason(
    feat_row: dict[str, Any] | None = None,
    feature_columns: list[str] | None = None,
    contribs: np.ndarray | None = None,
    rec_l: dict[str, Any] | None = None,
    rec_r: dict[str, Any] | None = None,
    prob: float = 0.5,
    cut_reason: str | None = None,
    top_k: int = 3,
) -> str:
    """Turn feature signals and optional LightGBM SHAP contributions into plain English."""
    parts: list[str] = []
    if cut_reason:
        parts.append(cut_reason)

    feat = feat_row or {}

    if feat:
        if feat.get("dob_exact") == 1.0 and feat.get("phone_exact") == 1.0:
            parts.append("DOB and phone match")
        elif feat.get("dob_exact") == 1.0:
            parts.append("DOB matches")
        elif feat.get("dob_dm_swap_eq") == 1.0:
            parts.append("DOB matches after day/month swap")
        elif feat.get("dob_one_digit_diff") == 1.0:
            parts.append("DOB differs by 1 digit")
        elif feat.get("dob_missing") == 1.0:
            parts.append("DOB missing")
        elif feat.get("dob_exact") == 0.0:
            parts.append("DOB differs")

        if feat.get("phone_exact") == 1.0 and feat.get("dob_exact") != 1.0:
            parts.append("phone matches")
        elif feat.get("phone_exact") == 0.0:
            parts.append("phone differs")

        if feat.get("name_swapped") == 1.0:
            parts.append("first and last name swapped")
        else:
            last_jw = feat.get("last_jw")
            if last_jw is not None and not np.isnan(last_jw):
                if last_jw < 0.85:
                    parts.append(f"last name differs (Jaro-Winkler {last_jw:.2f})")
                elif last_jw >= 0.95:
                    parts.append("last name matches")

            first_jw = feat.get("first_jw")
            if feat.get("first_canonical_eq") == 1.0 and feat.get("first_exact") == 0.0:
                parts.append("nickname match on first name")
            elif first_jw is not None and not np.isnan(first_jw) and first_jw < 0.85:
                parts.append(f"first name differs (Jaro-Winkler {first_jw:.2f})")

        if feat.get("gender_conflict") == 1.0:
            parts.append("gender conflict")
        if feat.get("same_source") == 0.0:
            parts.append("different sources")

    if contribs is not None and feature_columns:
        top_idx = np.argsort(np.abs(contribs))[::-1][:top_k]
        for idx in top_idx:
            col = feature_columns[int(idx)]
            val = float(contribs[int(idx)])
            if abs(val) < 0.05 or col not in _FEATURE_PHRASES:
                continue
            pos_phrase, neg_phrase = _FEATURE_PHRASES[col]
            phrase = pos_phrase if val > 0 else neg_phrase
            if phrase not in parts and not any(phrase.split()[0].lower() in p.lower() for p in parts):
                parts.append(phrase)

    if not parts and rec_l and rec_r:
        if rec_l.get("source") != rec_r.get("source"):
            parts.append("different sources")
        parts.append(f"borderline match score ({prob:.2f})")

    if not parts:
        parts.append(f"uncertain match score ({prob:.2f})")

    deduped = list(dict.fromkeys(parts))
    return "; ".join(deduped[:4])


def explain_pairs(model, features: pd.DataFrame, top_k: int = 3) -> pd.Series:
    """Return a plain-English reason string for each row in `features`."""
    if features.empty:
        return pd.Series(dtype=str)

    probs = model.predict_proba(features) if model is not None else np.full(len(features), 0.5)
    contribs = model.predict_contrib(features) if model is not None else None
    feat_cols = getattr(model, "feature_columns", None)

    reasons: list[str] = []
    for idx, row in enumerate(features.to_dict(orient="records")):
        reasons.append(
            build_review_reason(
                feat_row=row,
                feature_columns=feat_cols,
                contribs=contribs[idx] if contribs is not None else None,
                prob=float(probs[idx]),
                top_k=top_k,
            )
        )
    return pd.Series(reasons, index=features.index, dtype="object")
