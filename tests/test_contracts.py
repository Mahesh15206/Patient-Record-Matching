import pandas as pd
import pytest

from pm.blocking.candidates import generate_candidates_inmemory
from pm.contracts import NORMALIZED_COLUMNS, ContractError, check_pairs, order_pair
from pm.normalize.normalize import normalize_df


def _raw():
    return pd.DataFrame({
        "record_id": ["clinic:1", "lab:7", "pharm:3"],
        "source": ["clinic", "lab", "pharm"],
        "first_name": ["John", "john", "Mary"],
        "middle_name": [None, None, None],
        "last_name": ["Smith", "SMITH", "Jones"],
        "dob_raw": ["1990-04-03", "1990-04-03", "1985-01-20"],
    })


def test_normalize_returns_contract_columns():
    out = normalize_df(_raw(), source="test")
    assert list(out.columns[: len(NORMALIZED_COLUMNS)]) == NORMALIZED_COLUMNS
    assert out["first_name"].tolist() == ["john", "john", "mary"]


def test_inmemory_blocking_finds_same_person_and_orders_pairs():
    pairs = generate_candidates_inmemory(normalize_df(_raw(), source="test"))
    assert list(pairs[["record_id_l", "record_id_r"]].itertuples(index=False, name=None)) == [
        ("clinic:1", "lab:7")
    ]


def test_check_pairs_rejects_unordered_pairs():
    bad = pd.DataFrame({"record_id_l": ["b"], "record_id_r": ["a"]})
    with pytest.raises(ContractError):
        check_pairs(bad)


def test_order_pair():
    assert order_pair("z", "a") == ("a", "z")
