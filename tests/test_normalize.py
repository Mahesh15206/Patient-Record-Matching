from datetime import date

import pandas as pd
import pytest

from pm.contracts import NORMALIZED_COLUMNS
from pm.normalize import dates, names
from pm.normalize import phones_address as pa
from pm.normalize.normalize import normalize_df


@pytest.mark.parametrize("raw,expected", [
    ("SMITH, John A", ("john", "a", "smith")),
    ("Dr. José Núñez", ("jose", None, "nunez")),
    ("Mary-Ann  O'Brien", ("mary", "ann", "obrien")),
    ("Madonna", ("madonna", None, None)),
    (None, (None, None, None)),
])
def test_split_full_name(raw, expected):
    assert names.split_full_name(raw) == expected


def test_nickname_and_metaphone():
    assert names.canonical_first("bill") == "william"
    assert names.canonical_first("priya") == "priya"
    assert names.metaphone("smith") == names.metaphone("smyth")


@pytest.mark.parametrize("raw,dayfirst,expected", [
    ("1990-04-03", True, date(1990, 4, 3)),
    ("03/04/1990", True, date(1990, 4, 3)),
    ("03/04/1990", False, date(1990, 3, 4)),
    ("25/12/1985", False, date(1985, 12, 25)),   # month > 12 corrects a wrong hint
    ("3 Apr 1990", True, date(1990, 4, 3)),
    ("19900403", True, date(1990, 4, 3)),
    ("31/02/1990", True, None),
    ("2999-01-01", True, None),
    ("not a date", True, None),
    ("", True, None),
])
def test_parse_date(raw, dayfirst, expected):
    assert dates.parse_date(raw, dayfirst) == expected


def test_infer_dayfirst():
    assert dates.infer_dayfirst(pd.Series(["25/01/1990", "03/04/1991"])) is True
    assert dates.infer_dayfirst(pd.Series(["01/25/1990", "03/04/1991"])) is False


def test_ambiguity():
    assert dates.is_ambiguous(date(1990, 4, 3))
    assert not dates.is_ambiguous(date(1990, 4, 4))
    assert not dates.is_ambiguous(date(1990, 4, 25))


@pytest.mark.parametrize("raw,expected", [
    ("+91 98450-12345", "9845012345"),
    ("(022) 2345 6789", "2223456789"),
    ("0000000000", None),
    ("12345", None),
    (9845012345.0, "9845012345"),
    (None, None),
])
def test_clean_phone(raw, expected):
    assert pa.clean_phone(raw) == expected


def test_address_and_postcode():
    addr = pa.clean_address("12, M.G. Rd, Apt 4, Hyderabad 500032")
    assert addr == "12 m g road apartment 4 hyderabad 500032"
    assert pa.extract_postcode(addr) == "500032"
    assert pa.extract_postcode(addr, explicit="560 001") == "560001"


def test_gender():
    assert [pa.clean_gender(g) for g in ["Male", "f", "2", "x", None]] == ["M", "F", "F", "U", "U"]


def _raw():
    return pd.DataFrame({
        "record_id": ["c:1", "l:1", "p:1", "i:1"],
        "source": ["clinic", "lab", "pharmacy", "insurer"],
        "first_name": ["John", None, None, None],
        "last_name": ["Smith", None, None, None],
        "full_name": [None, "SMITH, Jon", "Smith John", "Bill Smyth"],
        "dob_raw": ["1990-04-03", "04/03/1990", None, "3 Apr 1990"],
        "gender_raw": ["M", "male", None, "1"],
        "phone_raw": ["+91 98450 12345", "9845012345", None, None],
        "address_raw": ["12 MG Rd 500032", None, None, None],
        "member_no_raw": ["XX-4521", None, None, "4521"],
        "true_entity_id": ["E1", "E1", "E1", "E2"],
    })


def test_normalize_df_contract_and_values():
    out = normalize_df(_raw())
    assert list(out.columns[: len(NORMALIZED_COLUMNS)]) == NORMALIZED_COLUMNS
    assert out.loc[0, "full_name"] == "john smith"
    assert out.loc[1, "first_name"] == "jon" and out.loc[1, "last_name"] == "smith"
    assert out.loc[3, "first_canonical"] == "william"
    assert out.loc[0, "postcode"] == "500032"
    assert out["true_entity_id"].tolist() == ["E1", "E1", "E1", "E2"]


def test_block_keys_catch_variants():
    out = normalize_df(_raw()).set_index("record_id")
    # same phone
    assert out.loc["c:1", "bk_phone"] == out.loc["l:1", "bk_phone"]
    # swapped name parts ("Smith John") and a missing DOB still share the names key
    assert out.loc["p:1", "bk_names"] == out.loc["c:1", "bk_names"]
    # nickname + spelling variant (Bill Smyth vs William Smith) also share it
    assert out.loc["i:1", "bk_names"] == normalize_df(pd.DataFrame({
        "record_id": ["x:1"], "first_name": ["William"], "last_name": ["Smith"]})).loc[0, "bk_names"]
    # 1990-04-03 vs 1990-03-04 (day/month swapped across sources) share the swap key
    assert out.loc["c:1", "bk_dob_initials"] == out.loc["l:1", "bk_dob_initials"]
    # missing parts give no key rather than a bogus one
    assert out.loc["p:1", "bk_lastmeta_by"] is None
