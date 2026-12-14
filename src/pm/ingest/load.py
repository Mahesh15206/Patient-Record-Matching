"""Load NormalizedRecords into source_record (Member 1).

COPY into a temporary table, then INSERT ... ON CONFLICT DO NOTHING: fast for 200k+ rows and safe to
re-run (already-loaded record_ids are skipped, because source_record is immutable).
"""
from __future__ import annotations

import logging

import pandas as pd

from pm.contracts import NORMALIZED_COLUMNS, check_columns

log = logging.getLogger(__name__)

DB_COLUMNS = ["batch_id", "raw", *NORMALIZED_COLUMNS]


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
    """COPY records into source_record. Returns the number of new rows inserted."""
    check_columns(records, NORMALIZED_COLUMNS, "NormalizedRecords")
    raw = records["raw_json"] if "raw_json" in records.columns else pd.Series("{}", index=records.index)
    cols = ", ".join(DB_COLUMNS)
    with conn.transaction():
        with conn.cursor() as cur:
            cur.execute("CREATE TEMP TABLE staging_record (LIKE source_record INCLUDING DEFAULTS) ON COMMIT DROP")
            with cur.copy(f"COPY staging_record ({cols}) FROM STDIN") as copy:   # column list is a constant
                for row, raw_json in zip(records[NORMALIZED_COLUMNS].itertuples(index=False, name=None), raw):
                    copy.write_row([batch_id, raw_json, *(_clean(v) for v in row)])
            cur.execute(
                f"INSERT INTO source_record ({cols}) SELECT {cols} FROM staging_record "
                "ON CONFLICT (record_id) DO NOTHING"
            )
            inserted = cur.rowcount
    skipped = len(records) - inserted
    log.info("batch %s: inserted %d records, skipped %d already loaded", batch_id, inserted, skipped)
    return inserted
