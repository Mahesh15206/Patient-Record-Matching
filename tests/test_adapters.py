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
                       "Mobile No": ["9845012345"], "Pin Code": ["500032"]})
    out = make_adapter("clinic").to_common(df)
    row = out.iloc[0]
    assert row["record_id"] == "clinic:7"
    assert (row["first_name"], row["last_name"], row["dob_raw"]) == ("Ann", "Lee", "1990-01-02")
    assert (row["phone_raw"], row["postcode_raw"]) == ("9845012345", "500032")


def test_missing_id_column_gets_row_numbers():
    out = make_adapter("lab").to_common(pd.DataFrame({"name": ["A B", "C D"]}))
    assert out["record_id"].tolist() == ["lab:1", "lab:2"]
    assert list(out.columns) == COMMON_RAW_COLUMNS


def test_source_column_splits_one_file(tmp_path):
    pd.DataFrame({"source_system": ["clinic", "lab"], "id": ["1", "1"], "name": ["A B", "A B"]}).to_csv(
        tmp_path / "all.csv", index=False)
    out = load_source(str(tmp_path / "all.csv"))
    assert sorted(out["record_id"]) == ["clinic:1", "lab:1"]


@pytest.fixture(scope="module")
def synthetic_dir(tmp_path_factory):
    d = tmp_path_factory.mktemp("syn")
    generate(300, d, seed=1)
    return d


def test_synthetic_sources_all_map(synthetic_dir):
    raw = load_source(str(synthetic_dir))
    assert set(raw["source"]) == {"clinic", "lab", "pharmacy", "insurer"}
    assert raw["true_entity_id"].notna().all()
    recs = normalize_df(raw)
    # every source yields names and most yield DOBs despite four different formats
    assert recs.groupby("source")["last_name"].apply(lambda s: s.notna().mean()).min() > 0.9
    assert recs.groupby("source")["dob"].apply(lambda s: s.notna().mean()).min() > 0.85


def test_missing_input_gives_clear_error():
    with pytest.raises(RuntimeError, match="Input not found"):
        load_source("does/not/exist")
