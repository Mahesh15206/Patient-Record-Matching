import pandas as pd
import pytest

from pm.contracts import order_pair
from pm.ingest.load import load_records
from pm.normalize.normalize import normalize_df
from pm.persist.incremental import link_incremental
from pm.persist.links import (entity_of, entity_records, list_review, merge_entities, persist_results,
                              resolve_review, unmerge_record)

BASE = pd.DataFrame({
    "record_id": ["clinic:1", "lab:1", "pharmacy:1", "clinic:2", "clinic:3"],
    "full_name": ["John Smith", "SMITH, Jon", "Smith John", "Priya Reddy", "Priya Reddy"],
    "dob_raw": ["1990-04-03", "1990-04-03", None, "1985-01-20", "1985-01-20"],
    "phone_raw": ["9845012345", None, "9845012345", None, None],
    "true_entity_id": ["E1", "E1", "E1", "E3", "E3"],
})


def _scalar(conn, query, params=()):
    with conn.cursor() as cur:
        cur.execute(query, params)
        return cur.fetchone()[0]


def _base_linked(conn):
    load_records(conn, normalize_df(BASE), "base")
    assign = pd.DataFrame({"record_id": BASE["record_id"], "entity_id": BASE["true_entity_id"],
                           "confidence": [0.9, 0.9, 0.8, 0.95, 0.95]})
    review = pd.DataFrame({"record_id_l": ["clinic:1"], "record_id_r": ["clinic:2"], "prob": [0.4],
                           "reason": ["same phone, different name"]})
    return persist_results(conn, assign, None, review, "test-v1")


def test_persist_creates_entities_links_history(db_conn):
    created = _base_linked(db_conn)
    assert set(created) == {"E1", "E3"}
    ents = entity_of(db_conn, list(BASE["record_id"]))
    assert ents["clinic:1"] == ents["lab:1"] == ents["pharmacy:1"] != ents["clinic:2"]
    assert _scalar(db_conn, "SELECT count(*) FROM entity_history WHERE event_type = 'create'") == 5
    assert len(entity_records(db_conn, created["E3"])) == 2
    assert list_review(db_conn)["reason"].tolist() == ["same phone, different name"]


def test_one_entity_per_record_is_enforced_by_the_database(db_conn):
    psycopg = pytest.importorskip("psycopg")
    created = _base_linked(db_conn)
    with pytest.raises(psycopg.errors.UniqueViolation):
        with db_conn.cursor() as cur:
            cur.execute("INSERT INTO record_entity_link (record_id, entity_id, confidence, method, model_version) "
                        "VALUES ('clinic:1', %s, 0.5, 'model', 'x')", (created["E3"],))


def test_failed_persist_rolls_back_everything(db_conn):
    load_records(db_conn, normalize_df(BASE), "base")
    bad = pd.DataFrame({"record_id": ["clinic:1", "no-such-record"], "entity_id": ["A", "A"],
                        "confidence": [0.9, 0.9]})
    with pytest.raises(Exception):
        persist_results(db_conn, bad, None, None, "v")
    assert _scalar(db_conn, "SELECT count(*) FROM record_entity_link") == 0
    assert _scalar(db_conn, "SELECT count(*) FROM entity") == 0
    assert _scalar(db_conn, "SELECT count(*) FROM entity_history") == 0


def test_merge_unmerge_and_review(db_conn):
    created = _base_linked(db_conn)
    e1, e3 = created["E1"], created["E3"]
    assert merge_entities(db_conn, e1, e3, "test") == 2
    assert set(entity_of(db_conn, ["clinic:2", "clinic:3"]).values()) == {e1}
    new_id = unmerge_record(db_conn, "clinic:2", "wrong merge")
    assert entity_of(db_conn, ["clinic:2"])["clinic:2"] == new_id
    assert _scalar(db_conn, "SELECT count(*) FROM entity_history WHERE event_type IN ('merge','unmerge')") == 3

    review_id = int(list_review(db_conn)["review_id"].iloc[0])
    assert resolve_review(db_conn, review_id, accept=False) == "rejected"
    with pytest.raises(ValueError, match="already rejected"):
        resolve_review(db_conn, review_id, accept=True)


def test_rerun_is_idempotent_and_relinks(db_conn):
    _base_linked(db_conn)
    # second run moves pharmacy:1 to its own group
    assign = pd.DataFrame({"record_id": ["pharmacy:1"], "entity_id": ["X"], "confidence": [1.0]})
    persist_results(db_conn, assign, None, None, "test-v2")
    assert _scalar(db_conn, "SELECT count(*) FROM entity_history WHERE event_type = 'relink'") == 1
    assert _scalar(db_conn, "SELECT method FROM record_entity_link WHERE record_id = 'pharmacy:1'") == "singleton"


def fake_scorer(truth: dict, uncertain: set):
    """Probability 0.95 for the same true person, 0.5 for listed uncertain pairs, else 0.05."""
    def score(pairs, records):
        probs = []
        for left, right in zip(pairs["record_id_l"], pairs["record_id_r"]):
            if order_pair(left, right) in uncertain:
                probs.append(0.5)
            else:
                probs.append(0.95 if truth.get(left) == truth.get(right) else 0.05)
        return pairs[["record_id_l", "record_id_r"]].assign(prob=probs, model_version="fake")
    return score


def test_incremental_join_new_and_review(db_conn):
    created = _base_linked(db_conn)
    late = pd.DataFrame({
        "record_id": ["insurer:1", "insurer:2", "insurer:3", "insurer:4"],
        "full_name": ["Jon Smith", "Kavya Nair", "Kavya Nair", "Priya Reddi"],
        "dob_raw": ["1990-04-03", "2001-07-09", "2001-07-09", "1985-01-20"],
        "phone_raw": ["9845012345", None, None, None],
        "true_entity_id": ["E1", "E9", "E9", "E4"],
    })
    truth = dict(zip(BASE["record_id"], BASE["true_entity_id"])) | dict(zip(late["record_id"], late["true_entity_id"]))
    uncertain = {order_pair("insurer:4", "clinic:2"), order_pair("insurer:4", "clinic:3")}
    out = link_incremental(db_conn, normalize_df(late), fake_scorer(truth, uncertain), "fake", batch_id="late1")
    out = out.set_index("record_id")

    assert out.loc["insurer:1", "entity_id"] == created["E1"]               # joined existing
    assert out.loc["insurer:1", "decision"] == "joined_existing"
    assert out.loc["insurer:2", "entity_id"] == out.loc["insurer:3", "entity_id"]   # new pair grouped
    assert out.loc["insurer:2", "decision"] == "new_entity"
    assert out.loc["insurer:4", "decision"] == "new_entity"                 # uncertain -> own entity ...
    pairs = set(zip(list_review(db_conn)["record_id_l"], list_review(db_conn)["record_id_r"]))
    assert order_pair("insurer:4", "clinic:2") in pairs                     # ... and sent to review
    # existing links untouched
    assert entity_of(db_conn, ["clinic:1"])["clinic:1"] == created["E1"]


def test_incremental_never_auto_merges_existing_entities(db_conn):
    created = _base_linked(db_conn)
    late = pd.DataFrame({"record_id": ["insurer:7"], "full_name": ["John Smith"], "dob_raw": ["1990-04-03"],
                         "phone_raw": ["9845012345"]})
    def score(pairs, records):   # claims it matches both E1 and E3 very strongly
        return pairs[["record_id_l", "record_id_r"]].assign(prob=0.99, model_version="fake")
    # give an E3 record the same phone key so blocking finds candidates in both entities
    with db_conn.cursor() as cur:
        cur.execute("UPDATE source_record SET bk_phone = '5012345' WHERE record_id = 'clinic:2'")
    out = link_incremental(db_conn, normalize_df(late), score, "fake", batch_id="late2")
    assert out["decision"].tolist() == ["joined_existing_review"]
    ents = entity_of(db_conn, ["clinic:1", "clinic:2", "insurer:7"])
    assert ents["clinic:1"] != ents["clinic:2"]                 # the two existing people stay apart
    assert ents["insurer:7"] in {created["E1"], created["E3"]}   # new record joins one of them
    reasons = list_review(db_conn)["reason"]
    assert reasons.str.contains("merge only after review").any()
    # a reviewer accepting that item is what merges them
    review_id = int(list_review(db_conn).loc[reasons.str.contains("merge only after review"), "review_id"].iloc[0])
    resolve_review(db_conn, review_id, accept=True)
    assert len(set(entity_of(db_conn, ["clinic:1", "clinic:2", "insurer:7"]).values())) == 1
