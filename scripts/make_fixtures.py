"""Generate the SYNTHETIC test PDFs in tests/fixtures/.

Every name, bank, company, address and number here is invented. Run:

    python scripts/make_fixtures.py

Needs reportlab (installed with the ``dev`` extra). Output is deterministic.
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

OUT = Path(__file__).resolve().parent.parent / "tests" / "fixtures"

STATEMENT = {
    "bank_name": "Harbourline Savings Bank",
    "account_holder": "Jordan Q. Example",
    "account_number": "0012 3456 7890",
    "period_start": "2026-03-01",
    "period_end": "2026-03-31",
    "currency": "USD",
    "opening_balance": "2500.00",
    "rows": [
        ("02/03/2026", "Salary - Example Widgets Ltd", None, "3200.00"),
        ("04/03/2026", "Rent transfer", "1450.00", None),
        ("07/03/2026", "Grocery store 114", "86.40", None),
        ("11/03/2026", "Utility bill - water", "42.15", None),
        ("15/03/2026", "Refund - online shop", None, "19.99"),
        ("18/03/2026", "Card payment - cafe", "6.75", None),
        ("22/03/2026", "Transfer from savings", None, "300.00"),
        ("27/03/2026", "Phone plan", "35.00", None),
        ("30/03/2026", "ATM withdrawal", "120.00", None),
    ],
}

INVOICE = {
    "seller": "Bluefinch Design Studio",
    "buyer": "Acme Example Co.",
    "invoice_number": "INV-2026-0042",
    "invoice_date": "2026-04-10",
    "due_date": "2026-05-10",
    "currency": "EUR",
    "items": [
        ("Logo design", "1", "450.00"),
        ("Business cards (box)", "3", "25.50"),
        ("Website banner set", "2", "120.00"),
    ],
    "tax_rate": Decimal("0.20"),
}


def _money(d: Decimal) -> str:
    return f"{d:,.2f}"


def make_statement(path: Path) -> dict[str, object]:
    s = STATEMENT
    c = canvas.Canvas(str(path), pagesize=A4, invariant=1)
    c.setTitle("Synthetic statement (test fixture)")
    _, h = A4
    y = h - 60
    c.setFont("Helvetica-Bold", 16)
    c.drawString(50, y, str(s["bank_name"]))
    c.setFont("Helvetica", 10)
    y -= 30
    for label, val in [
        ("Account holder:", s["account_holder"]),
        ("Account number:", s["account_number"]),
        ("Statement period:", "01/03/2026 to 31/03/2026"),
        ("Currency:", s["currency"]),
    ]:
        c.drawString(50, y, str(label))
        c.drawString(160, y, str(val))
        y -= 16
    y -= 10
    bal = Decimal(str(s["opening_balance"]))
    c.drawString(50, y, "Opening balance")
    c.drawRightString(540, y, _money(bal))
    y -= 26
    c.setFont("Helvetica-Bold", 10)
    for x, t in [(50, "Date"), (130, "Description")]:
        c.drawString(x, y, t)
    for x, t in [(380, "Debit"), (460, "Credit"), (540, "Balance")]:
        c.drawRightString(x, y, t)
    c.setFont("Helvetica", 10)
    y -= 18
    rows_out = []
    credits = debits = Decimal(0)
    for date, desc, debit, credit in s["rows"]:  # type: ignore[attr-defined]
        if debit:
            bal -= Decimal(debit)
            debits += Decimal(debit)
        if credit:
            bal += Decimal(credit)
            credits += Decimal(credit)
        c.drawString(50, y, date)
        c.drawString(130, y, desc)
        if debit:
            c.drawRightString(380, y, _money(Decimal(debit)))
        if credit:
            c.drawRightString(460, y, _money(Decimal(credit)))
        c.drawRightString(540, y, _money(bal))
        rows_out.append(
            {
                "date": date,
                "description": desc,
                "debit": debit,
                "credit": credit,
                "balance": f"{bal:.2f}",
            }
        )
        y -= 18
    y -= 10
    c.drawString(50, y, "Closing balance")
    c.drawRightString(540, y, _money(bal))
    c.setFont("Helvetica-Oblique", 7)
    c.drawString(50, 40, "SYNTHETIC TEST DOCUMENT - all names and numbers are invented.")
    c.save()
    return {
        **{k: v for k, v in s.items() if k != "rows"},
        "closing_balance": f"{bal:.2f}",
        "transactions": rows_out,
    }


def make_invoice(path: Path) -> dict[str, object]:
    inv = INVOICE
    c = canvas.Canvas(str(path), pagesize=A4, invariant=1)
    c.setTitle("Synthetic invoice (test fixture)")
    _, h = A4
    y = h - 60
    c.setFont("Helvetica-Bold", 18)
    c.drawString(50, y, "INVOICE")
    c.setFont("Helvetica", 10)
    c.drawString(50, y - 24, f"From: {inv['seller']}")
    c.drawString(50, y - 40, "12 Imaginary Lane, Faketown")
    c.drawString(330, y - 24, f"Invoice no: {inv['invoice_number']}")
    c.drawString(330, y - 40, "Invoice date: 10 Apr 2026")
    c.drawString(330, y - 56, "Due date: 10 May 2026")
    c.drawString(50, y - 80, f"Bill to: {inv['buyer']}")
    c.drawString(330, y - 80, f"Currency: {inv['currency']}")
    y -= 120
    c.setFont("Helvetica-Bold", 10)
    c.drawString(50, y, "Description")
    for x, t in [(340, "Qty"), (440, "Unit price"), (540, "Amount")]:
        c.drawRightString(x, y, t)
    c.setFont("Helvetica", 10)
    y -= 18
    subtotal = Decimal(0)
    items_out = []
    for desc, qty, unit in inv["items"]:  # type: ignore[attr-defined]
        amount = Decimal(qty) * Decimal(unit)
        subtotal += amount
        c.drawString(50, y, desc)
        c.drawRightString(340, y, qty)
        c.drawRightString(440, y, _money(Decimal(unit)))
        c.drawRightString(540, y, _money(amount))
        items_out.append(
            {"description": desc, "quantity": qty, "unit_price": unit, "amount": f"{amount:.2f}"}
        )
        y -= 18
    tax = (subtotal * inv["tax_rate"]).quantize(Decimal("0.01"))  # type: ignore[operator]
    total = subtotal + tax
    y -= 10
    for label, val in [("Subtotal", subtotal), ("Tax (20%)", tax), ("Total due", total)]:
        c.drawString(380, y, label)
        c.drawRightString(540, y, _money(val))
        y -= 18
    c.setFont("Helvetica-Oblique", 7)
    c.drawString(50, 40, "SYNTHETIC TEST DOCUMENT - all names and numbers are invented.")
    c.save()
    return {
        **{k: v for k, v in inv.items() if k not in ("items", "tax_rate")},
        "line_items": items_out,
        "subtotal": f"{subtotal:.2f}",
        "tax": f"{tax:.2f}",
        "total": f"{total:.2f}",
    }


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    truth = {
        "synthetic_statement.pdf": make_statement(OUT / "synthetic_statement.pdf"),
        "synthetic_invoice.pdf": make_invoice(OUT / "synthetic_invoice.pdf"),
    }
    (OUT / "expected.json").write_text(json.dumps(truth, indent=2) + "\n")
    print(f"wrote fixtures to {OUT}")


if __name__ == "__main__":
    main()
