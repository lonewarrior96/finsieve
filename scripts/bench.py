"""Synthetic benchmark: generate varied fake statements and invoices, then score finsieve on them.

    python scripts/bench.py make --out bench/synthetic --n 10 --seed 7
    python scripts/bench.py run --data bench/synthetic --model qwen3.5:4b --out bench/results.json

``make`` needs reportlab (``pip install -e '.[dev]'``). ``run`` needs a local Ollama with the
model pulled. Every name, bank, company and number is invented by a seeded random generator, so
the same seed always gives the same documents.

The score is field accuracy against the generator's ground truth. It says how finsieve does on
clean, digitally generated synthetic PDFs. It is NOT a measure of accuracy on real documents,
which are messier (scans, stamps, odd layouts) and will score lower.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from finsieve.parsing import parse_amount, parse_date

FOOTER = "SYNTHETIC TEST DOCUMENT - all names and numbers are invented."

# Deliberately made-up words, so generated names do not belong to a real institution.
_BANK_WORDS = ["Quillfern", "Pebblewick", "Tidewick", "Brackenholt", "Fernwhistle", "Thistlecombe"]
_BANK_KINDS = ["Savings Bank", "Mutual Bank", "Credit Union", "Bank"]
_FIRST = ["Jordan", "Avery", "Robin", "Sam", "Noor", "Kiran", "Mika", "Tess", "Ravi", "Lena"]
_LAST = ["Example", "Sample", "Placeholder", "Testwell", "Mockford", "Dummett"]
_COMPANY_A = ["Bluefinch", "Copperkite", "Paperwren", "Lumenoak", "Saltmarsh", "Quietfox"]
_COMPANY_B = ["Design Studio", "Supplies Ltd", "Consulting", "Print Works", "Labs", "Trading Co."]
_DEBITS = [
    "Rent transfer",
    "Grocery store",
    "Utility bill - water",
    "Card payment - cafe",
    "Phone plan",
    "ATM withdrawal",
    "Insurance premium",
    "Bookshop",
    "Fuel station",
    "Gym membership",
]
_CREDITS = ["Salary", "Refund - online shop", "Transfer from savings", "Interest", "Cashback"]
_ITEMS = [
    ("Logo design", 150, 900),
    ("Business cards (box)", 10, 60),
    ("Website banner set", 50, 300),
    ("Consulting hour", 40, 200),
    ("Printer paper (ream)", 3, 12),
    ("Delivery", 5, 40),
    ("Software licence (month)", 10, 99),
    ("Workshop seat", 80, 400),
]
_CURRENCIES = ["USD", "EUR", "GBP", "INR", "SGD"]
_DATE_STYLES = ["dmy_slash", "iso", "d_mon_y"]
_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def fmt_date(d: date, style: str) -> str:
    if style == "iso":
        return d.isoformat()
    if style == "d_mon_y":
        return f"{d.day:02d} {_MONTHS[d.month - 1]} {d.year}"
    return f"{d.day:02d}/{d.month:02d}/{d.year}"


def fmt_money(d: Decimal) -> str:
    return f"{d:,.2f}"


def _money(rng: random.Random, lo: int, hi: int) -> Decimal:
    return Decimal(rng.randint(lo * 100, hi * 100)) / 100


# ------------------------------------------------------------------------------------------
# Generation
# ------------------------------------------------------------------------------------------


class _Page:
    """A tiny wrapper over a reportlab canvas that starts a new page when space runs out."""

    def __init__(self, path: Path, title: str) -> None:
        from reportlab.lib.pagesizes import A4
        from reportlab.pdfgen import canvas

        self.c = canvas.Canvas(str(path), pagesize=A4, invariant=1)
        self.c.setTitle(title)
        self.height = A4[1]
        self.y = self.height - 60

    def need(self, space: float, on_new_page: Any = None) -> None:
        if self.y - space < 70:
            self.footer()
            self.c.showPage()
            self.y = self.height - 60
            if on_new_page:
                on_new_page()

    def footer(self) -> None:
        self.c.setFont("Helvetica-Oblique", 7)
        self.c.drawString(50, 40, FOOTER)

    def save(self) -> None:
        self.footer()
        self.c.save()


def make_statement(path: Path, rng: random.Random) -> dict[str, Any]:
    currency = rng.choice(_CURRENCIES)
    style = rng.choice(_DATE_STYLES)
    headers = rng.choice(
        [("Debit", "Credit"), ("Withdrawals", "Deposits"), ("Money out", "Money in")]
    )
    start = date(2026, rng.randint(1, 11), 1)
    end = (start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    truth: dict[str, Any] = {
        "bank_name": f"{rng.choice(_BANK_WORDS)} {rng.choice(_BANK_KINDS)}",
        "account_holder": f"{rng.choice(_FIRST)} {rng.choice(_LAST)}",
        "account_number": " ".join(f"{rng.randint(0, 9999):04d}" for _ in range(3)),
        "period_start": start.isoformat(),
        "period_end": end.isoformat(),
        "currency": currency,
        "opening_balance": str(_money(rng, 500, 9000)),
    }
    n_rows = rng.choice([6, 9, 14, 22, 40])  # 40 rows spill onto a second page
    days = sorted(rng.randint(0, (end - start).days) for _ in range(n_rows))

    p = _Page(path, "Synthetic statement (benchmark)")
    c = p.c
    c.setFont("Helvetica-Bold", 16)
    c.drawString(50, p.y, truth["bank_name"])
    c.setFont("Helvetica", 10)
    p.y -= 30
    for label, val in [
        ("Account holder:", truth["account_holder"]),
        ("Account number:", truth["account_number"]),
        ("Statement period:", f"{fmt_date(start, style)} to {fmt_date(end, style)}"),
        ("Currency:", currency),
    ]:
        c.drawString(50, p.y, label)
        c.drawString(160, p.y, val)
        p.y -= 16
    p.y -= 10
    bal = Decimal(truth["opening_balance"])
    c.drawString(50, p.y, "Opening balance")
    c.drawRightString(540, p.y, fmt_money(bal))
    p.y -= 26

    def table_header() -> None:
        c.setFont("Helvetica-Bold", 10)
        c.drawString(50, p.y, "Date")
        c.drawString(130, p.y, "Description")
        for x, t in [(380, headers[0]), (460, headers[1]), (540, "Balance")]:
            c.drawRightString(x, p.y, t)
        c.setFont("Helvetica", 10)
        p.y -= 18

    table_header()
    rows: list[dict[str, Any]] = []
    for day in days:
        p.need(18, table_header)
        d = start + timedelta(days=day)
        is_credit = rng.random() < 0.3 or bal < 100  # keep the balance positive
        amount = _money(rng, 50, 2500) if is_credit else _money(rng, 2, min(900, int(bal) - 10))
        desc = rng.choice(_CREDITS if is_credit else _DEBITS)
        bal = bal + amount if is_credit else bal - amount
        c.drawString(50, p.y, fmt_date(d, style))
        c.drawString(130, p.y, desc)
        c.drawRightString(460 if is_credit else 380, p.y, fmt_money(amount))
        c.drawRightString(540, p.y, fmt_money(bal))
        rows.append(
            {
                "date": d.isoformat(),
                "description": desc,
                "debit": None if is_credit else str(amount),
                "credit": str(amount) if is_credit else None,
                "balance": str(bal),
            }
        )
        p.y -= 18
    p.need(30)
    p.y -= 10
    c.drawString(50, p.y, "Closing balance")
    c.drawRightString(540, p.y, fmt_money(bal))
    p.save()
    truth["closing_balance"] = str(bal)
    truth["transactions"] = rows
    return truth


def make_invoice(path: Path, rng: random.Random) -> dict[str, Any]:
    currency = rng.choice(_CURRENCIES)
    style = rng.choice(_DATE_STYLES)
    issued = date(2026, rng.randint(1, 12), rng.randint(1, 28))
    due = issued + timedelta(days=rng.choice([14, 30, 45]))
    tax_rate = rng.choice([Decimal(0), Decimal(5), Decimal(10), Decimal(18), Decimal(20)])
    truth: dict[str, Any] = {
        "seller": f"{rng.choice(_COMPANY_A)} {rng.choice(_COMPANY_B)}",
        "buyer": f"{rng.choice(_COMPANY_A)} {rng.choice(_COMPANY_B)}",
        "invoice_number": f"INV-{issued.year}-{rng.randint(1, 9999):04d}",
        "invoice_date": issued.isoformat(),
        "due_date": due.isoformat(),
        "currency": currency,
    }
    while truth["buyer"] == truth["seller"]:
        truth["buyer"] = f"{rng.choice(_COMPANY_A)} {rng.choice(_COMPANY_B)}"

    p = _Page(path, "Synthetic invoice (benchmark)")
    c = p.c
    c.setFont("Helvetica-Bold", 18)
    c.drawString(50, p.y, rng.choice(["INVOICE", "TAX INVOICE", "Invoice"]))
    c.setFont("Helvetica", 10)
    y = p.y
    c.drawString(50, y - 24, f"From: {truth['seller']}")
    c.drawString(50, y - 40, "12 Imaginary Lane, Faketown")
    c.drawString(330, y - 24, f"Invoice no: {truth['invoice_number']}")
    c.drawString(330, y - 40, f"Invoice date: {fmt_date(issued, style)}")
    c.drawString(330, y - 56, f"Due date: {fmt_date(due, style)}")
    c.drawString(50, y - 80, f"Bill to: {truth['buyer']}")
    c.drawString(330, y - 80, f"Currency: {currency}")
    p.y -= 120

    c.setFont("Helvetica-Bold", 10)
    c.drawString(50, p.y, "Description")
    for x, t in [(340, "Qty"), (440, "Unit price"), (540, "Amount")]:
        c.drawRightString(x, p.y, t)
    c.setFont("Helvetica", 10)
    p.y -= 18
    subtotal = Decimal(0)
    items: list[dict[str, Any]] = []
    for desc, lo, hi in rng.sample(_ITEMS, rng.randint(1, len(_ITEMS))):
        qty = rng.randint(1, 12)
        unit = _money(rng, lo, hi)
        amount = qty * unit
        subtotal += amount
        c.drawString(50, p.y, desc)
        c.drawRightString(340, p.y, str(qty))
        c.drawRightString(440, p.y, fmt_money(unit))
        c.drawRightString(540, p.y, fmt_money(amount))
        items.append(
            {
                "description": desc,
                "quantity": str(qty),
                "unit_price": str(unit),
                "amount": str(amount),
            }
        )
        p.y -= 18
    tax = (subtotal * tax_rate / 100).quantize(Decimal("0.01"))
    total = subtotal + tax
    p.y -= 10
    for label, val in [("Subtotal", subtotal), (f"Tax ({tax_rate}%)", tax), ("Total due", total)]:
        c.drawString(380, p.y, label)
        c.drawRightString(540, p.y, fmt_money(val))
        p.y -= 18
    p.save()
    truth.update(line_items=items, subtotal=str(subtotal), tax=str(tax), total=str(total))
    return truth


def make_set(out: Path, n: int, seed: int) -> dict[str, dict[str, Any]]:
    """Write ``n`` statements and ``n`` invoices plus ``truth.json``; return the truth."""
    rng = random.Random(seed)
    out.mkdir(parents=True, exist_ok=True)
    truth: dict[str, dict[str, Any]] = {}
    for i in range(n):
        name = f"statement_{i:03d}.pdf"
        truth[name] = {"document_type": "bank_statement", **make_statement(out / name, rng)}
        name = f"invoice_{i:03d}.pdf"
        truth[name] = {"document_type": "invoice", **make_invoice(out / name, rng)}
    (out / "truth.json").write_text(json.dumps(truth, indent=2) + "\n")
    return truth


# ------------------------------------------------------------------------------------------
# Scoring
# ------------------------------------------------------------------------------------------

ROW_KEYS = {"bank_statement": "transactions", "invoice": "line_items"}


def same(expected: str | None, got: str | None) -> bool:
    """Compare a ground-truth value with an extracted, normalised value."""
    if expected is None or got is None:
        return expected is None and got is None
    d = parse_date(expected)
    if d is not None and len(expected) == 10 and expected[4] == "-":
        return d.isoformat() == got
    e_amt, g_amt = parse_amount(expected), parse_amount(got)
    if e_amt is not None and g_amt is not None and expected.replace(".", "").isdigit():
        return e_amt == g_amt
    return " ".join(expected.lower().split()) == " ".join(got.lower().split())


def score(truth: dict[str, Any], data: dict[str, Any]) -> tuple[int, int, list[str]]:
    """Return (right, total, misses) for one document. ``data`` is ``result.data`` as a dict.

    Rows are compared by position, so a dropped or invented row shifts every later row and
    counts all of them as misses. That is strict on purpose: a statement with a missing row is
    wrong. Extra rows each count as one miss.
    """
    rows_key = ROW_KEYS[truth["document_type"]]
    right = total = 0
    misses: list[str] = []
    for key, want in truth.items():
        if key == "document_type":
            continue
        if key == rows_key:
            got_rows = data.get(rows_key, [])
            for i, row in enumerate(want):
                for col, ev in row.items():
                    total += 1
                    gv = got_rows[i][col]["value"] if i < len(got_rows) else None
                    if same(ev, gv):
                        right += 1
                    else:
                        misses.append(f"{rows_key}[{i}].{col}: want {ev!r} got {gv!r}")
            # rows the model invented count as misses too
            for i in range(len(want), len(got_rows)):
                total += 1
                misses.append(f"{rows_key}[{i}]: extra row")
            continue
        total += 1
        gv = data.get(key, {}).get("value")
        if same(want, gv):
            right += 1
        else:
            misses.append(f"{key}: want {want!r} got {gv!r}")
    return right, total, misses


def run(data_dir: Path, model: str, url: str, out: Path | None) -> dict[str, Any]:
    from finsieve import OllamaChat, extract, get_backend

    truth: dict[str, dict[str, Any]] = json.loads((data_dir / "truth.json").read_text())
    ocr = get_backend("rapidocr")
    llm = OllamaChat(model=model, url=url)
    llm.ensure_ready()
    docs = []
    for name, t in truth.items():
        t0 = time.time()
        res = extract(data_dir / name, t["document_type"], ocr, llm)
        right, total, misses = score(t, res.data.model_dump())
        docs.append(
            {
                "file": name,
                "document_type": t["document_type"],
                "right": right,
                "total": total,
                "seconds": round(time.time() - t0, 1),
                "checks": {c.name: c.status for c in res.checks},
                "warnings": [w.code for w in res.warnings],
                "misses": misses,
            }
        )
        print(f"{name}: {right}/{total} fields, {docs[-1]['seconds']}s", file=sys.stderr)
    summary: dict[str, Any] = {"model": model, "ocr": "rapidocr", "documents": len(docs)}
    for doc_type in ("bank_statement", "invoice", None):
        sel = [d for d in docs if doc_type is None or d["document_type"] == doc_type]
        r, t = sum(d["right"] for d in sel), sum(d["total"] for d in sel)
        clean = sum(
            1 for d in sel if all(s != "fail" for s in d["checks"].values()) and not d["misses"]
        )
        summary[doc_type or "all"] = {
            "documents": len(sel),
            "field_accuracy": round(r / t, 4) if t else None,
            "fields": f"{r}/{t}",
            "documents_fully_correct": clean,
            "documents_with_failed_check": sum(
                1 for d in sel if any(s == "fail" for s in d["checks"].values())
            ),
            "mean_seconds": round(sum(d["seconds"] for d in sel) / len(sel), 1) if sel else None,
        }
    report = {"summary": summary, "documents": docs}
    if out:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2) + "\n")
    return report


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    mk = sub.add_parser("make", help="generate the synthetic set")
    mk.add_argument("--out", type=Path, default=Path("bench/synthetic"))
    mk.add_argument("--n", type=int, default=10, help="statements and invoices to make (each)")
    mk.add_argument("--seed", type=int, default=7)
    rn = sub.add_parser("run", help="score finsieve on a generated set")
    rn.add_argument("--data", type=Path, default=Path("bench/synthetic"))
    rn.add_argument("--model", default="qwen3.5:4b")
    rn.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    rn.add_argument("--out", type=Path, default=None, help="write the full report as JSON")
    args = ap.parse_args(argv)
    if args.cmd == "make":
        truth = make_set(args.out, args.n, args.seed)
        print(f"wrote {len(truth)} synthetic documents to {args.out}")
    else:
        from finsieve.llm import LLMError
        from finsieve.ocr import OcrError

        try:
            report = run(args.data, args.model, args.ollama_url, args.out)
        except (LLMError, OcrError, OSError, ValueError) as exc:
            print(f"bench: error: {exc}", file=sys.stderr)
            raise SystemExit(1) from None
        print(json.dumps(report["summary"], indent=2))


if __name__ == "__main__":
    main()
