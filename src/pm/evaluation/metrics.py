"""Evaluation metrics and threshold tuning for entity resolution (Member 2)."""

from __future__ import annotations

from collections.abc import Callable

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score

from pm.matching.cluster import ClusterConfig


def _c2(n: int) -> int:
    return n * (n - 1) // 2


def pairwise_prf(pred: pd.DataFrame, truth: pd.DataFrame) -> dict[str, float]:
    """Pairwise precision/recall/F1 over pairs of records placed in the same entity."""
    if pred.empty or truth.empty:
        return {"precision": 0.0, "recall": 0.0, "f1": 0.0}

    df = pred[["record_id", "entity_id"]].merge(
        truth[["record_id", "entity_id"]],
        on="record_id",
        suffixes=("_p", "_t"),
    )
    if df.empty:
        return {"precision": 0.0, "recall": 0.0, "f1": 0.0}

    tp = int(df.groupby(["entity_id_p", "entity_id_t"]).size().map(_c2).sum())
    pred_pairs = int(df.groupby("entity_id_p").size().map(_c2).sum())
    true_pairs = int(df.groupby("entity_id_t").size().map(_c2).sum())

    if pred_pairs == 0 and true_pairs == 0:
        return {"precision": 1.0, "recall": 1.0, "f1": 1.0}

    p = tp / pred_pairs if pred_pairs else 1.0
    r = tp / true_pairs if true_pairs else 1.0
    f1 = (2.0 * p * r / (p + r)) if (p + r) else 0.0
    return {"precision": float(p), "recall": float(r), "f1": float(f1)}


def pair_pr_auc(labels: pd.Series | np.ndarray, probs: pd.Series | np.ndarray) -> float:
    """Compute pair-level Precision-Recall AUC."""
    y = np.asarray(labels, dtype=int)
    p = np.asarray(probs, dtype=float)
    if len(y) == 0 or len(np.unique(y)) < 2:
        return 0.0
    return float(average_precision_score(y, p))


def blocking_recall(
    candidates: pd.DataFrame,
    truth: pd.DataFrame,
    total_records: int | None = None,
) -> dict[str, float]:
    """Share of true matching pairs present in the candidates, plus the reduction ratio."""
    if truth.empty:
        return {"blocking_recall": 0.0, "reduction_ratio": 0.0, "candidate_count": 0.0, "true_pairs": 0.0}

    ent_map = dict(zip(truth["record_id"].astype(str), truth["entity_id"]))
    true_pairs = int(truth.groupby("entity_id").size().map(_c2).sum())

    if candidates.empty:
        return {
            "blocking_recall": 0.0 if true_pairs else 1.0,
            "reduction_ratio": 1.0,
            "candidate_count": 0.0,
            "true_pairs": float(true_pairs),
        }

    unique_pairs = {
        (min(str(r.record_id_l), str(r.record_id_r)), max(str(r.record_id_l), str(r.record_id_r)))
        for r in candidates.itertuples(index=False)
        if str(r.record_id_l) != str(r.record_id_r)
    }
    covered_true = sum(
        1
        for l_id, r_id in unique_pairs
        if l_id in ent_map and r_id in ent_map and ent_map[l_id] == ent_map[r_id]
    )
    n = total_records if total_records is not None else truth["record_id"].nunique()
    possible = _c2(int(n))
    recall = (covered_true / true_pairs) if true_pairs else 1.0
    reduction = 1.0 - (len(unique_pairs) / possible) if possible else 1.0
    return {
        "blocking_recall": float(recall),
        "reduction_ratio": float(reduction),
        "candidate_count": float(len(unique_pairs)),
        "true_pairs": float(true_pairs),
    }


def tune_thresholds(
    record_ids: list[str],
    scored_pairs: pd.DataFrame,
    truth: pd.DataFrame,
    cluster_fn: Callable[..., tuple[pd.DataFrame, pd.DataFrame]],
    records: pd.DataFrame | None = None,
    t_link_grid: tuple[float, ...] = (0.45, 0.55, 0.65, 0.75, 0.85),
    t_strong_grid: tuple[float, ...] = (0.70, 0.80, 0.90),
    max_size_grid: tuple[int, ...] = (6, 8, 12),
) -> tuple[ClusterConfig, dict[str, float]]:
    """Grid-search clustering hyperparameters on post-clustering pairwise F1."""
    best_cfg = ClusterConfig()
    best_metrics = {"precision": 0.0, "recall": 0.0, "f1": -1.0}

    for t_link in t_link_grid:
        for t_strong in t_strong_grid:
            if t_strong < t_link:
                continue
            for max_size in max_size_grid:
                cfg = ClusterConfig(
                    t_link=float(t_link),
                    t_strong=float(t_strong),
                    t_low=max(0.2, float(t_link) - 0.30),
                    max_size=int(max_size),
                )
                assignments, _ = cluster_fn(record_ids, scored_pairs, cfg, records=records)
                metrics = pairwise_prf(assignments, truth)
                if metrics["f1"] > best_metrics["f1"]:
                    best_metrics = metrics
                    best_cfg = cfg

    return best_cfg, best_metrics
