from finsieve.checks import check_invoice, check_statement
from finsieve.schema import BankStatement, Field, Invoice, LineItem, Transaction


def F(v: str | None) -> Field:
    return Field(value=v)


def stmt(opening: str | None, closing: str | None, rows: list[tuple]) -> BankStatement:
    return BankStatement(
        opening_balance=F(opening),
        closing_balance=F(closing),
        transactions=[Transaction(debit=F(d), credit=F(c), balance=F(b)) for d, c, b in rows],
    )


def by_name(results: list) -> dict:
    return {r.name: r for r in results}


def test_statement_all_pass() -> None:
    r = by_name(
        check_statement(
            stmt("100.00", "130.00", [(None, "50.00", "150.00"), ("20.00", None, "130.00")])
        )
    )
    assert r["statement_reconciliation"].status == "pass"
    assert r["running_balance"].status == "pass"
    assert r["row_debit_or_credit"].status == "pass"


def test_statement_reconciliation_fails_and_reports_difference() -> None:
    r = by_name(check_statement(stmt("100.00", "999.00", [(None, "50.00", None)])))
    rec = r["statement_reconciliation"]
    assert rec.status == "fail"
    assert rec.details["expected_closing"] == "150.00"
    assert rec.details["difference"] == "849.00"


def test_running_balance_flags_bad_row_only() -> None:
    rows = [(None, "50.00", "150.00"), ("20.00", None, "140.00"), ("10.00", None, "130.00")]
    r = by_name(check_statement(stmt("100.00", "130.00", rows)))
    assert r["running_balance"].status == "fail"
    assert [b["row"] for b in r["running_balance"].details["rows"]] == [1]


def test_running_balance_carries_over_rows_without_balance() -> None:
    rows = [(None, "50.00", None), ("20.00", None, "130.00")]
    assert (
        by_name(check_statement(stmt("100.00", "130.00", rows)))["running_balance"].status == "pass"
    )


def test_tolerance_one_cent() -> None:
    r = by_name(check_statement(stmt("100.00", "150.01", [(None, "50.00", "150.00")])))
    assert r["statement_reconciliation"].status == "pass"


def test_statement_skips_when_missing() -> None:
    r = by_name(check_statement(BankStatement()))
    assert r["statement_reconciliation"].status == "skipped"
    assert r["running_balance"].status == "skipped"
    assert "row_debit_or_credit" not in r


def test_row_with_both_debit_and_credit() -> None:
    r = by_name(check_statement(stmt("0", "0", [("1.00", "1.00", "0")])))
    assert r["row_debit_or_credit"].status == "fail"


def inv(items: list[tuple], subtotal: str | None, tax: str | None, total: str | None) -> Invoice:
    return Invoice(
        line_items=[LineItem(quantity=F(q), unit_price=F(p), amount=F(a)) for q, p, a in items],
        subtotal=F(subtotal),
        tax=F(tax),
        total=F(total),
    )


def test_invoice_all_pass() -> None:
    r = by_name(
        check_invoice(
            inv([("2", "10.00", "20.00"), ("1", "5.50", "5.50")], "25.50", "2.55", "28.05")
        )
    )
    assert {k: v.status for k, v in r.items()} == {
        "line_items_sum": "pass",
        "invoice_total": "pass",
        "line_item_arithmetic": "pass",
    }


def test_invoice_failures_are_reported_not_fixed() -> None:
    invoice = inv([("2", "10.00", "21.00")], "20.00", "2.00", "25.00")
    r = by_name(check_invoice(invoice))
    assert r["line_items_sum"].status == "fail"
    assert r["invoice_total"].status == "fail"
    assert r["line_item_arithmetic"].status == "fail"
    assert invoice.total.value == "25.00"  # untouched


def test_invoice_without_tax_line() -> None:
    r = by_name(check_invoice(inv([(None, None, "20.00")], "20.00", None, "20.00")))
    assert r["invoice_total"].status == "pass"
    assert r["line_item_arithmetic"].status == "skipped"


def test_invoice_skips_without_subtotal() -> None:
    r = by_name(check_invoice(inv([], None, None, "5")))
    assert r["line_items_sum"].status == "skipped"
    assert r["invoice_total"].status == "skipped"
