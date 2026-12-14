import json
import sys
from pathlib import Path

import pandas as pd
import pytest

from pm.ingest.adapters import COMMON_RAW_COLUMNS, load_source, make_adapter
from pm.normalize.normalize import normalize_df

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from make_synthetic import generate  # noqa: E402


def test_alias_mapping_is_case_and_punctuation_insensitive():
    df = pd.DataFrame({"Patient ID": ["7"], "Given-Name": ["Ann"], "SURNAME": ["Lee"], "D.O.B": ["1990-01-02"],
                       "Mobile No": ["9845012345"], "Pin Code": ["500032"], "E-Mail": ["Ann.Lee@Mail.com"]})
    row = make_adapter("clinic").to_common(df).iloc[0]
    assert row["record_id"] == "clinic:7"
    assert (row["first_name"], row["last_name"], row["dob_raw"]) == ("Ann", "Lee", "1990-01-02")
    assert (row["phone_raw"], row["postcode_raw"], row["email_raw"]) == ("9845012345", "500032", "Ann.Lee@Mail.com")


def test_missing_id_column_gets_row_numbers():
    out = make_adapter("lab").to_common(pd.DataFrame({"name": ["A B", "C D"]}))
    assert out["record_id"].tolist() == ["lab:1", "lab:2"]
    assert list(out.columns) == COMMON_RAW_COLUMNS


def test_source_column_splits_one_file(tmp_path):
    pd.DataFrame({"source_system": ["clinic", "lab"], "id": ["1", "1"], "name": ["A B", "A B"]}).to_csv(
        tmp_path / "all.csv", index=False)
    assert sorted(load_source(str(tmp_path / "all.csv"))["record_id"]) == ["clinic:1", "lab:1"]


def test_nested_jsonl_fifth_source_with_email(tmp_path):
    rec = {"mrn": "H1", "patient": {"name": {"given": "Kavya", "family": "Nair"},
                                    "birthDate": "2001-07-09T00:00:00", "sex": "female"},
           "contact": {"mobile": "+91-98450-12345", "email": "Kavya.Nair@Gmail.com"},
           "address": {"line": "12, mg road, kochi", "pin": "682001"}, "insurance": {"memberId": None},
           "admittedOn": "2024-02-11T09:00:00"}
    (tmp_path / "hospital.jsonl").write_text(json.dumps(rec) + "\n")
    rec_out = normalize_df(load_source(str(tmp_path))).iloc[0]
    assert rec_out["record_id"] == "hospital:H1"
    assert (rec_out["first_name"], rec_out["last_name"], str(rec_out["dob"])) == ("kavya", "nair", "2001-07-09")
    assert rec_out["gender"] == "F" and rec_out["phone"] == "9845012345" and rec_out["postcode"] == "682001"
    assert rec_out["email"] == rec_out["bk_email"] == "kavya.nair@gmail.com"
    assert rec_out["member_no_partial"] is None and str(rec_out["record_date"]) == "2024-02-11"


def test_excel_input(tmp_path):
    pd.DataFrame({"id": ["5"], "first_name": ["Ravi"], "last_name": ["Teja"]}).to_excel(
        tmp_path / "clinic.xlsx", index=False)
    assert load_source(str(tmp_path / "clinic.xlsx"))["record_id"].tolist() == ["clinic:5"]


@pytest.mark.parametrize("name,content,message", [
    ("clinic.csv", "", "is empty"),
    ("hospital.json", "{not json", "not valid JSON"),
    ("notes.txt", "hello", "Unsupported file type"),
])
def test_bad_files_give_clear_errors(tmp_path, name, content, message):
    (tmp_path / name).write_text(content)
    with pytest.raises(RuntimeError, match=message):
        load_source(str(tmp_path / name))


def test_unknown_columns_only_does_not_crash():
    raw = make_adapter("odd").to_common(pd.DataFrame({"foo": ["x"], "bar": ["y"]}))
    rec = normalize_df(raw).iloc[0]
    assert rec["record_id"] == "odd:1" and rec["full_name"] is None and rec["bk_names"] is None


@pytest.fixture(scope="module")
def generated(tmp_path_factory):
    d = tmp_path_factory.mktemp("gen")
    counts = generate(400, d, seed=1)
    return d, counts


def test_generated_sources_have_no_labels_and_all_map(generated):
    d, counts = generated
    assert set(counts["main"]) == {"clinic", "lab", "pharmacy", "insurer", "hospital"}
    raw = load_source(str(d / "sources"))
    assert "true_entity_id" not in raw.columns                 # truth lives only in truth.csv
    recs = normalize_df(raw)
    truth = pd.read_csv(d / "truth.csv", dtype=str)
    assert set(recs["record_id"]) == set(truth.loc[truth["is_late"] == "0", "record_id"])
    by_source = recs.groupby("source")
    assert by_source["last_name"].apply(lambda s: s.notna().mean()).min() > 0.9
    assert by_source["dob"].apply(lambda s: s.notna().mean()).min() > 0.85
    assert recs.loc[recs["source"] == "hospital", "email"].notna().mean() > 0.5
    assert recs.loc[recs["source"] != "hospital", "email"].isna().all()


def test_generator_is_deterministic(tmp_path):
    generate(150, tmp_path / "a", seed=3)
    generate(150, tmp_path / "b", seed=3)
    for f in (tmp_path / "a").rglob("*.*"):
        assert f.read_bytes() == (tmp_path / "b" / f.relative_to(tmp_path / "a")).read_bytes()


def test_missing_input_gives_clear_error():
    with pytest.raises(RuntimeError, match="Input not found"):
        load_source("does/not/exist")
