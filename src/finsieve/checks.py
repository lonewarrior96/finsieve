"""Arithmetic checks. They only report; they never change an extracted value."""

from __future__ import annotations

from decimal import Decimal

from finsieve.schema import BankStatement, CheckResult, Field, Invoice

DEFAULT_TOLERANCE = Decimal("0.01")


def _d(f: Field) -> Decimal | None:
    return Decimal(f.value) if f.value is not None else None


def _s(d: Decimal) -> str:
    return format(d, "f")


def check_statement(st: BankStatement, tol: Decimal = DEFAULT_TOLERANCE) -> list[CheckResult]:
    results: list[CheckResult] = []
    opening, closing = _d(st.opening_balance), _d(st.closing_balance)
    credits = sum((_d(t.credit) or Decimal(0) for t in st.transactions), Decimal(0))
    debits = sum((_d(t.debit) or Decimal(0) for t in st.transactions), Decimal(0))

    # 1. opening + credits - debits = closing
    if opening is None or closing is None or not st.transactions:
        results.append(
            CheckResult(
                name="statement_reconciliation",
                status="skipped",
                message="needs opening balance, closing balance and at least one transaction",
            )
        )
    else:
        expected = opening + credits - debits
        diff = closing - expected
        ok = abs(diff) <= tol
        results.append(
            CheckResult(
                name="statement_reconciliation",
                status="pass" if ok else "fail",
                message=(
                    "opening + credits - debits equals closing"
                    if ok
                    else f"opening + credits - debits = {_s(expected)}, "
                    f"but closing balance is {_s(closing)} (difference {_s(diff)})"
                ),
                details={
                    "opening": _s(opening),
                    "credits": _s(credits),
                    "debits": _s(debits),
                    "expected_closing": _s(expected),
                    "closing": _s(closing),
                    "difference": _s(diff),
                },
            )
        )

    # 2. running balance on each row that shows a balance
    prev = opening
    bad_rows: list[dict[str, str | int]] = []
    checked = 0
    for i, t in enumerate(st.transactions):
        bal = _d(t.balance)
        if prev is not None and bal is not None:
            expected = prev + (_d(t.credit) or Decimal(0)) - (_d(t.debit) or Decimal(0))
            checked += 1
            if abs(bal - expected) > tol:
                bad_rows.append({"row": i, "expected": _s(expected), "found": _s(bal)})
        if bal is not None:
            prev = bal
        elif prev is not None:
            prev = prev + (_d(t.credit) or Decimal(0)) - (_d(t.debit) or Decimal(0))
    if checked == 0:
        results.append(
            CheckResult(
                name="running_balance",
                status="skipped",
                message="no rows with a balance and a known previous balance",
            )
        )
    else:
        results.append(
            CheckResult(
                name="running_balance",
                status="fail" if bad_rows else "pass",
                message=(
                    f"{len(bad_rows)} of {checked} rows do not follow from the previous balance"
                    if bad_rows
                    else f"all {checked} rows follow from the previous balance"
                ),
                details={"rows": bad_rows} if bad_rows else {},
            )
        )

    # 3. each row should be a debit or a credit, not both and not neither
    odd = [
        i
        for i, t in enumerate(st.transactions)
        if (t.debit.value is None) == (t.credit.value is None)
    ]
    if st.transactions:
        results.append(
            CheckResult(
                name="row_debit_or_credit",
                status="fail" if odd else "pass",
                message=(
                    f"{len(odd)} rows have both or neither of debit and credit"
                    if odd
                    else "every row has exactly one of debit or credit"
                ),
                details={"rows": odd} if odd else {},
            )
        )
    return results


def check_invoice(inv: Invoice, tol: Decimal = DEFAULT_TOLERANCE) -> list[CheckResult]:
    results: list[CheckResult] = []
    subtotal, tax, total = _d(inv.subtotal), _d(inv.tax), _d(inv.total)

    # 1. line items sum to subtotal
    amounts = [_d(li.amount) for li in inv.line_items]
    if subtotal is None or not amounts or any(a is None for a in amounts):
        results.append(
            CheckResult(
                name="line_items_sum",
                status="skipped",
                message="needs a subtotal and an amount on every line item",
            )
        )
    else:
        s = sum((a for a in amounts if a is not None), Decimal(0))
        diff = subtotal - s
        ok = abs(diff) <= tol
        results.append(
            CheckResult(
                name="line_items_sum",
                status="pass" if ok else "fail",
                message=(
                    "line items sum to the subtotal"
                    if ok
                    else f"line items sum to {_s(s)}, subtotal is {_s(subtotal)}"
                ),
                details={"line_sum": _s(s), "subtotal": _s(subtotal), "difference": _s(diff)},
            )
        )

    # 2. subtotal + tax = total (a missing tax line counts as zero only if total == subtotal)
    if subtotal is None or total is None:
        results.append(
            CheckResult(
                name="invoice_total", status="skipped", message="needs a subtotal and a total"
            )
        )
    else:
        expected = subtotal + (tax or Decimal(0))
        diff = total - expected
        ok = abs(diff) <= tol
        results.append(
            CheckResult(
                name="invoice_total",
                status="pass" if ok else "fail",
                message=(
                    "subtotal + tax equals total"
                    if ok
                    else f"subtotal + tax = {_s(expected)}, but total is {_s(total)}"
                ),
                details={
                    "subtotal": _s(subtotal),
                    "tax": _s(tax) if tax is not None else None,
                    "expected_total": _s(expected),
                    "total": _s(total),
                    "difference": _s(diff),
                },
            )
        )

    # 3. quantity x unit price = amount, per line where all three are present
    bad: list[dict[str, str | int]] = []
    checked = 0
    for i, li in enumerate(inv.line_items):
        q, p, a = _d(li.quantity), _d(li.unit_price), _d(li.amount)
        if q is None or p is None or a is None:
            continue
        checked += 1
        if abs(q * p - a) > tol:
            bad.append({"row": i, "expected": _s(q * p), "found": _s(a)})
    if checked:
        results.append(
            CheckResult(
                name="line_item_arithmetic",
                status="fail" if bad else "pass",
                message=(
                    f"{len(bad)} of {checked} line items: quantity x unit price != amount"
                    if bad
                    else f"all {checked} line items: quantity x unit price = amount"
                ),
                details={"rows": bad} if bad else {},
            )
        )
    else:
        results.append(
            CheckResult(
                name="line_item_arithmetic",
                status="skipped",
                message="no line item has quantity, unit price and amount",
            )
        )
    return results
