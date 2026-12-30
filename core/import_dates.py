"""Canonical parsing rules for report dates in imported documents."""
from __future__ import annotations

import re
from datetime import date, datetime


_ISO_LIKE = re.compile(r"(?<!\d)(20\d{2})[-/.](\d{1,2})[-/.](\d{1,2})(?!\d)")
_DAY_MONTH_NAME = re.compile(r"(?<!\d)(\d{1,2})[-\s]([A-Za-z]{3,9})[-\s](20\d{2})(?!\d)")
_NUMERIC = re.compile(r"(?<!\d)(\d{1,2})[-/.](\d{1,2})[-/.](20\d{2})(?!\d)")
_MONTHS = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
           "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12}


def parse_report_date(value) -> str | None:
    """Return ISO YYYY-MM-DD only when the document expresses one valid date.

    ISO-like year-first and day-month-name forms are unambiguous. Numeric
    day/month forms are accepted only when one component exceeds 12; the
    ambiguous ``01/02/YYYY`` form remains unknown rather than being guessed.
    """
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = str(value).strip()
    if not text:
        return None

    match = _ISO_LIKE.search(text)
    if match:
        try:
            return date(int(match.group(1)), int(match.group(2)), int(match.group(3))).isoformat()
        except ValueError:  # silent-ok: invalid calendar dates are not valid report-date evidence
            return None

    match = _DAY_MONTH_NAME.search(text)
    if match:
        month = _MONTHS.get(match.group(2)[:3].lower())
        if month:
            try:
                return date(int(match.group(3)), month, int(match.group(1))).isoformat()
            except ValueError:  # silent-ok: invalid calendar dates are not valid report-date evidence
                return None

    match = _NUMERIC.search(text)
    if not match:
        return None
    first, second, year = int(match.group(1)), int(match.group(2)), int(match.group(3))
    if first > 12 and 1 <= second <= 12:
        day, month = first, second
    elif second > 12 and 1 <= first <= 12:
        day, month = second, first
    else:
        return None
    try:
        return date(year, month, day).isoformat()
    except ValueError:  # silent-ok: invalid calendar dates are not valid report-date evidence
        return None
