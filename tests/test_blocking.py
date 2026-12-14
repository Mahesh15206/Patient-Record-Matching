import pandas as pd

from pm.blocking.candidates import candidates_for_record, generate_candidates, generate_candidates_inmemory
from pm.ingest.load import load_records
from pm.normalize.normalize import normalize_df

RAW = pd.DataFrame({
    "record_id": ["clinic:1", "lab:1", "pharmacy:1", "insurer:1", "clinic:2", "clinic:3"],
    "source": ["clinic", "lab", "pharmacy", "insurer", "clinic", "clinic"],
    "full_name": ["John Smith", "SMITH, Jon", "Smith John", "Bill Smyth", "Priya Reddy", "Priya Reddy"],
    "dob_raw": ["1990-04-03", "1990-04-03", None, "1971-06-20", "1985-01-20", "1985-01-20"],
    "phone_raw": ["9845012345", None, "9845012345", None, None, None],
    "true_entity_id": ["E1", "E1", "E1", "E2", "E3", "E3"],
})


def _pairs(df):
    return set(zip(df["record_id_l"], df["record_id_r"]))


def test_inmemory_pairs_are_ordered_and_unique():
    pairs = generate_candidates_inmemory(normalize_df(RAW))
    assert all(a < b for a, b in _pairs(pairs))
    assert not pairs.duplicated(["record_id_l", "record_id_r"]).any()
    assert ("clinic:1", "pharmacy:1") in _pairs(pairs)          # swapped name + same phone


def test_block_cap_skips_huge_blocks():
    many = pd.DataFrame({"record_id": [f"r{i:03d}" for i in range(10)], "bk_phone": ["1234567"] * 10})
    for k in ("bk_lastmeta_by", "bk_firstmeta_md", "bk_names", "bk_dob_initials", "bk_member",
              "bk_post_initials"):
        many[k] = None
    assert generate_candidates_inmemory(many, max_block_size=5).empty
    assert len(generate_candidates_inmemory(many, max_block_size=10)) == 45


def test_sql_blocking_matches_inmemory(db_conn):
    recs = normalize_df(RAW)
    assert load_records(db_conn, recs, "b1") == 6
    assert load_records(db_conn, recs, "b1") == 0                # idempotent reload
    sql_pairs = generate_candidates(db_conn, batch_id="b1", scope="within")
    assert _pairs(sql_pairs) == _pairs(generate_candidates_inmemory(recs))
    assert ("clinic:2", "clinic:3") in _pairs(sql_pairs)


def test_scopes_keep_batches_apart(db_conn):
    recs = normalize_df(RAW)
    load_records(db_conn, recs.iloc[:3], "old")
    load_records(db_conn, recs.iloc[3:], "new")
    within_new = _pairs(generate_candidates(db_conn, batch_id="new", scope="within"))
    assert within_new == {("clinic:2", "clinic:3")}
    touching = _pairs(generate_candidates(db_conn, batch_id="new", scope="touching"))
    assert ("clinic:1", "lab:1") not in touching                 # both old: not touching the new batch


def test_candidates_for_record_uses_keys_and_trigram(db_conn):
    recs = normalize_df(RAW)
    load_records(db_conn, recs, "b1")
    query = normalize_df(pd.DataFrame({"record_id": ["api:1"], "full_name": ["Jhon Smith"],
                                       "phone_raw": ["+91 98450 12345"]})).iloc[0].to_dict()
    found = candidates_for_record(db_conn, query)
    assert {"clinic:1", "pharmacy:1"} <= set(found["record_id"])
    assert "bk_phone" in found.set_index("record_id").loc["clinic:1", "matched_keys"]
    # excluding the batch removes everything stored in it
    assert candidates_for_record(db_conn, query, exclude_batch_id="b1").empty
