"""Score candidate pairs (Member 2). Produces ScoredPairs (contract 3.3)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pandas as pd

from pm.config import ROOT, settings
from pm.contracts import SCORED_COLUMNS, check_columns
from pm.matching import features, review, train


def score_pairs(model: train.Model, feat_df: pd.DataFrame) -> pd.DataFrame:
    """Score candidate pair features and return ScoredPairs (contract 3.3)."""
    if feat_df.empty:
        return pd.DataFrame(columns=SCORED_COLUMNS)

    probs = model.predict_proba(feat_df)
    out = pd.DataFrame(
        {
            "record_id_l": feat_df["record_id_l"].astype(str).values,
            "record_id_r": feat_df["record_id_r"].astype(str).values,
            "prob": probs.astype(float),
            "model_version": model.model_version,
        },
        columns=SCORED_COLUMNS,
    )
    return check_columns(out, SCORED_COLUMNS, "ScoredPairs")


def score_candidates_in_chunks(
    model: train.Model,
    pairs: pd.DataFrame,
    records: pd.DataFrame,
    stats: features.NameStats | None = None,
    chunk_size: int = 100_000,
) -> pd.DataFrame:
    """Build features and score candidate pairs in memory-bounded chunks."""
    if pairs.empty:
        return pd.DataFrame(columns=SCORED_COLUMNS)
    if len(pairs) <= chunk_size:
        feat_df = features.build_features(pairs, records, stats)
        return score_pairs(model, feat_df)

    parts: list[pd.DataFrame] = []
    for start in range(0, len(pairs), chunk_size):
        chunk_pairs = pairs.iloc[start : start + chunk_size]
        chunk_feats = features.build_features(chunk_pairs, records, stats)
        parts.append(score_pairs(model, chunk_feats))
    return pd.concat(parts, ignore_index=True)


def make_scorer(
    model: train.Model | None = None,
    name_stats: features.NameStats | None = None,
    include_reason: bool = True,
) -> Callable[[pd.DataFrame, pd.DataFrame], pd.DataFrame]:
    """Build a `scorer(pairs, records) -> ScoredPairs` callable for incremental linking."""
    active_model = model
    active_stats = name_stats
    if active_model is None:
        cfg = settings()
        model_path = ROOT / cfg["paths"]["model_path"]
        meta_path = ROOT / cfg["paths"]["model_meta_path"]
        if active_stats is None:
            active_stats = train.load_name_stats(model_path.parent / "name_stats.json")
        if Path(meta_path).exists():
            active_model = train.Model.load(model_path, meta_path)
        else:
            active_model = train.Model(
                model_type="rules",
                feature_columns=list(features.FEATURE_COLUMNS),
                model_version=f"rules-{train.default_model_version()}",
                trained_at="",
            )
    elif active_stats is None:
        active_stats = features.NameStats()

    def _scorer(pairs: pd.DataFrame, records: pd.DataFrame) -> pd.DataFrame:
        if pairs.empty:
            cols = [*SCORED_COLUMNS, "reason"] if include_reason else SCORED_COLUMNS
            return pd.DataFrame(columns=cols)
        feat_df = features.build_features(pairs, records, active_stats)
        scored = score_pairs(active_model, feat_df)
        if include_reason:
            scored["reason"] = review.explain_pairs(active_model, feat_df).values
        return scored

    return _scorer
