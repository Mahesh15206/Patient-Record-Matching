"""Persist entities, links, scores and review items (Member 1).

Every public function here runs in ONE transaction: either all of its rows are written or none are.
Each change of a record's entity is recorded in entity_history, so every decision can be traced.
"""
from __future__ import annotations

import logging

import pandas as pd

from pm.contracts import ASSIGNMENT_COLUMNS, REVIEW_COLUMNS, check_columns

log = logging.getLogger(__name__)


def _copy(cur, table: str, columns: list[str], rows) -> None:
    with cur.copy(f"COPY {table} ({', '.join(columns)}) FROM STDIN") as copy:   # names are constants
        for row in rows:
            copy.write_row(row)


def persist_results(conn, assignments: pd.DataFrame, scored_pairs: pd.DataFrame | None,
                    review_items: pd.DataFrame | None, model_version: str) -> dict[str, int]:
    """Write a clustering result atomically.

    assignments: Assignments (contract 3.4). `entity_id` is the clusterer's group label. An optional
      `existing_entity_id` column attaches a record to an entity already in the database instead of
      creating a new one (used by incremental linking).
    Returns {group label: database entity_id} for the newly created entities.
    """
    check_columns(assignments, ASSIGNMENT_COLUMNS, "Assignments")
    a = assignments.copy()
    a["entity_id"] = a["entity_id"].astype(str)
    if "existing_entity_id" not in a.columns:
        a["existing_entity_id"] = None
    group_size = a.groupby("entity_id")["record_id"].transform("size")
    a["method"] = ["singleton" if n == 1 and pd.isna(e) else "model"
                   for n, e in zip(group_size, a["existing_entity_id"])]

    new_labels = sorted(a.loc[a["existing_entity_id"].isna(), "entity_id"].unique())
    with conn.transaction():
        with conn.cursor() as cur:
            # 1. one new entity per new group label
            label_to_id: dict[str, int] = {}
            if new_labels:
                cur.execute("INSERT INTO entity (created_at) SELECT now() FROM generate_series(1, %s) "
                            "RETURNING entity_id", (len(new_labels),))
                label_to_id = dict(zip(new_labels, (r[0] for r in cur.fetchall())))
            a["db_entity_id"] = [int(e) if pd.notna(e) else label_to_id[lab]
                                 for e, lab in zip(a["existing_entity_id"], a["entity_id"])]

            # 2. stage links, then history (create vs relink) and upsert in set-based SQL
            cur.execute("CREATE TEMP TABLE staging_link (record_id TEXT, entity_id BIGINT, confidence REAL, "
                        "method TEXT) ON COMMIT DROP")
            _copy(cur, "staging_link", ["record_id", "entity_id", "confidence", "method"],
                  zip(a["record_id"], a["db_entity_id"], a["confidence"].astype(float).clip(0, 1), a["method"]))
            cur.execute("""
                INSERT INTO entity_history (event_type, record_id, from_entity, to_entity, model_version, reason)
                SELECT CASE WHEN l.record_id IS NULL THEN 'create' ELSE 'relink' END,
                       s.record_id, l.entity_id, s.entity_id, %(mv)s, 'pipeline run'
                FROM staging_link s LEFT JOIN record_entity_link l ON l.record_id = s.record_id
                WHERE l.entity_id IS DISTINCT FROM s.entity_id
            """, {"mv": model_version})
            history_rows = cur.rowcount
            cur.execute("""
                INSERT INTO record_entity_link (record_id, entity_id, confidence, method, model_version)
                SELECT record_id, entity_id, confidence, method, %(mv)s FROM staging_link
                ON CONFLICT (record_id) DO UPDATE
                  SET entity_id = EXCLUDED.entity_id, confidence = EXCLUDED.confidence,
                      method = EXCLUDED.method, model_version = EXCLUDED.model_version, linked_at = now()
            """, {"mv": model_version})
            links = cur.rowcount

            # 3. entities left without records are retired, not deleted (history still points at them)
            cur.execute("""
                UPDATE entity e SET is_active = FALSE
                WHERE e.is_active AND NOT EXISTS (SELECT 1 FROM record_entity_link l WHERE l.entity_id = e.entity_id)
            """)

            # 4. pair scores on the stored candidates
            if scored_pairs is not None and not scored_pairs.empty:
                cur.execute("CREATE TEMP TABLE staging_score (l TEXT, r TEXT, prob REAL) ON COMMIT DROP")
                _copy(cur, "staging_score", ["l", "r", "prob"],
                      zip(scored_pairs["record_id_l"], scored_pairs["record_id_r"],
                          scored_pairs["prob"].astype(float).clip(0, 1)))
                cur.execute("UPDATE candidate_pair cp SET prob = s.prob FROM staging_score s "
                            "WHERE cp.record_id_l = s.l AND cp.record_id_r = s.r")

            # 5. review queue (a resolved item is never reopened by a re-run)
            reviews = 0
            if review_items is not None and not review_items.empty:
                check_columns(review_items, REVIEW_COLUMNS, "ReviewItems")
                cur.execute("CREATE TEMP TABLE staging_review (l TEXT, r TEXT, prob REAL, reason TEXT) "
                            "ON COMMIT DROP")
                _copy(cur, "staging_review", ["l", "r", "prob", "reason"],
                      zip(review_items["record_id_l"], review_items["record_id_r"],
                          review_items["prob"].astype(float).clip(0, 1), review_items["reason"].astype(str)))
                cur.execute("""
                    INSERT INTO review_queue (record_id_l, record_id_r, prob, reason)
                    SELECT l, r, prob, reason FROM staging_review
                    ON CONFLICT (record_id_l, record_id_r) DO UPDATE
                      SET prob = EXCLUDED.prob, reason = EXCLUDED.reason
                      WHERE review_queue.status = 'open'
                """)
                reviews = cur.rowcount
    log.info("persisted %d links (%d new entities, %d history rows, %d review items)",
             links, len(label_to_id), history_rows, reviews)
    return label_to_id


def merge_entities(conn, keep_entity: int, absorb_entity: int, reason: str) -> int:
    """Move every record of `absorb_entity` into `keep_entity`. Returns records moved."""
    if keep_entity == absorb_entity:
        return 0
    with conn.transaction():
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO entity_history (event_type, record_id, from_entity, to_entity, reason)
                SELECT 'merge', record_id, entity_id, %(keep)s, %(reason)s
                FROM record_entity_link WHERE entity_id = %(absorb)s
            """, {"keep": keep_entity, "absorb": absorb_entity, "reason": reason})
            cur.execute("UPDATE record_entity_link SET entity_id = %(keep)s, method = 'manual', linked_at = now() "
                        "WHERE entity_id = %(absorb)s", {"keep": keep_entity, "absorb": absorb_entity})
            moved = cur.rowcount
            cur.execute("UPDATE entity SET is_active = FALSE WHERE entity_id = %s", (absorb_entity,))
    return moved


def unmerge_record(conn, record_id: str, reason: str) -> int:
    """Split one record out into a new entity of its own. Returns the new entity_id."""
    with conn.transaction():
        with conn.cursor() as cur:
            cur.execute("SELECT entity_id FROM record_entity_link WHERE record_id = %s FOR UPDATE", (record_id,))
            row = cur.fetchone()
            if row is None:
                raise ValueError(f"record {record_id} is not linked to any entity")
            cur.execute("INSERT INTO entity DEFAULT VALUES RETURNING entity_id")
            new_id = cur.fetchone()[0]
            cur.execute("UPDATE record_entity_link SET entity_id = %s, method = 'manual', confidence = 1, "
                        "linked_at = now() WHERE record_id = %s", (new_id, record_id))
            cur.execute("INSERT INTO entity_history (event_type, record_id, from_entity, to_entity, reason) "
                        "VALUES ('unmerge', %s, %s, %s, %s)", (record_id, row[0], new_id, reason))
    return new_id


# ---- read helpers used by the API (Member 2 calls these) ----

def entity_records(conn, entity_id: int) -> pd.DataFrame:
    with conn.cursor() as cur:
        cur.execute("""
            SELECT s.record_id, s.source, s.full_name, s.dob, s.gender, s.phone, s.postcode,
                   l.confidence, l.method, l.model_version
            FROM record_entity_link l JOIN source_record s USING (record_id)
            WHERE l.entity_id = %s ORDER BY s.record_id
        """, (entity_id,))
        cols = [d.name for d in cur.description]
        return pd.DataFrame(cur.fetchall(), columns=cols)


def entity_of(conn, record_ids: list[str]) -> dict[str, int]:
    with conn.cursor() as cur:
        cur.execute("SELECT record_id, entity_id FROM record_entity_link WHERE record_id = ANY(%s)", (record_ids,))
        return dict(cur.fetchall())


def list_review(conn, status: str = "open", limit: int = 50) -> pd.DataFrame:
    with conn.cursor() as cur:
        cur.execute("SELECT review_id, record_id_l, record_id_r, prob, reason, status, created_at "
                    "FROM review_queue WHERE status = %s ORDER BY created_at, review_id LIMIT %s", (status, limit))
        cols = [d.name for d in cur.description]
        return pd.DataFrame(cur.fetchall(), columns=cols)


def resolve_review(conn, review_id: int, accept: bool, reason: str = "manual review") -> str:
    """Accept = merge the two records' entities; reject = keep them apart. Returns the new status."""
    with conn.transaction():
        with conn.cursor() as cur:
            cur.execute("SELECT record_id_l, record_id_r, status FROM review_queue WHERE review_id = %s FOR UPDATE",
                        (review_id,))
            row = cur.fetchone()
            if row is None:
                raise ValueError(f"review item {review_id} not found")
            if row[2] != "open":
                raise ValueError(f"review item {review_id} is already {row[2]}")
            status = "accepted" if accept else "rejected"
            cur.execute("UPDATE review_queue SET status = %s WHERE review_id = %s", (status, review_id))
            if accept:
                ents = entity_of(conn, [row[0], row[1]])
                left, right = ents.get(row[0]), ents.get(row[1])
                if left is not None and right is not None and left != right:
                    # keep the older (smaller) entity id; nested transaction = savepoint, still atomic
                    merge_entities(conn, min(left, right), max(left, right), f"{reason} (review {review_id})")
    return status
