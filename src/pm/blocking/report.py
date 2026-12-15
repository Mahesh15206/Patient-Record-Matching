"""Blocking quality report (Member 1): recall of true matches and how many comparisons blocking avoids.

    python -m pm.blocking.report            # everything loaded; recall on history + dev truth (never test)
"""
from __future__ import annotations

import argparse
import itertools
import json
import logging
import time

import pandas as pd

from pm import db
from pm.blocking.candidates import generate_candidates
from pm.config import ROOT, settings
from pm.contracts import BLOCK_KEYS

log = logging.getLogger(__name__)


def true_pairs(labels: pd.DataFrame) -> set[tuple[str, str]]:
    pairs: set[tuple[str, str]] = set()
    for _, ids in labels.groupby("true_entity_id")["record_id"]:
        pairs.update(itertools.combinations(sorted(ids), 2))
    return pairs


def blocking_report(candidates: pd.DataFrame, labels: pd.DataFrame, total_records: int | None = None) -> dict:
    """Recall overall and per key, plus the reduction ratio versus comparing every pair.

    labels may cover only part of the loaded records (the sealed test truth is never read here); recall is
    measured on the labelled pairs, the reduction ratio on all `total_records` loaded."""
    truth = true_pairs(labels)
    n = total_records or len(labels)
    cand = set(zip(candidates["record_id_l"], candidates["record_id_r"]))
    report = {
        "records": n,
        "true_pairs": len(truth),
        "candidate_pairs": len(cand),
        "all_possible_pairs": n * (n - 1) // 2,
        "recall": round(len(truth & cand) / max(len(truth), 1), 4),
        "reduction_ratio": round(1 - len(cand) / max(n * (n - 1) // 2, 1), 6),
        "per_key": {},
    }
    keys = candidates["matched_keys"].str.split(",")
    for key in BLOCK_KEYS:
        mask = keys.map(lambda ks, k=key: k in ks)
        sub = set(zip(candidates.loc[mask, "record_id_l"], candidates.loc[mask, "record_id_r"]))
        only = keys.map(lambda ks, k=key: ks == [k])
        only_pairs = set(zip(candidates.loc[only, "record_id_l"], candidates.loc[only, "record_id_r"]))
        report["per_key"][key] = {
            "pairs": len(sub),
            "recall_alone": round(len(truth & sub) / max(len(truth), 1), 4),
            "true_pairs_found_only_by_this_key": len(truth & only_pairs),
        }
    return report


DEFAULT_TRUTH = ["data/truth/history_truth.csv", "data/truth/dev_truth.csv"]   # never the sealed test truth


def main() -> None:
    logging.basicConfig(level="INFO", format="%(asctime)s %(name)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--truth", nargs="+", default=DEFAULT_TRUTH)
    args = ap.parse_args()
    if any("test" in t for t in args.truth):
        raise SystemExit("refusing to read sealed test truth for blocking analysis")
    labels = pd.concat([pd.read_csv(ROOT / t, dtype=str) for t in args.truth], ignore_index=True)
    t0 = time.perf_counter()
    with db.connect() as conn:
        candidates = generate_candidates(conn)
        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM source_record")
            total = cur.fetchone()[0]
    seconds = round(time.perf_counter() - t0, 1)
    report = blocking_report(candidates, labels, total) | {"seconds": seconds, "truth_files": args.truth}
    out = ROOT / settings()["paths"]["reports_dir"] / "blocking.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2))
    print(json.dumps({k: v for k, v in report.items() if k != "per_key"}, indent=2))


if __name__ == "__main__":
    main()
