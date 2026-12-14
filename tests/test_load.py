import pandas as pd
import pytest

from pm.ingest.load import RecordIdCollision, load_records, namespace_ids, strip_namespace
from pm.normalize.normalize import normalize_df

DEV = pd.DataFrame({"record_id": ["clinic:1", "clinic:2"], "source": ["clinic", "clinic"],
                    "full_name": ["John Smith", "Priya Reddy"], "dob_raw": ["1990-04-03", "1985-01-20"]})
# a test file whose ids restart at 1: clinic:1 is a DIFFERENT person here
TEST = pd.DataFrame({"record_id": ["clinic:1", "clinic:3"], "source": ["clinic", "clinic"],
                     "full_name": ["Kavya Nair", "Arjun Rao"], "dob_raw": ["2001-07-09", "1979-11-30"]})


def _count(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM source_record")
        return cur.fetchone()[0]


def test_reloading_the_same_records_is_skipped(db_conn):
    assert load_records(db_conn, normalize_df(DEV), "dev") == 2
    assert load_records(db_conn, normalize_df(DEV), "dev-again") == 0


def test_id_collision_with_different_content_fails_and_writes_nothing(db_conn):
    load_records(db_conn, normalize_df(DEV), "dev")
    with pytest.raises(RecordIdCollision, match="clinic:1"):
        load_records(db_conn, normalize_df(TEST), "test")
    assert _count(db_conn) == 2            # clinic:3 was not half-loaded either


def test_namespaced_ids_load_next_to_dev_and_strip_back(db_conn):
    load_records(db_conn, normalize_df(DEV), "dev")
    test = namespace_ids(normalize_df(TEST), "test-1")
    assert test["record_id"].tolist() == ["test-1@clinic:1", "test-1@clinic:3"]
    assert load_records(db_conn, test, "test-1") == 2
    assert strip_namespace(test["record_id"]).tolist() == ["clinic:1", "clinic:3"]
    assert strip_namespace(pd.Series(["clinic:9"])).tolist() == ["clinic:9"]


def test_namespace_rejects_separator():
    with pytest.raises(ValueError):
        namespace_ids(normalize_df(DEV), "bad@name")
