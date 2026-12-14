"""Load NormalizedRecords into source_record (Member 1).

COPY into a temporary table, then INSERT ... ON CONFLICT DO NOTHING: fast for 200k+ rows and safe to
re-run (a record already loaded with the same content is skipped, because source_record is immutable).

A record_id that is already stored with DIFFERENT content is an id collision, for example a test file whose
ids restart at 1 and reuse dev ids (`clinic:1` is a different person in each file). Skipping it would silently
drop the new record, so the load fails instead and nothing is written. Callers that load a second data set
next to the first should give its ids a namespace with `namespace_ids` and strip it again with `strip_namespace`.
"""
from __future__ import annotations

import logging

import pandas as pd

from pm.contracts import NORMALIZED_COLUMNS, check_columns

log = logging.getLogger(__name__)

DB_COLUMNS = ["batch_id", "raw", *NORMALIZED_COLUMNS]
NAMESPACE_SEP = "@"
# Fields compared to tell "same record re-loaded" from "different record with the same id".
_IDENTITY_FIELDS = ["raw", "full_name", "dob", "gender", "phone", "address_norm", "member_no_partial"]


class RecordIdCollision(RuntimeError):
    """Raised when incoming record_ids already exist in the database with different content."""


def namespace_ids(records: pd.DataFrame, namespace: str) -> pd.DataFrame:
    """Prefix record_id with a namespace (e.g. the batch id) so it cannot clash with stored ids."""
    if NAMESPACE_SEP in namespace:
        raise ValueError(f"namespace must not contain {NAMESPACE_SEP!r}")
    out = records.copy()
    out["record_id"] = namespace + NAMESPACE_SEP + out["record_id"].astype(str)
    return out


def strip_namespace(record_ids: pd.Series) -> pd.Series:
    """Undo namespace_ids: 'batch-1@clinic:1' -> 'clinic:1'. Ids without a namespace are unchanged."""
    return record_ids.astype(str).str.split(NAMESPACE_SEP, n=1).str[-1]


def _clean(value):
    """pandas missing values -> None for COPY."""
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    return value


def load_records(conn, records: pd.DataFrame, batch_id: str) -> int:
    """COPY records into source_record. Returns the number of new rows inserted.

    Raises RecordIdCollision (and writes nothing) if any record_id is already stored with different content.
    """
    check_columns(records, NORMALIZED_COLUMNS, "NormalizedRecords")
    raw = records["raw_json"] if "raw_json" in records.columns else pd.Series("{}", index=records.index)
    cols = ", ".join(DB_COLUMNS)
    same = " AND ".join(f"s.{c} IS NOT DISTINCT FROM t.{c}" for c in _IDENTITY_FIELDS)   # constants
    with conn.transaction():
        with conn.cursor() as cur:
            cur.execute("CREATE TEMP TABLE staging_record (LIKE source_record INCLUDING DEFAULTS) ON COMMIT DROP")
            with cur.copy(f"COPY staging_record ({cols}) FROM STDIN") as copy:   # column list is a constant
                for row, raw_json in zip(records[NORMALIZED_COLUMNS].itertuples(index=False, name=None), raw):
                    copy.write_row([batch_id, raw_json, *(_clean(v) for v in row)])
            cur.execute(f"""
                SELECT s.record_id, t.batch_id
                FROM staging_record s JOIN source_record t USING (record_id)
                WHERE NOT ({same})
                ORDER BY s.record_id
            """)
            clashes = cur.fetchall()
            if clashes:
                examples = ", ".join(f"{rid} (stored in batch {b})" for rid, b in clashes[:5])
                raise RecordIdCollision(
                    f"{len(clashes)} record_id(s) already exist with different content, e.g. {examples}. "
                    "This usually means a second data set reuses ids (test ids restarting at 1). "
                    "Load it with namespaced ids (pm.ingest.load.namespace_ids) or into a fresh database."
                )
            cur.execute(
                f"INSERT INTO source_record ({cols}) SELECT {cols} FROM staging_record "
                "ON CONFLICT (record_id) DO NOTHING"
            )
            inserted = cur.rowcount
            if inserted:
                # refresh planner statistics in the same transaction: the batch-scoped blocking joins run
                # right after a load, and with stale statistics PostgreSQL assumes the new batch is tiny
                # and picks a plan that ran for over 10 minutes on a 40k-record batch
                cur.execute("ANALYZE source_record")
    skipped = len(records) - inserted
    log.info("batch %s: inserted %d records, skipped %d already loaded", batch_id, inserted, skipped)
    return inserted
