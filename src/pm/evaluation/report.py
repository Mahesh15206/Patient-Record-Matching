"""Ablation, threshold curve, and markdown evaluation report generator (Member 2)."""

from __future__ import annotations

from html import escape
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
    min_keep = min(max(0.15, float(t) - 0.30) for t in thresholds) if thresholds else 0.15
    filtered_scored = (
        scored_pairs[scored_pairs["prob"] >= min_keep] if not scored_pairs.empty else scored_pairs
    )
    rows: list[dict[str, float]] = []
    for t_link in thresholds:
        cfg = cluster.ClusterConfig(
            t_link=float(t_link),
            t_strong=max(float(t_link), float(t_strong)),
            t_low=max(0.15, float(t_link) - 0.30),
            max_size=int(max_size),
        )
        assign, review = cluster.cluster(record_ids, filtered_scored, cfg, records=records)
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


def review_queue_metrics(review_df: pd.DataFrame, truth: pd.DataFrame) -> dict[str, Any]:
    """Summarize review queue volume and precision/recall impact if human-resolved (Section 12)."""
    if review_df.empty or truth.empty:
        return {
            "count": len(review_df),
            "true_matches_in_queue": 0,
            "false_pairs_in_queue": len(review_df),
            "queue_match_rate": 0.0,
            "human_resolved_precision": 1.0 if not review_df.empty else 0.0,
        }

    ent_map = dict(zip(truth["record_id"].astype(str), truth["entity_id"]))
    true_hits = 0
    for row in review_df.itertuples(index=False):
        e_l = ent_map.get(str(row.record_id_l))
        e_r = ent_map.get(str(row.record_id_r))
        if e_l is not None and e_r is not None and e_l == e_r:
            true_hits += 1
    total = len(review_df)
    return {
        "count": total,
        "true_matches_in_queue": true_hits,
        "false_pairs_in_queue": total - true_hits,
        "queue_match_rate": float(true_hits / total) if total else 0.0,
        "human_resolved_precision": 1.0,
    }


def render_evaluation_markdown(report: dict[str, Any], out_path: str | Path = "docs/evaluation.md") -> Path:
    """Render `docs/evaluation.md` directly from evaluation report metrics."""
    lines: list[str] = [
        "# Evaluation Report",
        "",
        f"- **Model version:** `{report.get('model_version', 'unknown')}`",
        f"- **Pair PR-AUC:** `{report.get('pair_pr_auc', 0.0):.4f}`",
        f"- **Review queue items:** `{report.get('review_queue_size', 0)}`",
        "- **Split & tuning policy:** All model training and threshold tuning used the dev split (`data/splits/dev`, `data/truth/dev_truth.csv`) only. The 40,004-record test split (`data/splits/test`) was sealed by `scripts/split_data.py` (seed `20261215`) before modelling.",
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
                "## 2. Clustering Performance (Dev)",
                "",
                "| Precision | Recall | F1 |",
                "|---|---|---|",
                f"| {pw.get('precision', 0.0):.4f} | {pw.get('recall', 0.0):.4f} | {pw.get('f1', 0.0):.4f} |",
                "",
            ]
        )

    sealed = report.get("sealed_test", {})
    late = report.get("late_batch", {})
    if sealed or late:
        lines.extend(
            [
                "### Sealed Test & Late-Batch Evaluation",
                "",
                "| Evaluation | Precision | Recall | F1 |",
                "|---|---|---|---|",
            ]
        )
        if sealed.get("rules"):
            r = sealed["rules"]
            lines.append(
                f"| Sealed test — Rules baseline (40,004) | {r['precision']:.4f} | {r['recall']:.4f} | {r['f1']:.4f} |"
            )
        if sealed.get("model"):
            m = sealed["model"]
            lines.append(
                f"| Sealed test — LightGBM (`predictions.csv`) | {m['precision']:.4f} | {m['recall']:.4f} | {m['f1']:.4f} |"
            )
        if late.get("test_plus_late"):
            lt = late["test_plus_late"]
            lines.append(
                f"| Sealed test + late batch (`link_incremental`) | {lt['precision']:.4f} | {lt['recall']:.4f} | {lt['f1']:.4f} |"
            )
        lines.append("")
        if late:
            dec = late.get("decisions", {})
            test_after = late.get("test_only_after_late", {})
            lines.extend(
                [
                    f"- **Late-batch records (`data/splits/late_test`):** {late.get('late_records', 0)} "
                    f"(decisions: `new_entity={dec.get('new_entity', 0)}`, "
                    f"`joined_existing={dec.get('joined_existing', 0)}`, "
                    f"`joined_existing_review={dec.get('joined_existing_review', 0)}`)",
                    f"- **Test-only metrics after late batch:** P={test_after.get('precision', 0.0):.4f}, "
                    f"R={test_after.get('recall', 0.0):.4f}, F1={test_after.get('f1', 0.0):.4f}",
                    "- **Incremental linking rule:** The incremental linker (`pm.persist.incremental.link_incremental`) sends multi-entity matches to `review_queue` instead of auto-merging existing entities (see [`data_model.md`](data_model.md)).",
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
                f"- **False merges:** {ea.get('false_merges_count', 0)} "
                f"(same-household twins/families: {ea.get('same_household_false_merges', 0)}, "
                f"cross-household namesakes: {ea.get('namesake_false_merges', 0)})",
                f"- **Missed links:** {ea.get('missed_links_count', 0)}",
                "",
            ]
        )
        fm_src = ea.get("false_merges_by_source_pair", {})
        ml_src = ea.get("missed_links_by_source_pair", {})
        if fm_src or ml_src:
            lines.extend(["| Source pair | False merges | Missed links |", "|---|---|---|"])
            for sp in sorted(set(fm_src) | set(ml_src)):
                lines.append(f"| {sp} | {fm_src.get(sp, 0)} | {ml_src.get(sp, 0)} |")
            lines.append("")

        fm_fld = ea.get("false_merges_by_field", {})
        ml_fld = ea.get("missed_links_by_field", {})
        if fm_fld or ml_fld:
            lines.extend(["| Disagreeing field | False merges | Missed links |", "|---|---|---|"])
            for fld in sorted(set(fm_fld) | set(ml_fld)):
                lines.append(f"| `{fld}` | {fm_fld.get(fld, 0)} | {ml_fld.get(fld, 0)} |")
            lines.append("")

        for heading, key in (
            ("Sample False Merges", "false_merge_examples"),
            ("Sample Missed Links", "missed_link_examples"),
        ):
            examples = ea.get(key, [])
            if examples:
                lines.extend([f"### {heading}", ""])
                for idx, ex in enumerate(examples[:5], start=1):
                    l_rec, r_rec = ex["left"], ex["right"]
                    lines.append(
                        f"{idx}. `{l_rec.get('record_id')}` ({l_rec.get('full_name')}, {l_rec.get('dob')}, "
                        f"{l_rec.get('gender')}, {l_rec.get('phone')}) vs "
                        f"`{r_rec.get('record_id')}` ({r_rec.get('full_name')}, {r_rec.get('dob')}, "
                        f"{r_rec.get('gender')}, {r_rec.get('phone')}) — "
                        f"prob={ex.get('prob')}, disagreed={ex.get('disagreed_fields')}"
                    )
                lines.append("")

    rq = report.get("review_queue_metrics", {})
    if rq:
        lines.extend(
            [
                "## 8. Review Queue Analysis",
                "",
                f"- **Items routed to review:** {rq.get('count', 0)}",
                f"- **True matches in queue:** {rq.get('true_matches_in_queue', 0)}",
                f"- **False pairs in queue:** {rq.get('false_pairs_in_queue', 0)}",
                f"- **Queue match rate:** {rq.get('queue_match_rate', 0.0):.4f}",
                "",
            ]
        )

    lines.extend(
        [
            "## 9. How to Reproduce",
            "",
            "```bash",
            "make data data-verify migrate load train predict evaluate-test evaluate-late",
            "```",
            "",
            "Run `make evaluate` afterward to refresh `reports/metrics.json` and this report using dev metrics plus `reports/test_metrics.json` and `reports/late_metrics.json`.",
            "",
        ]
    )

    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(lines), encoding="utf-8")
    return p


def render_feature_importance_svg(
    feat_imp: list[dict[str, Any]],
    out_path: str | Path = "reports/feature_importance.svg",
    top_n: int = 12,
) -> Path:
    """Render a dependency-free SVG horizontal bar chart of LightGBM gain importance."""
    items = feat_imp[:top_n]
    width, bar_h, pad_l, pad_r, pad_t = 760, 26, 210, 80, 42
    height = pad_t + max(len(items), 1) * bar_h + 24
    max_val = max((float(x.get("importance", 0.0)) for x in items), default=1.0) or 1.0
    plot_w = width - pad_l - pad_r

    svg = [
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            'style="font-family:Arial,sans-serif;background:#fff">'
        ),
        (
            f'<text x="{pad_l}" y="26" font-size="15" font-weight="bold" fill="#111">'
            "LightGBM Feature Importance (Gain)</text>"
        ),
    ]
    for idx, item in enumerate(items):
        y = pad_t + idx * bar_h
        val = float(item.get("importance", 0.0))
        bw = (val / max_val) * plot_w
        name = escape(str(item.get("feature", "")))
        svg.append(
            f'<text x="{pad_l - 8}" y="{y + 16}" font-size="12" text-anchor="end" fill="#222">{name}</text>'
        )
        svg.append(
            f'<rect x="{pad_l}" y="{y + 4}" width="{bw:.1f}" height="16" rx="3" fill="#2563eb"/>'
        )
        svg.append(
            f'<text x="{pad_l + bw + 6:.1f}" y="{y + 16}" font-size="11" fill="#444">{val:.1f}</text>'
        )
    svg.append("</svg>")

    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(svg), encoding="utf-8")
    return p


def render_threshold_curve_svg(
    curve: list[dict[str, float]],
    out_path: str | Path = "reports/threshold_curve.svg",
) -> Path:
    """Render a dependency-free SVG chart of Precision, Recall, and F1 vs t_link."""
    width, height = 680, 320
    pad_l, pad_r, pad_t, pad_b = 60, 120, 40, 45
    plot_w = width - pad_l - pad_r
    plot_h = height - pad_t - pad_b

    svg = [
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            'style="font-family:Arial,sans-serif;background:#fff">'
        ),
        (
            f'<text x="{pad_l}" y="24" font-size="15" font-weight="bold" fill="#111">'
            "Post-Clustering P/R/F1 vs t_link</text>"
        ),
        f'<line x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{pad_t + plot_h}" stroke="#999"/>',
        f'<line x1="{pad_l}" y1="{pad_t + plot_h}" x2="{pad_l + plot_w}" y2="{pad_t + plot_h}" stroke="#999"/>',
    ]

    if curve:
        xs = [float(r["t_link"]) for r in curve]
        x_min, x_max = min(xs), max(xs)
        x_span = (x_max - x_min) or 1.0

        def _xy(t_val: float, y_val: float) -> tuple[float, float]:
            px = pad_l + ((t_val - x_min) / x_span) * plot_w
            py = pad_t + (1.0 - max(0.0, min(1.0, y_val))) * plot_h
            return px, py

        for r in curve:
            px, _ = _xy(float(r["t_link"]), 0.0)
            svg.append(
                f'<text x="{px:.1f}" y="{pad_t + plot_h + 18}" font-size="11" '
                f'text-anchor="middle" fill="#333">{r["t_link"]:.2f}</text>'
            )

        series = [("precision", "#16a34a", "Precision"), ("recall", "#ea580c", "Recall"), ("f1", "#2563eb", "F1")]
        for idx, (key, color, label) in enumerate(series):
            pts = " ".join(f"{_xy(float(r['t_link']), float(r[key]))[0]:.1f},{_xy(float(r['t_link']), float(r[key]))[1]:.1f}" for r in curve)
            svg.append(f'<polyline fill="none" stroke="{color}" stroke-width="2.5" points="{pts}"/>')
            ly = pad_t + 16 + idx * 20
            svg.append(f'<line x1="{pad_l + plot_w + 15}" y1="{ly}" x2="{pad_l + plot_w + 35}" y2="{ly}" stroke="{color}" stroke-width="2.5"/>')
            svg.append(f'<text x="{pad_l + plot_w + 42}" y="{ly + 4}" font-size="12" fill="#222">{label}</text>')

    svg.append("</svg>")
    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(svg), encoding="utf-8")
    return p
