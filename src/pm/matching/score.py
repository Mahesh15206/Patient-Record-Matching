"""Score candidate pairs (Member 2). Produces ScoredPairs (contract 3.3)."""

from __future__ import annotations

import pandas as pd

from pm.contracts import SCORED_COLUMNS, check_columns
from pm.matching.train import Model


def score_pairs(model: Model, features: pd.DataFrame) -> pd.DataFrame:
    """Score candidate pair features and return ScoredPairs (contract 3.3)."""
    if features.empty:
        return pd.DataFrame(columns=SCORED_COLUMNS)

    probs = model.predict_proba(features)
    out = pd.DataFrame(
        {
            "record_id_l": features["record_id_l"].astype(str).values,
            "record_id_r": features["record_id_r"].astype(str).values,
            "prob": probs.astype(float),
            "model_version": model.model_version,
        },
        columns=SCORED_COLUMNS,
    )
    return check_columns(out, SCORED_COLUMNS, "ScoredPairs")
