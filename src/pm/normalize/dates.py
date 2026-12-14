"""Date-of-birth parsing that copes with mixed formats and dd/mm vs mm/dd ambiguity."""
from __future__ import annotations

import re
from datetime import date, datetime

import pandas as pd

MIN_DOB = date(1900, 1, 1)
_NUMERIC = re.compile(r"^\s*(\d{1,4})[/\-.](\d{1,2})[/\-.](\d{1,4})\s*$")
_ISO_DATETIME = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}")
_TEXT_FORMATS = ["%d %b %Y", "%d-%b-%Y", "%b %d %Y", "%d %B %Y", "%B %d %Y", "%b %d, %Y", "%B %d, %Y", "%Y%m%d"]


def infer_dayfirst(values: pd.Series) -> bool:
    """Decide day-first vs month-first for one source by looking for parts greater than 12.

    If any numeric date has its first part > 12 the source is day-first; if any has its
    second part > 12 it is month-first. Defaults to day-first (Indian convention).
    """
    first_big = second_big = 0
    for v in values.dropna().astype(str).head(5000):
        m = _NUMERIC.match(v)
        if not m or len(m.group(1)) == 4:
            continue
        a, b = int(m.group(1)), int(m.group(2))
        first_big += a > 12
        second_big += b > 12
    return not (second_big > first_big)


def parse_date(value, dayfirst: bool = True) -> date | None:
    """Parse one date string; returns None for blanks, junk, future dates or dates before 1900."""
    if value is None or (isinstance(value, float) and value != value):
        return None
    if isinstance(value, (date, datetime)):
        d = value.date() if isinstance(value, datetime) else value
        return d if MIN_DOB <= d <= date.today() else None
    text = str(value).strip()
    if not text:
        return None
    if _ISO_DATETIME.match(text):            # 1990-04-03T00:00:00 or 1990-04-03 00:00:00+05:30
        text = text[:10]
    d = None
    m = _NUMERIC.match(text)
    if m:
        p1, p2, p3 = m.groups()
        try:
            if len(p1) == 4:                      # yyyy-mm-dd
                d = date(int(p1), int(p2), int(p3))
            else:
                year = int(p3) + (1900 if len(p3) == 2 and int(p3) > 25 else 2000 if len(p3) == 2 else 0)
                day, month = (int(p1), int(p2)) if dayfirst else (int(p2), int(p1))
                if month > 12 and day <= 12:      # the source hint was wrong for this value
                    day, month = month, day
                d = date(year, month, day)
        except ValueError:
            d = None
    else:
        for fmt in _TEXT_FORMATS:
            try:
                d = datetime.strptime(text.title() if "%b" in fmt or "%B" in fmt else text, fmt).date()
                break
            except ValueError:
                continue
    if d is None or not (MIN_DOB <= d <= date.today()):
        return None
    return d


def is_ambiguous(d: date | None) -> bool:
    """True when swapping day and month gives another valid, different date (e.g. 03/04)."""
    return d is not None and d.day <= 12 and d.month <= 12 and d.day != d.month


def swapped(d: date) -> date:
    return date(d.year, d.day, d.month)


def parse_dates(values: pd.Series) -> pd.Series:
    """Parse a whole column with a per-source day-first guess."""
    dayfirst = infer_dayfirst(values)
    cache: dict = {}
    out = []
    for v in values:
        key = v if isinstance(v, str) else repr(v)
        if key not in cache:
            cache[key] = parse_date(v, dayfirst)
        out.append(cache[key])
    return pd.Series(out, index=values.index, dtype="object")
