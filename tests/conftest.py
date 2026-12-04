"""Shared test helpers. The model is always mocked here; no network, no Ollama."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from PIL.Image import Image

from finsieve.ocr.base import OcrPage, OcrSpan

FIXTURES = Path(__file__).parent / "fixtures"


def load_ocr_page(name: str) -> OcrPage:
    """OCR spans recorded from RapidOCR on the synthetic PDFs (see scripts/make_fixtures.py)."""
    d = json.loads((FIXTURES / name).read_text())
    return OcrPage(
        page=d["page"],
        width=d["width"],
        height=d["height"],
        spans=[OcrSpan(text=s["text"], bbox=tuple(s["bbox"])) for s in d["spans"]],
    )


class FakeLLM:
    """Returns queued replies in order and records every call."""

    def __init__(self, *replies: str | dict[str, Any], model: str = "fake-model") -> None:
        self.model = model
        self.replies = [r if isinstance(r, str) else json.dumps(r) for r in replies]
        self.calls: list[dict[str, Any]] = []

    def chat_json(
        self,
        messages: list[dict[str, Any]],
        schema: dict[str, Any],
        images: list[str] | None = None,
    ) -> str:
        self.calls.append({"messages": messages, "schema": schema, "images": images})
        if not self.replies:
            raise AssertionError("FakeLLM ran out of replies")
        return self.replies.pop(0)


class RecordedOcr:
    """OCR backend that returns recorded spans instead of running an engine."""

    name = "recorded"

    def __init__(self, fixture: str) -> None:
        self.fixture = fixture

    def read_page(self, image: Image, page: int) -> OcrPage:
        p = load_ocr_page(self.fixture)
        p.page = page
        return p


@pytest.fixture
def statement_page() -> OcrPage:
    return load_ocr_page("synthetic_statement.ocr.json")


@pytest.fixture
def invoice_page() -> OcrPage:
    return load_ocr_page("synthetic_invoice.ocr.json")


def f(value: Any, line: str | None) -> dict[str, Any]:
    return {"value": value, "line": line}


GOOD_STATEMENT = {
    "account_holder": f("Jordan Q. Example", "p1-l2"),
    "account_number": f("0012 3456 7890", "p1-l3"),
    "bank_name": f("Harbourline Savings Bank", "p1-l1"),
    "period_start": f("01/03/2026", "p1-l4"),
    "period_end": f("31/03/2026", "p1-l4"),
    "opening_balance": f("2,500.00", "p1-l6"),
    "closing_balance": f("4,279.69", "p1-l17"),
    "currency": f("USD", "p1-l5"),
    "transactions": [
        {
            "line": "p1-l8",
            "date": "02/03/2026",
            "description": "Salary - Example Widgets Ltd",
            "debit": None,
            "credit": "3,200.00",
            "balance": "5,700.00",
        },
        {
            "line": "p1-l9",
            "date": "04/03/2026",
            "description": "Rent transfer",
            "debit": "1,450.00",
            "credit": None,
            "balance": "4,250.00",
        },
        {
            "line": "p1-l10",
            "date": "07/03/2026",
            "description": "Grocery store 114",
            "debit": "86.40",
            "credit": None,
            "balance": "4,163.60",
        },
        {
            "line": "p1-l11",
            "date": "11/03/2026",
            "description": "Utility bill - water",
            "debit": "42.15",
            "credit": None,
            "balance": "4,121.45",
        },
        {
            "line": "p1-l12",
            "date": "15/03/2026",
            "description": "Refund - online shop",
            "debit": None,
            "credit": "19.99",
            "balance": "4,141.44",
        },
        {
            "line": "p1-l13",
            "date": "18/03/2026",
            "description": "Card payment - cafe",
            "debit": "6.75",
            "credit": None,
            "balance": "4,134.69",
        },
        {
            "line": "p1-l14",
            "date": "22/03/2026",
            "description": "Transfer from savings",
            "debit": None,
            "credit": "300.00",
            "balance": "4,434.69",
        },
        {
            "line": "p1-l15",
            "date": "27/03/2026",
            "description": "Phone plan",
            "debit": "35.00",
            "credit": None,
            "balance": "4,399.69",
        },
        {
            "line": "p1-l16",
            "date": "30/03/2026",
            "description": "ATM withdrawal",
            "debit": "120.00",
            "credit": None,
            "balance": "4,279.69",
        },
    ],
}

GOOD_INVOICE = {
    "seller": f("Bluefinch Design Studio", "p1-l2"),
    "buyer": f("Acme Example Co.", "p1-l5"),
    "invoice_number": f("INV-2026-0042", "p1-l2"),
    "invoice_date": f("10 Apr 2026", "p1-l3"),
    "due_date": f("10 May 2026", "p1-l4"),
    "currency": f("EUR", "p1-l5"),
    "line_items": [
        {
            "line": "p1-l7",
            "description": "Logo design",
            "quantity": 1,
            "unit_price": "450.00",
            "amount": "450.00",
        },
        {
            "line": "p1-l8",
            "description": "Business cards (box)",
            "quantity": 3,
            "unit_price": "25.50",
            "amount": "76.50",
        },
        {
            "line": "p1-l9",
            "description": "Website banner set",
            "quantity": 2,
            "unit_price": "120.00",
            "amount": "240.00",
        },
    ],
    "subtotal": f("766.50", "p1-l10"),
    "tax": f("153.30", "p1-l11"),
    "total": f("919.80", "p1-l12"),
}
