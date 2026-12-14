"""Name cleaning, splitting, nicknames and phonetic codes."""
from __future__ import annotations

import csv
import re
from functools import lru_cache
from pathlib import Path

import jellyfish
from unidecode import unidecode

TITLES = {"mr", "mrs", "ms", "miss", "dr", "prof", "sir", "smt", "shri", "sri", "jr", "sr", "ii", "iii", "md"}
_NON_LETTER = re.compile(r"[^a-z\s]")
_SPACES = re.compile(r"\s+")


def clean_name(value) -> str | None:
    """Lowercase ascii letters and single spaces; titles and punctuation removed. Empty -> None."""
    if value is None or (isinstance(value, float) and value != value):
        return None
    text = unidecode(str(value)).lower().replace("-", " ").replace(".", " ")
    text = _NON_LETTER.sub("", text)
    tokens = [t for t in _SPACES.split(text) if t and t not in TITLES]
    return " ".join(tokens) or None


def split_full_name(value) -> tuple[str | None, str | None, str | None]:
    """Split a single name field into (first, middle, last).

    "SMITH, John A" -> (john, a, smith);  "John A Smith" -> (john, a, smith).
    """
    if value is None or (isinstance(value, float) and value != value):
        return None, None, None
    raw = str(value)
    if "," in raw:
        last_part, rest = raw.split(",", 1)
        last = clean_name(last_part)
        rest_tokens = (clean_name(rest) or "").split()
        first = rest_tokens[0] if rest_tokens else None
        middle = " ".join(rest_tokens[1:]) or None
        return first, middle, last
    tokens = (clean_name(raw) or "").split()
    if not tokens:
        return None, None, None
    if len(tokens) == 1:
        return tokens[0], None, None
    return tokens[0], " ".join(tokens[1:-1]) or None, tokens[-1]


@lru_cache(maxsize=1)
def _nicknames() -> dict[str, str]:
    path = Path(__file__).with_name("nicknames.csv")
    with open(path, newline="") as f:
        return {row["nickname"]: row["canonical"] for row in csv.DictReader(f)}


def canonical_first(first: str | None) -> str | None:
    """Resolve a nickname to its formal first name (bill -> william)."""
    if not first:
        return None
    return _nicknames().get(first, first)


@lru_cache(maxsize=200_000)
def metaphone(name: str | None) -> str | None:
    """Phonetic code of the first token, so 'smyth' and 'smith' share a code."""
    if not name:
        return None
    code = jellyfish.metaphone(name.split()[0])
    return code or None
