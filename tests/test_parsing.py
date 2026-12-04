from datetime import date
from decimal import Decimal

import pytest

from finsieve.parsing import mask_account, parse_amount, parse_currency, parse_date


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1,234.50", "1234.50"),
        ("1.234,50", "1234.50"),
        ("1,23,456.78", "123456.78"),
        ("12,5", "12.5"),
        ("1,234", "1234"),
        ("1.234.567", "1234567"),
        ("(12.00)", "-12.00"),
        ("-5", "-5"),
        ("5-", "-5"),
        ("USD 9.99", "9.99"),
        ("€ 10,00", "10.00"),
        ("100.00 DR", "-100.00"),
        ("100.00 CR", "100.00"),
        (42, "42"),
        (19.99, "19.99"),
    ],
)
def test_parse_amount(raw: object, expected: str) -> None:
    assert parse_amount(raw) == Decimal(expected)


@pytest.mark.parametrize("raw", [None, "", "n/a", "--", True, "2026-01-02"])
def test_parse_amount_unreadable(raw: object) -> None:
    assert parse_amount(raw) is None


@pytest.mark.parametrize(
    ("raw", "dayfirst", "expected"),
    [
        ("2026-03-05", True, date(2026, 3, 5)),
        ("05/03/2026", True, date(2026, 3, 5)),
        ("05/03/2026", False, date(2026, 5, 3)),
        ("25/03/2026", False, date(2026, 3, 25)),  # 25 cannot be a month
        ("03/25/2026", True, date(2026, 3, 25)),
        ("05-03-26", True, date(2026, 3, 5)),
        ("5 Mar 2026", True, date(2026, 3, 5)),
        ("10 April 2026", True, date(2026, 4, 10)),
        ("Mar 5, 2026", True, date(2026, 3, 5)),
        ("05.03.2026", True, date(2026, 3, 5)),
    ],
)
def test_parse_date(raw: str, dayfirst: bool, expected: date) -> None:
    assert parse_date(raw, dayfirst=dayfirst) == expected


@pytest.mark.parametrize("raw", [None, "", "yesterday", "31/02/2026", "13/13/2026", "5 Foo 2026"])
def test_parse_date_unreadable(raw: object) -> None:
    assert parse_date(raw) is None


def test_parse_currency() -> None:
    assert parse_currency("usd") == "USD"
    assert parse_currency("€") == "EUR"
    assert parse_currency("$") is None  # ambiguous symbol: not guessed
    assert parse_currency("dollars") is None
    assert parse_currency(None) is None


def test_mask_account() -> None:
    assert mask_account("0012 3456 7890") == "********7890"
    assert mask_account("123") == "***"
    assert mask_account(None) == ""
