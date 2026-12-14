"""Ablation, threshold curve, and markdown evaluation report generator (Member 2)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from pm.evaluation import metrics
from pm.matching import cluster, score, train

RARITY_COLS: tuple[str, ...] = (
    "first_rarity_l",
    "first_rarity_r",
    "first_rarity_min",
    "last_rarity_l",
    "last_rarity_r",
    "last_rarity_min",
)

SWAP_COLS: tuple[str, ...] = (
    "name_swapped",
    "full_token_set_ratio",
    "sorted_tokens_eq",
)


def threshold_curve(
    record_ids: list[str],
    scored_pairs: pd.DataFrame,
    truth: pd.DataFrame,
    records: pd.DataFrame | None = None,
    thresholds: tuple[float, ...] = (0.35, 0.45, 0.55, 0.65, 0.75, 0.85),
    t_strong: float = 0.85,
    max_size: int = 8,
) -> list[dict[str, float]]:
    """Evaluate pairwise precision, recall, F1, and review queue size across `t_link` values."""
    rows: list[dict[str, float]] = []
    for t_link in thresholds:
        cfg = cluster.ClusterConfig(
            t_link=float(t_link),
            t_strong=max(float(t_link), float(t_strong)),
            t_low=max(0.15, float(t_link) - 0.30),
            max_size=int(max_size),
        )
        assign, review = cluster.cluster(record_ids, scored_pairs, cfg, records=records)
        prf = metrics.pairwise_prf(assign, truth)
        rows.append(
            {
                "t_link": float(t_link),
                "precision": prf["precision"],
                "recall": prf["recall"],
                "f1": prf["f1"],
                "review_count": float(len(review)),
            }
        )
    return rows


def compute_ablation(
    train_feats: pd.DataFrame,
    y_train: pd.Series,
    g_train: pd.Series,
    val_records: pd.DataFrame,
    val_feats: pd.DataFrame,
    val_truth: pd.DataFrame,
    cfg: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Measure incremental effect of rarity, swap features, cluster splitting, and cannot-link rules."""
    base_cfg = cluster.ClusterConfig.from_mapping(cfg)
    val_ids = val_records["record_id"].astype(str).tolist()
    y_val, _ = train.build_pair_labels_and_groups(val_feats[["record_id_l", "record_id_r"]], val_truth)

    def _masked_feats(df: pd.DataFrame, drop_cols: tuple[str, ...]) -> pd.DataFrame:
        out = df.copy()
        for col in drop_cols:
            if col in out.columns:
                out[col] = 0.0
        return out

    # Step 1: No rarity, no swap, no cluster splitting, no cannot-link
    tr_base = _masked_feats(train_feats, (*RARITY_COLS, *SWAP_COLS))
    va_base = _masked_feats(val_feats, (*RARITY_COLS, *SWAP_COLS))
    m_base = train.train_model(tr_base, y_train, g_train, model_type="lightgbm")
    s_base = score.score_pairs(m_base, va_base)
    simple_cfg = cluster.ClusterConfig(
        t_link=base_cfg.t_link,
        t_strong=0.0,  # disables weak-edge split
        t_low=base_cfg.t_low,
        max_size=10_000,
    )
    a1, _ = cluster.cluster(val_ids, s_base, simple_cfg, records=None)
    p1 = metrics.pairwise_prf(a1, val_truth)

    # Step 2: + Name rarity
    tr_rar = _masked_feats(train_feats, SWAP_COLS)
    va_rar = _masked_feats(val_feats, SWAP_COLS)
    m_rar = train.train_model(tr_rar, y_train, g_train, model_type="lightgbm")
    s_rar = score.score_pairs(m_rar, va_rar)
    a2, _ = cluster.cluster(val_ids, s_rar, simple_cfg, records=None)
    p2 = metrics.pairwise_prf(a2, val_truth)

    # Step 3: + Swap features
    m_full = train.train_model(train_feats, y_train, g_train, model_type="lightgbm")
    s_full = score.score_pairs(m_full, val_feats)
    a3, _ = cluster.cluster(val_ids, s_full, simple_cfg, records=None)
    p3 = metrics.pairwise_prf(a3, val_truth)

    # Step 4: + Cluster splitting
    a4, _ = cluster.cluster(val_ids, s_full, base_cfg, records=None)
    p4 = metrics.pairwise_prf(a4, val_truth)

    # Step 5: + Hard cannot-link rules
    a5, _ = cluster.cluster(val_ids, s_full, base_cfg, records=val_records)
    p5 = metrics.pairwise_prf(a5, val_truth)

    steps = [
        ("Base features + connected components", s_base, p1),
        ("+ Name rarity features", s_rar, p2),
        ("+ Swap & token-set features", s_full, p3),
        ("+ Risky-component splitting", s_full, p4),
        ("+ Hard cannot-link rules", s_full, p5),
    ]
    return [
        {
            "step": name,
            "pr_auc": metrics.pair_pr_auc(y_val, scored["prob"]) if not scored.empty else 0.0,
            **prf,
        }
        for name, scored, prf in steps
    ]


def render_evaluation_markdown(report: dict[str, Any], out_path: str | Path = "docs/evaluation.md") -> Path:
    """Render `docs/evaluation.md` directly from evaluation report metrics."""
    lines: list[str] = [
        "# Evaluation Report",
        "",
        f"- **Model version:** `{report.get('model_version', 'unknown')}`",
        f"- **Pair PR-AUC:** `{report.get('pair_pr_auc', 0.0):.4f}`",
        f"- **Review queue items:** `{report.get('review_queue_size', 0)}`",
        "",
    ]

    blk = report.get("blocking", {})
    if blk:
        lines.extend(
            [
                "## 1. Blocking",
                "",
                "| Metric | Value |",
                "|---|---|",
                f"| Blocking recall | {blk.get('blocking_recall', 0.0):.4f} |",
                f"| Reduction ratio | {blk.get('reduction_ratio', 0.0):.4f} |",
                f"| Candidate pairs | {int(blk.get('candidate_count', 0))} |",
                f"| True pairs | {int(blk.get('true_pairs', 0))} |",
                "",
            ]
        )

    pw = report.get("pairwise", {})
    if pw:
        lines.extend(
            [
                "## 2. Clustering Performance",
                "",
                "| Precision | Recall | F1 |",
                "|---|---|---|",
                f"| {pw.get('precision', 0.0):.4f} | {pw.get('recall', 0.0):.4f} | {pw.get('f1', 0.0):.4f} |",
                "",
            ]
        )

    comp = report.get("model_comparison", {})
    if comp:
        lines.extend(
            [
                "## 3. Model Comparison",
                "",
                "| Model | Pair PR-AUC | Pairwise P | Pairwise R | Pairwise F1 |",
                "|---|---|---|---|---|",
            ]
        )
        for name, vals in comp.items():
            lines.append(
                f"| {name} | {vals.get('pr_auc', 0.0):.4f} | {vals.get('precision', 0.0):.4f} | "
                f"{vals.get('recall', 0.0):.4f} | {vals.get('f1', 0.0):.4f} |"
            )
        lines.append("")

    ablation = report.get("ablation", [])
    if ablation:
        lines.extend(
            [
                "## 4. Ablation Study",
                "",
                "| Configuration | PR-AUC | Precision | Recall | F1 |",
                "|---|---|---|---|---|",
            ]
        )
        for row in ablation:
            lines.append(
                f"| {row['step']} | {row.get('pr_auc', 0.0):.4f} | {row.get('precision', 0.0):.4f} | "
                f"{row.get('recall', 0.0):.4f} | {row.get('f1', 0.0):.4f} |"
            )
        lines.append("")

    curve = report.get("threshold_curve", [])
    if curve:
        lines.extend(
            [
                "## 5. Threshold Curve (`t_link`)",
                "",
                "| `t_link` | Precision | Recall | F1 | Review Queue |",
                "|---|---|---|---|---|",
            ]
        )
        for row in curve:
            lines.append(
                f"| {row['t_link']:.2f} | {row['precision']:.4f} | {row['recall']:.4f} | "
                f"{row['f1']:.4f} | {int(row['review_count'])} |"
            )
        lines.append("")

    feat_imp = report.get("top_feature_importance", [])
    if feat_imp:
        lines.extend(
            [
                "## 6. Top Feature Importance (Gain)",
                "",
                "| Feature | Gain |",
                "|---|---|",
            ]
        )
        for item in feat_imp[:12]:
            lines.append(f"| `{item['feature']}` | {item['importance']:.2f} |")
        lines.append("")

    ea = report.get("error_analysis", {})
    if ea:
        lines.extend(
            [
                "## 7. Error Analysis",
                "",
                f"- **False merges:** {ea.get('false_merges_count', 0)}",
                f"- **Missed links:** {ea.get('missed_links_count', 0)}",
                f"- **False merges by field:** `{ea.get('false_merges_by_field', {})}`",
                f"- **Missed links by field:** `{ea.get('missed_links_by_field', {})}`",
                "",
            ]
        )

    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(lines), encoding="utf-8")
    return p
