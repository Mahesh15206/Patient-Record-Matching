"""Phone, address, postcode, member number and gender cleaning."""
from __future__ import annotations

import re

from unidecode import unidecode

_DIGITS = re.compile(r"\D")
_JUNK_PHONES = {"1234567890", "0123456789", "9876543210"}
_POSTCODE = re.compile(r"\b(\d{6}|\d{5}(?:-\d{4})?)\b")
_ADDR_PUNCT = re.compile(r"[^a-z0-9\s]")
_SPACES = re.compile(r"\s+")
ADDRESS_ABBREVIATIONS = {
    "st": "street", "str": "street", "rd": "road", "ave": "avenue", "av": "avenue", "blvd": "boulevard",
    "ln": "lane", "dr": "drive", "ct": "court", "pl": "place", "apt": "apartment", "appt": "apartment",
    "flr": "floor", "fl": "floor", "no": "number", "nr": "near", "opp": "opposite", "nagr": "nagar",
    "colny": "colony", "clny": "colony", "sec": "sector", "ext": "extension", "hwy": "highway",
    "n": "north", "s": "south", "e": "east", "w": "west", "bldg": "building", "blk": "block",
}
_EMAIL = re.compile(r"^[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}$")
GENDER_MAP = {"m": "M", "male": "M", "man": "M", "1": "M", "f": "F", "female": "F", "woman": "F", "2": "F"}


def _blank(value) -> bool:
    return value is None or (isinstance(value, float) and value != value) or str(value).strip() == ""


def clean_phone(value) -> str | None:
    """Digits only, last 10 kept (drops country code); None when too short or obvious junk."""
    if _blank(value):
        return None
    digits = _DIGITS.sub("", str(value))
    if isinstance(value, float):              # 9876543210.0 read as float
        digits = _DIGITS.sub("", str(int(value)))
    digits = digits[-10:]
    if len(digits) < 7 or len(set(digits)) == 1 or digits in _JUNK_PHONES:
        return None
    return digits


def clean_address(value) -> str | None:
    if _blank(value):
        return None
    text = _ADDR_PUNCT.sub(" ", unidecode(str(value)).lower())
    tokens = [ADDRESS_ABBREVIATIONS.get(t, t) for t in _SPACES.split(text) if t]
    return " ".join(tokens) or None


def extract_postcode(address: str | None, explicit=None) -> str | None:
    """Use an explicit postcode column when present, else the last 5/6-digit group in the address."""
    if not _blank(explicit):
        digits = _DIGITS.sub("", str(explicit))
        return digits[:6] or None
    if not address:
        return None
    found = _POSTCODE.findall(address)
    return found[-1][:6] if found else None


def clean_member_no(value) -> str | None:
    if _blank(value):
        return None
    digits = _DIGITS.sub("", str(value))
    return digits or None


def clean_gender(value) -> str:
    if _blank(value):
        return "U"
    return GENDER_MAP.get(str(value).strip().lower(), "U")


def clean_email(value) -> str | None:
    """Lowercase and trim; None unless it looks like name@domain.tld."""
    if _blank(value):
        return None
    email = str(value).strip().lower()
    return email if _EMAIL.match(email) else None
