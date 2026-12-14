"""Shared fixtures. Database tests run in a throwaway schema and are skipped when PostgreSQL is not running."""
from __future__ import annotations

import os
import uuid

import pytest

from pm.config import ROOT, _load_dotenv


@pytest.fixture()
def db_conn():
    psycopg = pytest.importorskip("psycopg")
    _load_dotenv()
    url = os.environ.get("DATABASE_URL")
    if not url:
        pytest.skip("DATABASE_URL not set")
    try:
        conn = psycopg.connect(url, autocommit=True)
    except psycopg.OperationalError:
        pytest.skip("PostgreSQL not running (start it with `make db`)")
    schema = f"test_{uuid.uuid4().hex[:8]}"
    with conn.cursor() as cur:
        cur.execute(f"CREATE SCHEMA {schema}")
        cur.execute(f"SET search_path TO {schema}, public")
        cur.execute((ROOT / "sql" / "001_extensions.sql").read_text())
        for name in ("002_schema.sql", "003_indexes.sql"):
            cur.execute((ROOT / "sql" / name).read_text())
    try:
        yield conn
    finally:
        with conn.cursor() as cur:
            cur.execute(f"DROP SCHEMA {schema} CASCADE")
        conn.close()
