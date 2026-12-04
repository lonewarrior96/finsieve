"""Small, predictable parsers for amounts, dates and currency codes.

They never guess silently: when input is unreadable they return ``None`` and the caller keeps
the raw text and adds a warning.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation

_MONTHS = {
    m: i + 1
    for i, names in enumerate(
        [
            ("jan", "january"),
            ("feb", "february"),
            ("mar", "march"),
            ("apr", "april"),
            ("may",),
            ("jun", "june"),
            ("jul", "july"),
            ("aug", "august"),
            ("sep", "sept", "september"),
            ("oct", "october"),
            ("nov", "november"),
            ("dec", "december"),
        ]
    )
    for m in names
}

_CURRENCY_SYMBOLS = {"€": "EUR", "£": "GBP", "₹": "INR"}


def parse_amount(value: object) -> Decimal | None:
    """Parse ``1,234.50``, ``1.234,50``, ``(12.00)``, ``-5``, ``USD 9.99`` and similar.

    Parentheses, a leading/trailing minus or a trailing ``DR`` make the number negative.
    Returns ``None`` when there is no readable number.
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        return Decimal(repr(value))
    s = str(value).strip()
    if not s:
        return None
    negative = False
    upper = s.upper()
    if upper.endswith("DR"):
        negative, s = True, s[:-2]
    elif upper.endswith("CR"):
        s = s[:-2]
    s = s.strip()
    if s.startswith("(") and s.endswith(")"):
        negative, s = True, s[1:-1]
    s = re.sub(r"[^\d,.\-]", "", s)
    if s.endswith("-"):
        negative, s = True, s[:-1]
    if s.startswith("-"):
        negative, s = True, s[1:]
    if not re.search(r"\d", s) or "-" in s:
        return None
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):  # 1.234,50
            s = s.replace(".", "").replace(",", ".")
        else:  # 1,234.50 or 1,23,456.78
            s = s.replace(",", "")
    elif "," in s:
        head, _, tail = s.rpartition(",")
        if s.count(",") == 1 and len(tail) in (1, 2):  # 12,5 / 12,50
            s = f"{head}.{tail}"
        else:
            s = s.replace(",", "")
    elif s.count(".") > 1:  # 1.234.567
        s = s.replace(".", "")
    try:
        d = Decimal(s)
    except InvalidOperation:
        return None
    return -d if negative else d


def parse_date(value: object, dayfirst: bool = True) -> date | None:
    """Parse common date forms to a :class:`date`.

    Handles ISO ``2026-03-05``, ``05/03/2026``, ``05-03-26``, ``5 Mar 2026``, ``Mar 5, 2026``.
    For all-numeric dates where both parts are 12 or less, ``dayfirst`` decides.
    """
    if value is None:
        return None
    s = str(value).strip().replace(",", " ")
    if not s:
        return None
    try:
        m = re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", s)
        if m:
            return date(int(m[1]), int(m[2]), int(m[3]))
        m = re.fullmatch(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{2}|\d{4})", s)
        if m:
            a, b, y = int(m[1]), int(m[2]), int(m[3])
            y = y + 2000 if y < 100 else y
            if a > 12 or (dayfirst and b <= 12):
                return date(y, b, a)
            return date(y, a, b)
        m = re.fullmatch(r"(\d{1,2})[\s\-/.]+([A-Za-z]+)\.?[\s\-/.]+(\d{2}|\d{4})", s)
        if m and m[2].lower() in _MONTHS:
            y = int(m[3])
            return date(y + 2000 if y < 100 else y, _MONTHS[m[2].lower()], int(m[1]))
        m = re.fullmatch(r"([A-Za-z]+)\.?\s+(\d{1,2})\s+(\d{4})", s)
        if m and m[1].lower() in _MONTHS:
            return date(int(m[3]), _MONTHS[m[1].lower()], int(m[2]))
    except ValueError:
        return None
    return None


def parse_currency(value: object) -> str | None:
    """Return an ISO 4217-style code (``USD``) or ``None`` if the text is not one."""
    if value is None:
        return None
    s = str(value).strip()
    if s in _CURRENCY_SYMBOLS:
        return _CURRENCY_SYMBOLS[s]
    if re.fullmatch(r"[A-Za-z]{3}", s):
        return s.upper()
    return None


def mask_account(number: object) -> str:
    """Mask an account number for logs: keep only the last 4 characters."""
    s = re.sub(r"\s", "", str(number or ""))
    if len(s) <= 4:
        return "*" * len(s)
    return "*" * (len(s) - 4) + s[-4:]
