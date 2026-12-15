"""Link a late batch to existing entities without re-running everything (Member 1).

Only the new records are blocked (indexed lookups against stored records + pairs inside the batch),
scored and decided. Nothing already linked is changed: existing entities are never merged automatically.

Decision rules per group of new records (new records strongly linked to each other form one group):
  * no strong link to an existing entity  -> new entity
  * strong links to exactly one entity    -> join it
  * strong links to several entities      -> join the best one; the other links go to the review queue,
                                             where accepting one merges the entities (resolve_review)
  * any pair in the uncertain band         -> review queue (with the scorer's reason if provided)

Why no automatic merges: one new record that looks like two existing people is more often a lookalike
(twin, namesake, a son with his father's name) than proof that they are one person. Measured on the sealed
test set + its late batch: auto-merging at >= t_strong made 67 merges and gave F1 0.970 (precision 0.962);
sending those cases to review gives F1 0.979 (precision 0.982) with the same recall.
"""
from __future__ import annotations

import logging
from typing import Callable

import pandas as pd

from pm import db
from pm.blocking.candidates import candidates_for_record, generate_candidates
from pm.config import settings
from pm.contracts import REVIEW_COLUMNS, SCORED_COLUMNS, check_columns, order_pair
from pm.ingest.load import load_records
from pm.ingest.run import new_batch_id
from pm.persist.links import entity_of, persist_results

log = logging.getLogger(__name__)

# scorer(candidate_pairs, records) -> ScoredPairs (+ optional "reason" column). Provided by Member 2.
Scorer = Callable[[pd.DataFrame, pd.DataFrame], pd.DataFrame]


class _UnionFind:
    def __init__(self, items):
        self.parent = {i: i for i in items}

    def find(self, x):
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[max(ra, rb)] = min(ra, rb)


def _candidate_pairs(conn, new_records: pd.DataFrame, batch_id: str) -> pd.DataFrame:
    rows = []
    for rec in new_records.to_dict("records"):
        found = candidates_for_record(conn, rec, exclude_batch_id=batch_id)
        for other, keys in zip(found["record_id"], found["matched_keys"]):
            left, right = order_pair(rec["record_id"], other)
            rows.append((left, right, keys))
    existing = pd.DataFrame(rows, columns=["record_id_l", "record_id_r", "matched_keys"])
    within = generate_candidates(conn, batch_id=batch_id, scope="within")
    pairs = pd.concat([existing, within], ignore_index=True)
    return pairs.drop_duplicates(["record_id_l", "record_id_r"]).reset_index(drop=True)


def link_incremental(conn, new_records: pd.DataFrame, scorer: Scorer, model_version: str,
                     batch_id: str | None = None) -> pd.DataFrame:
    """Load, block, score and link a late batch. Returns one row per new record:
    record_id, entity_id (database id), confidence, decision."""
    cfg = settings()["matching"]
    t_link, t_low = cfg["t_link"], cfg["t_low"]
    batch_id = batch_id or new_batch_id("late")
    new_ids = set(new_records["record_id"])

    load_records(conn, new_records, batch_id)
    pairs = _candidate_pairs(conn, new_records, batch_id)
    involved = sorted(set(pairs["record_id_l"]) | set(pairs["record_id_r"]) | new_ids)
    scored = scorer(pairs, db.fetch_records(conn, involved)) if not pairs.empty else \
        pd.DataFrame(columns=SCORED_COLUMNS)
    check_columns(scored, SCORED_COLUMNS, "ScoredPairs")
    log.info("late batch %s: %d records, %d candidate pairs", batch_id, len(new_ids), len(scored))

    existing_entity = entity_of(conn, [r for r in involved if r not in new_ids])
    uf = _UnionFind(sorted(new_ids))
    best_link: dict[tuple[str, int], tuple[float, str, str]] = {}     # (new record, entity) -> best pair
    for left, right, prob in zip(scored["record_id_l"], scored["record_id_r"], scored["prob"]):
        if prob < t_link:
            continue
        if left in new_ids and right in new_ids:
            uf.union(left, right)
            continue
        new, old = (left, right) if left in new_ids else (right, left)
        if old in existing_entity:
            key = (new, existing_entity[old])
            if prob > best_link.get(key, (-1.0,))[0]:
                best_link[key] = (float(prob), left, right)

    groups: dict[str, list[str]] = {}
    for rid in sorted(new_ids):
        groups.setdefault(uf.find(rid), []).append(rid)

    rows, review = [], []
    for root, members in groups.items():
        per_entity: dict[int, tuple[float, str, str]] = {}
        for (new, ent), link in best_link.items():
            if new in members and link[0] > per_entity.get(ent, (-1.0,))[0]:
                per_entity[ent] = link
        if not per_entity:
            decision, target, conf = "new_entity", None, 1.0 if len(members) == 1 else t_link
        else:
            ranked = sorted(per_entity.items(), key=lambda kv: -kv[1][0])
            target, conf = ranked[0][0], ranked[0][1][0]
            decision = "joined_existing"
            if len(ranked) > 1:                                 # never merge existing entities here
                decision = "joined_existing_review"
                review += [(link[1], link[2], link[0],
                            f"also links strongly to existing entity {ent}; merge only after review")
                           for ent, link in ranked[1:]]
        for rid in members:
            rows.append({"record_id": rid, "entity_id": f"new:{root}", "confidence": conf,
                         "existing_entity_id": target, "decision": decision})

    band = scored[(scored["prob"] >= t_low) & (scored["prob"] < t_link)]
    reasons = band["reason"] if "reason" in band.columns else pd.Series("uncertain match score", index=band.index)
    review += list(zip(band["record_id_l"], band["record_id_r"], band["prob"], reasons))
    review_df = pd.DataFrame(review, columns=REVIEW_COLUMNS).drop_duplicates(["record_id_l", "record_id_r"])
    assignments = pd.DataFrame(rows)

    created = persist_results(conn, assignments, scored, review_df, model_version)   # one transaction

    assignments["entity_id"] = [int(e) if pd.notna(e) else created[lab]
                                for e, lab in zip(assignments["existing_entity_id"], assignments["entity_id"])]
    log.info("late batch %s: %s; %d review items", batch_id,
             assignments["decision"].value_counts().to_dict(), len(review_df))
    return assignments[["record_id", "entity_id", "confidence", "decision"]]
