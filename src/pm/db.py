"""Database access (Member 1). Parameterised queries only: never build SQL with f-strings from data."""
from __future__ import annotations

import logging
from contextlib import contextmanager
from typing import Iterator

import pandas as pd
import psycopg

from pm.config import ROOT, database_url
from pm.contracts import NORMALIZED_COLUMNS

log = logging.getLogger(__name__)


def connect() -> psycopg.Connection:
    try:
        return psycopg.connect(database_url())
    except psycopg.OperationalError as exc:
        raise RuntimeError(
            "Cannot reach PostgreSQL. Start it with `make db` and check DATABASE_URL in .env."
        ) from exc


@contextmanager
def transaction(conn: psycopg.Connection) -> Iterator[psycopg.Cursor]:
    """Run a block in one transaction: commit on success, roll back on any error."""
    with conn.transaction():
        with conn.cursor() as cur:
            yield cur


def ping(conn: psycopg.Connection) -> bool:
    with conn.cursor() as cur:
        cur.execute("SELECT 1")
        return cur.fetchone() == (1,)


def fetch_records(conn: psycopg.Connection, record_ids: list[str]) -> pd.DataFrame:
    """Return NormalizedRecords (contract 3.1) for the given ids."""
    cols = ", ".join(NORMALIZED_COLUMNS)
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT {cols} FROM source_record WHERE record_id = ANY(%s)",  # column list is a constant
            (record_ids,),
        )
        rows = cur.fetchall()
    return pd.DataFrame(rows, columns=NORMALIZED_COLUMNS)


def apply_migrations(conn: psycopg.Connection) -> list[str]:
    """Run every sql/0*.sql file in order. Each file is idempotent (IF NOT EXISTS), so this is safe to repeat."""
    applied = []
    for path in sorted((ROOT / "sql").glob("0*.sql")):
        with conn.cursor() as cur:
            cur.execute(path.read_text())
        applied.append(path.name)
    conn.commit()
    return applied


if __name__ == "__main__":
    import sys

    if sys.argv[1:] != ["migrate"]:
        raise SystemExit("usage: python -m pm.db migrate")
    with connect() as c:
        print("applied:", ", ".join(apply_migrations(c)))
