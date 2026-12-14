"""Source adapters (Member 1): map each source's columns to the common raw columns.

Most sources only differ in column names, so the default adapter matches columns by a list of
known aliases (case- and punctuation-insensitive). A source with an unusual layout gets its own
small subclass, registered in ADAPTERS. Adding a new source = one entry in ADAPTERS (often just
new aliases), nothing else in the pipeline changes.
"""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path

import pandas as pd

log = logging.getLogger(__name__)

COMMON_RAW_COLUMNS = [
    "record_id", "source", "first_name", "middle_name", "last_name", "full_name",
    "dob_raw", "gender_raw", "phone_raw", "address_raw", "postcode_raw", "member_no_raw", "record_date_raw",
    "email_raw",
]
LABEL_COLUMN = "true_entity_id"

COLUMN_ALIASES: dict[str, list[str]] = {
    "record_id": ["record_id", "id", "rec_id", "source_record_id", "patient_id", "lab_ref", "rx_id",
                  "member_ref", "mrn", "uid"],
    "source": ["source", "source_system", "system", "src"],
    "first_name": ["first_name", "firstname", "fname", "given_name", "givenname", "first", "forename",
                   "patient_name_given", "name_given"],
    "middle_name": ["middle_name", "middlename", "mname", "middle", "middle_initial"],
    "last_name": ["last_name", "lastname", "lname", "surname", "family_name", "familyname", "last",
                  "patient_name_family", "name_family"],
    "full_name": ["full_name", "fullname", "name", "patient_name", "patientname", "person_name"],
    "dob_raw": ["dob", "date_of_birth", "dateofbirth", "birth_date", "birthdate", "birthday", "d_o_b",
                "patient_birthdate", "patient_dob"],
    "gender_raw": ["gender", "sex", "gender_code", "gendercode", "patient_sex", "patient_gender"],
    "phone_raw": ["phone", "phone_no", "phone_number", "mobile", "mobile_no", "contact", "contact_no",
                  "telephone", "tel", "cell", "contact_mobile", "contact_phone", "mobile_number"],
    "address_raw": ["address", "addr", "address_line", "address1", "street_address", "full_address",
                    "address_text"],
    "postcode_raw": ["postcode", "pincode", "pin_code", "zip", "zipcode", "postal_code", "address_pin",
                     "address_postcode", "address_zip"],
    "member_no_raw": ["member_no", "member_number", "member_id", "insurance_no", "insurance_id",
                      "policy_no", "membership_no", "insurance_member_number", "insurance_memberid"],
    "record_date_raw": ["record_date", "visit_date", "collected_on", "updated_at", "created_at", "date",
                        "service_date", "recorded_on", "admittedon", "admitted_on", "admission_date"],
    "email_raw": ["email", "email_address", "e_mail", "mail", "contact_email", "email_id"],
    LABEL_COLUMN: ["true_entity_id", "entity_id", "true_entity", "cluster_id", "person_id", "label"],
}


def _norm(col: str) -> str:
    return re.sub(r"[^a-z0-9]", "_", str(col).strip().lower()).strip("_")


class SourceAdapter:
    """Default adapter: rename columns by alias, fill missing common columns with None."""

    name = "generic"
    extra_aliases: dict[str, list[str]] = {}

    def column_map(self, columns) -> dict[str, str]:
        aliases = {k: v + self.extra_aliases.get(k, []) for k, v in COLUMN_ALIASES.items()}
        normalised = {_norm(c): c for c in columns}
        mapping: dict[str, str] = {}
        for target, names in aliases.items():
            for alias in names:
                if alias in normalised and normalised[alias] not in mapping:
                    mapping[normalised[alias]] = target
                    break
        return mapping

    def to_common(self, df: pd.DataFrame) -> pd.DataFrame:
        mapping = self.column_map(df.columns)
        out = df.rename(columns=mapping)
        unmapped = [c for c in df.columns if c not in mapping]
        if unmapped:
            log.info("source %s: ignoring unmapped columns %s", self.name, unmapped)
        for col in COMMON_RAW_COLUMNS:
            if col not in out.columns:
                out[col] = None
        if out["record_id"].isna().all():
            out["record_id"] = range(1, len(out) + 1)
        out["source"] = out["source"].fillna(self.name).astype(str)
        out["record_id"] = out["source"] + ":" + out["record_id"].astype(str)
        keep = COMMON_RAW_COLUMNS + ([LABEL_COLUMN] if LABEL_COLUMN in out.columns else [])
        return out[keep]


def make_adapter(source: str) -> SourceAdapter:
    cls = ADAPTERS.get(source, SourceAdapter)
    adapter = cls()
    adapter.name = source
    return adapter


# Register a subclass here only when a source needs more than alias renaming.
ADAPTERS: dict[str, type[SourceAdapter]] = {}


def _read(path: Path) -> pd.DataFrame:
    """Read any supported file as strings. Nested JSON is flattened: patient.name.given -> patient_name_given."""
    suffix = path.suffix.lower()
    if path.stat().st_size == 0:
        raise RuntimeError(f"{path.name} is empty")
    if suffix == ".csv":
        return pd.read_csv(path, dtype=str, keep_default_na=False, na_values=[""])
    if suffix in (".json", ".jsonl"):
        text = path.read_text(encoding="utf-8")
        try:
            rows = ([json.loads(line) for line in text.splitlines() if line.strip()] if suffix == ".jsonl"
                    else json.loads(text))
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"{path.name} is not valid JSON: {exc}") from exc
        if isinstance(rows, dict):           # {"records": [...]} or a single object
            rows = next((v for v in rows.values() if isinstance(v, list)), [rows])
        flat = pd.json_normalize(rows, sep="_")
        return flat.astype("object").where(flat.notna(), None).map(lambda v: None if v is None else str(v))
    if suffix == ".parquet":
        return pd.read_parquet(path).astype("string")
    if suffix in (".xlsx", ".xls"):
        return pd.read_excel(path, dtype=str)
    raise RuntimeError(f"Unsupported file type: {path.name}")


def load_source(path: str, source: str = "auto") -> pd.DataFrame:
    """Read one file or every data file in a folder and return common raw columns.

    source="auto": use the file's own `source` column if it has one, else the file name (clinic.csv -> clinic).
    """
    p = Path(path)
    if not p.exists():
        raise RuntimeError(f"Input not found: {path}")
    files = sorted(f for f in p.iterdir() if f.suffix.lower() in {".csv", ".json", ".jsonl", ".parquet",
                                                                   ".xlsx", ".xls"}) if p.is_dir() else [p]
    if not files:
        raise RuntimeError(f"No data files in {path}")
    frames = []
    for f in files:
        df = _read(f)
        name = f.stem.lower() if source == "auto" else source
        has_source_col = any(_norm(c) in COLUMN_ALIASES["source"] for c in df.columns)
        if has_source_col and source == "auto":
            src_col = next(c for c in df.columns if _norm(c) in COLUMN_ALIASES["source"])
            parts = [make_adapter(str(s)).to_common(g) for s, g in df.groupby(src_col, sort=False)]
            common = pd.concat(parts) if parts else make_adapter(name).to_common(df)
        else:
            common = make_adapter(name).to_common(df)
        log.info("read %s: %d rows", f.name, len(common))
        frames.append(common)
    out = pd.concat(frames, ignore_index=True)
    dupes = out["record_id"].duplicated()
    if dupes.any():
        log.warning("dropping %d duplicate record_ids", int(dupes.sum()))
        out = out[~dupes]
    return out.reset_index(drop=True)
