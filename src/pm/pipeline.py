"""Command-line entry point wiring all stages (Member 2 owns the wiring; stages come from both).

    python -m pm.pipeline load --input data/raw
    python -m pm.pipeline train
    python -m pm.pipeline predict --input data/raw/test.csv --output predictions/predictions.csv
    python -m pm.pipeline evaluate
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import uuid
from pathlib import Path
from typing import Any

import pandas as pd

from pm import db
from pm.blocking import candidates
from pm.config import ROOT, settings
from pm.contracts import ASSIGNMENT_COLUMNS
from pm.evaluation import error_analysis, metrics
from pm.evaluation import report as eval_report
from pm.ingest import adapters, load
from pm.matching import cluster, features, score, train
from pm.normalize import normalize
from pm.persist import incremental, links

log = logging.getLogger("pm.pipeline")


def new_batch(prefix: str = "batch") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


def _resolve_path(path_str: str | Path) -> Path:
    p = Path(path_str)
    return p if p.is_absolute() else (ROOT / p)


def _name_stats_path(cfg: dict[str, Any]) -> Path:
    model_path = _resolve_path(cfg["paths"]["model_path"])
    return model_path.parent / "name_stats.json"


def _load_or_default_model(cfg: dict[str, Any]) -> tuple[train.Model, features.NameStats]:
    model_path = _resolve_path(cfg["paths"]["model_path"])
    meta_path = _resolve_path(cfg["paths"]["model_meta_path"])
    stats = train.load_name_stats(_name_stats_path(cfg))
    if meta_path.exists():
        model = train.Model.load(model_path, meta_path)
    else:
        log.warning("No trained model found at %s; falling back to baseline rule scorer.", meta_path)
        model = train.Model(
            model_type="rules",
            feature_columns=list(features.FEATURE_COLUMNS),
            model_version=f"rules-{train.default_model_version()}",
            trained_at="",
        )
    return model, stats


def _extract_truth(recs: pd.DataFrame, truth_path: str | None = None) -> pd.DataFrame:
    if truth_path:
        df = pd.read_csv(_resolve_path(truth_path), dtype=str)
        ent_col = "true_entity_id" if "true_entity_id" in df.columns else "entity_id"
        out = pd.DataFrame({"record_id": df["record_id"].astype(str), "entity_id": df[ent_col].astype(str)})
        if "household_id" in df.columns:
            out["household_id"] = df["household_id"].astype(str)
        return out
    for col in ("true_entity_id", "entity_id"):
        if col in recs.columns:
            out = pd.DataFrame(
                {"record_id": recs["record_id"].astype(str), "entity_id": recs[col].astype(str)}
            )
            if "household_id" in recs.columns:
                out["household_id"] = recs["household_id"].astype(str)
            return out
    raise RuntimeError("Training/evaluation requires --truth CSV or true_entity_id/entity_id labels.")


def _load_records_and_truth(
    cfg: dict[str, Any],
    input_path: str | None = None,
    truth_path: str | None = None,
    source: str = "auto",
) -> tuple[pd.DataFrame, pd.DataFrame]:
    interim = _resolve_path(cfg["paths"]["interim_dir"])
    parquet_p = interim / "records.parquet"
    labels_p = interim / "labels.csv"
    dev_dir = _resolve_path("data/splits/dev")
    dev_truth = _resolve_path("data/truth/dev_truth.csv")

    if input_path is None and dev_dir.exists() and dev_truth.exists():
        raw = adapters.load_source(str(dev_dir), source=source)
        recs = normalize.normalize_df(raw, source=source)
        truth = _extract_truth(recs, str(dev_truth))
        return recs, truth

    if input_path is None and parquet_p.exists():
        recs = pd.read_parquet(parquet_p)
        truth = _extract_truth(recs, truth_path or (str(labels_p) if labels_p.exists() else None))
        return recs, truth

    target = str(_resolve_path(input_path or cfg["paths"]["raw_dir"]))
    raw = adapters.load_source(target, source=source)
    recs = normalize.normalize_df(raw, source=source)
    truth = _extract_truth(recs, truth_path)
    return recs, truth


def _sample_pairs_for_training(
    pairs: pd.DataFrame,
    truth: pd.DataFrame,
    max_negatives: int = 350_000,
    seed: int = 42,
) -> pd.DataFrame:
    if pairs.empty or len(pairs) <= max_negatives:
        return pairs
    labels, _ = train.build_pair_labels_and_groups(pairs, truth)
    pos = pairs[labels == 1]
    neg = pairs[labels == 0]
    if len(neg) > max_negatives:
        neg = neg.sample(n=max_negatives, random_state=seed)
    sampled = pd.concat([pos, neg], ignore_index=True).sample(frac=1.0, random_state=seed)
    return sampled.reset_index(drop=True)


def write_predictions(assignments: pd.DataFrame, output_path: str | Path) -> Path:
    out_p = _resolve_path(output_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    cols = [c for c in ASSIGNMENT_COLUMNS if c in assignments.columns]
    assignments[cols].to_csv(out_p, index=False)
    log.info("Wrote %d assignments to %s", len(assignments), out_p)
    return out_p


def run_load(input_dir: str) -> str:
    from pm.ingest.run import run_load as m1_run_load

    batch_id, records = m1_run_load(str(_resolve_path(input_dir)))
    log.info("loaded %d records as batch %s", len(records), batch_id)
    return batch_id


def run_train(
    input_path: str | None = None,
    truth_path: str | None = None,
    source: str = "auto",
    model_type: str = "lightgbm",
) -> dict[str, Any]:
    cfg = settings()
    recs, truth = _load_records_and_truth(cfg, input_path=input_path, truth_path=truth_path, source=source)

    merge_cols = ["record_id", "entity_id", *(["household_id"] if "household_id" in truth.columns else [])]
    recs_with_truth = recs.drop(columns=["entity_id", "household_id"], errors="ignore").merge(
        truth[merge_cols], on="record_id", how="inner"
    )
    split_col = "household_id" if "household_id" in recs_with_truth.columns else "entity_id"
    n_folds = int(cfg.get("training", {}).get("n_folds", 5))
    folds = train.split_records_by_entity(recs_with_truth, entity_col=split_col, n_splits=n_folds)
    train_recs, val_recs = folds[0]
    train_truth = train_recs[["record_id", "entity_id"]].copy()
    val_truth = val_recs[["record_id", "entity_id"]].copy()

    name_stats = features.compute_name_stats(train_recs)
    max_block = int(cfg.get("blocking", {}).get("max_block_size", 300))
    train_pairs_all = candidates.generate_candidates_inmemory(train_recs, max_block_size=max_block)
    train_pairs = _sample_pairs_for_training(train_pairs_all, train_truth)
    val_pairs = candidates.generate_candidates_inmemory(val_recs, max_block_size=max_block)

    train_feats = features.build_features(train_pairs, train_recs, name_stats)
    val_feats = features.build_features(val_pairs, val_recs, name_stats)

    y_train, g_train = train.build_pair_labels_and_groups(train_pairs, train_truth)
    y_val, _ = train.build_pair_labels_and_groups(val_pairs, val_truth)

    comparison: dict[str, dict[str, float]] = {}
    trained_models: dict[str, train.Model] = {}
    for candidate_type in ("rules", "logistic", "lightgbm"):
        mdl = train.train_model(train_feats, y_train, g_train, model_type=candidate_type)
        trained_models[candidate_type] = mdl
        val_scored = score.score_pairs(mdl, val_feats)
        val_assign, _ = cluster.cluster(
            val_recs["record_id"].astype(str).tolist(),
            val_scored,
            cfg.get("matching", {}),
            records=val_recs,
        )
        prf = metrics.pairwise_prf(val_assign, val_truth)
        comparison[candidate_type] = {
            "pr_auc": metrics.pair_pr_auc(y_val, val_scored["prob"]) if not val_scored.empty else 0.0,
            **prf,
        }

    chosen_model = trained_models.get(model_type, trained_models["lightgbm"])
    val_scored_chosen = score.score_pairs(chosen_model, val_feats)
    best_cfg, tuned_prf = metrics.tune_thresholds(
        val_recs["record_id"].astype(str).tolist(),
        val_scored_chosen,
        val_truth,
        cluster.cluster,
        records=val_recs,
    )

    full_pairs_all = candidates.generate_candidates_inmemory(recs_with_truth, max_block_size=max_block)
    full_pairs = _sample_pairs_for_training(full_pairs_all, truth)
    full_stats = features.compute_name_stats(recs_with_truth)
    full_feats = features.build_features(full_pairs, recs_with_truth, full_stats)
    y_full, g_full = train.build_pair_labels_and_groups(full_pairs, truth)
    final_model = train.train_model(full_feats, y_full, g_full, model_type=model_type)

    model_path = _resolve_path(cfg["paths"]["model_path"])
    meta_path = _resolve_path(cfg["paths"]["model_meta_path"])
    train.save_name_stats(full_stats, _name_stats_path(cfg))
    final_model.save(
        model_path=model_path,
        meta_path=meta_path,
        extra_meta={
            "thresholds": {
                "t_link": best_cfg.t_link,
                "t_strong": best_cfg.t_strong,
                "t_low": best_cfg.t_low,
                "max_cluster_size": best_cfg.max_size,
            },
            "validation_metrics": tuned_prf,
            "model_comparison": comparison,
        },
    )

    report = {
        "model_version": final_model.model_version,
        "model_comparison": comparison,
        "tuned_thresholds": {
            "t_link": best_cfg.t_link,
            "t_strong": best_cfg.t_strong,
            "t_low": best_cfg.t_low,
            "max_cluster_size": best_cfg.max_size,
        },
        "validation_metrics": tuned_prf,
        "blocking_val": metrics.blocking_recall(val_pairs, val_truth, total_records=len(val_recs)),
    }
    reports_dir = _resolve_path(cfg["paths"]["reports_dir"])
    reports_dir.mkdir(parents=True, exist_ok=True)
    (reports_dir / "metrics.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    log.info("Training complete (%s); val F1=%.4f", final_model.model_version, tuned_prf["f1"])
    return report


def _matching_cfg(cfg: dict[str, Any], model: train.Model) -> dict[str, Any]:
    """Use tuned thresholds saved in model_meta.json when available, else settings.yaml."""
    base = dict(cfg.get("matching", {}))
    tuned = model.metadata.get("thresholds")
    if isinstance(tuned, dict):
        base.update(tuned)
    return base


def run_predict(input_path: str, output_path: str, source: str = "auto") -> pd.DataFrame:
    """Run full prediction pipeline and persist assignments & review items (Section 14)."""
    cfg = settings()
    model, name_stats = _load_or_default_model(cfg)
    matching_cfg = _matching_cfg(cfg, model)

    with db.connect() as conn:
        raw = adapters.load_source(str(_resolve_path(input_path)), source=source)
        recs = normalize.normalize_df(raw, source=source)
        batch_id = new_batch("test")
        recs = load.namespace_ids(recs, batch_id)
        loaded = load.load_records(conn, recs, batch_id=batch_id)
        pairs = candidates.generate_candidates(conn, batch_id=batch_id, scope="within")
        scored = score.score_candidates_in_chunks(model, pairs, recs, name_stats)
        assign, review = cluster.cluster(
            recs["record_id"].astype(str).tolist(),
            scored,
            matching_cfg,
            records=recs,
            model=model,
        )
        links.persist_results(conn, assign, scored, review, model.model_version)

    assign["record_id"] = load.strip_namespace(assign["record_id"])
    write_predictions(assign, output_path)
    log.info(
        "Predict complete: loaded=%d candidates=%d entities=%d review=%d",
        loaded,
        len(pairs),
        assign["entity_id"].nunique() if not assign.empty else 0,
        len(review),
    )
    return assign


def run_evaluate(
    input_path: str | None = None,
    truth_path: str | None = None,
    output_report: str | None = None,
    source: str = "auto",
) -> dict[str, Any]:
    """Run evaluation metrics and error analysis -> reports/."""
    cfg = settings()
    model, name_stats = _load_or_default_model(cfg)
    recs, truth = _load_records_and_truth(cfg, input_path=input_path, truth_path=truth_path, source=source)

    max_block = int(cfg.get("blocking", {}).get("max_block_size", 300))
    pairs = candidates.generate_candidates_inmemory(recs, max_block_size=max_block)
    scored = score.score_candidates_in_chunks(model, pairs, recs, name_stats)
    matching_cfg = _matching_cfg(cfg, model)
    assign, review = cluster.cluster(
        recs["record_id"].astype(str).tolist(),
        scored,
        matching_cfg,
        records=recs,
        model=model,
    )
    y_true, _ = train.build_pair_labels_and_groups(pairs, truth)
    curve = eval_report.threshold_curve(
        recs["record_id"].astype(str).tolist(),
        scored,
        truth,
        records=recs,
        t_strong=float(matching_cfg.get("t_strong", 0.85)),
        max_size=int(matching_cfg.get("max_cluster_size", 8)),
    )
    feat_imp = model.feature_importance(importance_type="gain").head(15).to_dict(orient="records")
    model_comp = model.metadata.get("model_comparison", {})

    ablation: list[dict[str, Any]] = []
    recs_with_truth = recs.drop(columns=["entity_id"], errors="ignore").merge(
        truth[["record_id", "entity_id"]], on="record_id", how="inner"
    )
    if recs_with_truth["entity_id"].nunique() >= 4:
        tr_recs, va_recs = train.split_records_by_entity(
            recs_with_truth,
            entity_col="entity_id",
            n_splits=int(cfg.get("training", {}).get("n_folds", 5)),
        )[0]
        tr_pairs = _sample_pairs_for_training(
            candidates.generate_candidates_inmemory(tr_recs, max_block_size=max_block),
            tr_recs[["record_id", "entity_id"]],
            max_negatives=150_000,
        )
        va_pairs = _sample_pairs_for_training(
            candidates.generate_candidates_inmemory(va_recs, max_block_size=max_block),
            va_recs[["record_id", "entity_id"]],
            max_negatives=150_000,
        )
        if not tr_pairs.empty and not va_pairs.empty:
            ab_stats = features.compute_name_stats(tr_recs)
            tr_feats = features.build_features(tr_pairs, tr_recs, ab_stats)
            va_feats = features.build_features(va_pairs, va_recs, ab_stats)
            y_tr, g_tr = train.build_pair_labels_and_groups(
                tr_pairs, tr_recs[["record_id", "entity_id"]]
            )
            if y_tr.nunique() >= 2:
                ablation = eval_report.compute_ablation(
                    tr_feats,
                    y_tr,
                    g_tr,
                    va_recs,
                    va_feats,
                    va_recs[["record_id", "entity_id"]],
                    cfg=matching_cfg,
                )

    test_rep_p = _resolve_path(cfg["paths"]["reports_dir"]) / "test_metrics.json"
    late_rep_p = _resolve_path(cfg["paths"]["reports_dir"]) / "late_metrics.json"
    sealed_test = json.loads(test_rep_p.read_text(encoding="utf-8")) if test_rep_p.exists() else {}
    late_batch = json.loads(late_rep_p.read_text(encoding="utf-8")) if late_rep_p.exists() else {}

    report = {
        "model_version": model.model_version,
        "blocking": metrics.blocking_recall(pairs, truth, total_records=len(recs)),
        "pair_pr_auc": metrics.pair_pr_auc(y_true, scored["prob"]) if not scored.empty else 0.0,
        "pairwise": metrics.pairwise_prf(assign, truth),
        "sealed_test": sealed_test,
        "late_batch": late_batch,
        "review_queue_size": len(review),
        "review_queue_metrics": eval_report.review_queue_metrics(review, truth),
        "model_comparison": model_comp,
        "ablation": ablation,
        "threshold_curve": curve,
        "top_feature_importance": feat_imp,
        "error_analysis": error_analysis.analyze_errors(assign, truth, recs, scored_pairs=scored),
    }

    rep_path = _resolve_path(output_report or (Path(cfg["paths"]["reports_dir"]) / "metrics.json"))
    rep_path.parent.mkdir(parents=True, exist_ok=True)
    rep_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    eval_doc_path = _resolve_path("docs/evaluation.md") if not output_report else rep_path.with_suffix(".md")
    eval_report.render_evaluation_markdown(report, out_path=eval_doc_path)
    eval_report.render_feature_importance_svg(feat_imp, out_path=rep_path.parent / "feature_importance.svg")
    eval_report.render_threshold_curve_svg(curve, out_path=rep_path.parent / "threshold_curve.svg")
    log.info("Evaluation report written to %s (F1=%.4f)", rep_path, report["pairwise"]["f1"])
    return report


def run_evaluate_test(
    predictions_path: str = "predictions/predictions.csv",
    truth_path: str = "data/truth/test_truth.csv",
    test_input_path: str = "data/splits/test",
) -> dict[str, Any]:
    """Score committed predictions against sealed test truth and compare with the rules baseline."""
    cfg = settings()
    pred_df = pd.read_csv(_resolve_path(predictions_path), dtype={"record_id": str})
    truth_df = _extract_truth(pd.DataFrame(), truth_path)
    model_prf = metrics.pairwise_prf(pred_df, truth_df)

    # Rules baseline on the same sealed test records
    raw_test = adapters.load_source(str(_resolve_path(test_input_path)), source="auto")
    recs_test = normalize.normalize_df(raw_test, source="auto")
    max_block = int(cfg.get("blocking", {}).get("max_block_size", 300))
    pairs_test = candidates.generate_candidates_inmemory(recs_test, max_block_size=max_block)
    rules_model = train.Model(
        model_type="rules",
        feature_columns=list(features.FEATURE_COLUMNS),
        model_version="rules-baseline",
        trained_at="",
    )
    rules_scored = score.score_candidates_in_chunks(rules_model, pairs_test, recs_test)
    rules_assign, _ = cluster.cluster(
        recs_test["record_id"].astype(str).tolist(),
        rules_scored,
        cfg.get("matching", {}),
        records=recs_test,
    )
    rules_prf = metrics.pairwise_prf(rules_assign, truth_df)

    result = {
        "predictions_path": predictions_path,
        "records": len(pred_df),
        "model": model_prf,
        "rules": rules_prf,
    }
    reports_dir = _resolve_path(cfg["paths"]["reports_dir"])
    reports_dir.mkdir(parents=True, exist_ok=True)
    (reports_dir / "test_metrics.json").write_text(json.dumps(result, indent=2), encoding="utf-8")

    print(
        f"Sealed test ({len(pred_df)} records):\n"
        f"  Rules baseline : P={rules_prf['precision']:.4f}  R={rules_prf['recall']:.4f}  F1={rules_prf['f1']:.4f}\n"
        f"  LightGBM model : P={model_prf['precision']:.4f}  R={model_prf['recall']:.4f}  F1={model_prf['f1']:.4f}"
    )
    return result


def run_evaluate_late(
    late_input_path: str = "data/splits/late_test",
    test_truth_path: str = "data/truth/test_truth.csv",
    late_truth_path: str = "data/truth/late_test_truth.csv",
    output_path: str = "predictions/predictions_with_late.csv",
) -> dict[str, Any]:
    """Incrementally link late_test into PostgreSQL and score test + late_test."""
    cfg = settings()
    model, name_stats = _load_or_default_model(cfg)
    scorer = score.make_scorer(model=model, name_stats=name_stats, include_reason=True)

    raw_late = adapters.load_source(str(_resolve_path(late_input_path)), source="auto")
    late_recs = normalize.normalize_df(raw_late, source="auto")
    late_batch_id = new_batch("late")
    late_recs = load.namespace_ids(late_recs, late_batch_id)

    with db.connect() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT batch_id FROM source_record WHERE batch_id LIKE 'test-%' "
                "ORDER BY loaded_at DESC LIMIT 1"
            )
            row = cur.fetchone()
            if row is None:
                raise RuntimeError(
                    "No sealed test batch found in PostgreSQL. Run `make predict` before `make evaluate-late`."
                )
            test_batch_id = str(row[0])

        late_assign = incremental.link_incremental(
            conn, late_recs, scorer, model.model_version, batch_id=late_batch_id
        )
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT s.record_id, l.entity_id, l.confidence
                FROM record_entity_link l
                JOIN source_record s USING (record_id)
                WHERE s.batch_id = ANY(%s)
                ORDER BY s.record_id
                """,
                ([test_batch_id, late_batch_id],),
            )
            rows = cur.fetchall()

    combined = pd.DataFrame(rows, columns=ASSIGNMENT_COLUMNS)
    combined["record_id"] = load.strip_namespace(combined["record_id"])
    write_predictions(combined, output_path)

    test_truth = _extract_truth(pd.DataFrame(), test_truth_path)
    late_truth = _extract_truth(pd.DataFrame(), late_truth_path)
    all_truth = pd.concat([test_truth, late_truth], ignore_index=True)

    test_after_late_prf = metrics.pairwise_prf(combined, test_truth)
    combined_prf = metrics.pairwise_prf(combined, all_truth)
    decisions = late_assign["decision"].value_counts().to_dict() if not late_assign.empty else {}

    result = {
        "late_records": len(late_recs),
        "decisions": decisions,
        "test_only_after_late": test_after_late_prf,
        "test_plus_late": combined_prf,
    }
    reports_dir = _resolve_path(cfg["paths"]["reports_dir"])
    reports_dir.mkdir(parents=True, exist_ok=True)
    (reports_dir / "late_metrics.json").write_text(json.dumps(result, indent=2), encoding="utf-8")

    print(
        f"Late batch ({len(late_recs)} records, decisions={decisions}):\n"
        f"  Test + late_test ({len(combined)} records): "
        f"P={combined_prf['precision']:.4f}  R={combined_prf['recall']:.4f}  F1={combined_prf['f1']:.4f}"
    )
    return result


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), format="%(asctime)s %(name)s %(message)s")
    parser = argparse.ArgumentParser(prog="pm.pipeline")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_load = sub.add_parser("load")
    p_load.add_argument("--input", required=True)

    p_train = sub.add_parser("train")
    p_train.add_argument("--input", default=None)
    p_train.add_argument("--truth", default=None)
    p_train.add_argument("--source", default="auto")
    p_train.add_argument("--model-type", default="lightgbm", choices=["rules", "logistic", "lightgbm"])

    p_pred = sub.add_parser("predict")
    p_pred.add_argument("--input", required=True)
    p_pred.add_argument("--output", required=True)
    p_pred.add_argument("--source", default="auto")

    p_eval = sub.add_parser("evaluate")
    p_eval.add_argument("--input", default=None)
    p_eval.add_argument("--truth", default=None)
    p_eval.add_argument("--output", default=None)
    p_eval.add_argument("--source", default="auto")

    p_eval_test = sub.add_parser("evaluate-test")
    p_eval_test.add_argument("--predictions", default="predictions/predictions.csv")
    p_eval_test.add_argument("--truth", default="data/truth/test_truth.csv")
    p_eval_test.add_argument("--input", default="data/splits/test")

    p_eval_late = sub.add_parser("evaluate-late")
    p_eval_late.add_argument("--late-input", default="data/splits/late_test")
    p_eval_late.add_argument("--test-truth", default="data/truth/test_truth.csv")
    p_eval_late.add_argument("--late-truth", default="data/truth/late_test_truth.csv")
    p_eval_late.add_argument("--output", default="predictions/predictions_with_late.csv")

    args = parser.parse_args(argv)
    try:
        if args.cmd == "load":
            run_load(args.input)
        elif args.cmd == "train":
            run_train(args.input, truth_path=args.truth, source=args.source, model_type=args.model_type)
        elif args.cmd == "predict":
            run_predict(args.input, args.output, source=args.source)
        elif args.cmd == "evaluate":
            run_evaluate(
                args.input,
                truth_path=args.truth,
                output_report=args.output,
                source=args.source,
            )
        elif args.cmd == "evaluate-test":
            run_evaluate_test(
                predictions_path=args.predictions,
                truth_path=args.truth,
                test_input_path=args.input,
            )
        elif args.cmd == "evaluate-late":
            run_evaluate_late(
                late_input_path=args.late_input,
                test_truth_path=args.test_truth,
                late_truth_path=args.late_truth,
                output_path=args.output,
            )
    except RuntimeError as exc:
        log.error("%s", exc)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
