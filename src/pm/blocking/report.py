"""Blocking quality report (Member 1): recall of true matches and how many comparisons blocking avoids.

    python -m pm.blocking.report            # uses everything loaded + data/interim/labels.csv
"""
from __future__ import annotations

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


def blocking_report(candidates: pd.DataFrame, labels: pd.DataFrame) -> dict:
    """Recall overall and per key, plus the reduction ratio versus comparing every pair."""
    truth = true_pairs(labels)
    n = len(labels)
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


def main() -> None:
    logging.basicConfig(level="INFO", format="%(asctime)s %(name)s %(message)s")
    labels = pd.read_csv(ROOT / settings()["paths"]["interim_dir"] / "labels.csv", dtype=str)
    t0 = time.perf_counter()
    with db.connect() as conn:
        candidates = generate_candidates(conn)
    seconds = round(time.perf_counter() - t0, 1)
    report = blocking_report(candidates, labels) | {"seconds": seconds}
    out = ROOT / settings()["paths"]["reports_dir"] / "blocking.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2))
    print(json.dumps({k: v for k, v in report.items() if k != "per_key"}, indent=2))


if __name__ == "__main__":
    main()
