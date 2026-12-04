import copy
import json

from finsieve.extract import extract, extract_from_lines
from finsieve.layout import group_page
from finsieve.ocr.base import OcrPage
from tests.conftest import FIXTURES, GOOD_INVOICE, GOOD_STATEMENT, FakeLLM, RecordedOcr


def test_statement_values_sources_and_checks(statement_page: OcrPage) -> None:
    lines = group_page(statement_page)
    llm = FakeLLM(GOOD_STATEMENT)
    res = extract_from_lines(lines, "bank_statement", llm)
    st = res.data
    assert st.account_number.value == "0012 3456 7890"
    assert st.opening_balance.value == "2500.00"
    assert st.opening_balance.raw == "2,500.00"
    assert st.period_start.value == "2026-03-01"
    assert st.currency.value == "USD"
    src = st.closing_balance.source
    assert src is not None and src.page == 1 and src.line_id == "p1-l17"
    assert src.text == "Closing balance | 4,279.69" and src.bbox is not None
    assert len(st.transactions) == 9
    assert st.transactions[0].credit.value == "3200.00"
    assert st.transactions[0].date.source.line_id == "p1-l8"
    assert {c.name: c.status for c in res.checks} == {
        "statement_reconciliation": "pass",
        "running_balance": "pass",
        "row_debit_or_credit": "pass",
    }
    assert res.warnings == []
    # prompt carried numbered lines and the schema
    user = llm.calls[0]["messages"][1]["content"]
    assert "[p1-l8] 02/03/2026" in user
    assert "properties" in llm.calls[0]["schema"]


def test_invoice_extraction(invoice_page: OcrPage) -> None:
    res = extract_from_lines(group_page(invoice_page), "invoice", FakeLLM(GOOD_INVOICE))
    inv = res.data
    assert inv.total.value == "919.80"
    assert inv.invoice_date.value == "2026-04-10"
    assert inv.line_items[1].quantity.value == "3"
    assert all(c.status == "pass" for c in res.checks)


def test_retry_once_on_invalid_json(invoice_page: OcrPage) -> None:
    llm = FakeLLM("{not json", GOOD_INVOICE)
    res = extract_from_lines(group_page(invoice_page), "invoice", llm)
    assert len(llm.calls) == 2
    assert res.data.total.value == "919.80"
    assert [w.code for w in res.warnings] == ["model_retry"]
    # the retry message tells the model what went wrong
    assert "not valid JSON" in llm.calls[1]["messages"][-1]["content"]


def test_falls_back_to_null_after_second_failure(invoice_page: OcrPage) -> None:
    llm = FakeLLM("garbage", '{"line_items": "nope"}')
    res = extract_from_lines(group_page(invoice_page), "invoice", llm)
    assert len(llm.calls) == 2
    assert res.data.total.value is None and res.data.line_items == []
    assert "model_invalid_json" in [w.code for w in res.warnings]
    assert all(c.status == "skipped" for c in res.checks)


def test_failed_check_becomes_warning_and_value_is_kept(statement_page: OcrPage) -> None:
    bad = copy.deepcopy(GOOD_STATEMENT)
    bad["closing_balance"]["value"] = "9,999.00"
    res = extract_from_lines(group_page(statement_page), "bank_statement", FakeLLM(bad))
    assert res.data.closing_balance.value == "9999.00"
    codes = [w.code for w in res.warnings]
    assert "check_failed:statement_reconciliation" in codes


def test_unparseable_and_unsourced_values_warn(invoice_page: OcrPage) -> None:
    bad = copy.deepcopy(GOOD_INVOICE)
    bad["total"] = {"value": "about nine hundred", "line": "p1-l12"}
    bad["seller"] = {"value": "Bluefinch Design Studio", "line": None}
    bad["buyer"] = {"value": "Acme Example Co.", "line": "p9-l99"}
    res = extract_from_lines(group_page(invoice_page), "invoice", FakeLLM(bad))
    assert res.data.total.value is None and res.data.total.raw == "about nine hundred"
    codes = {w.code for w in res.warnings}
    assert {"unparsed_value", "missing_source", "unknown_source_line"} <= codes
    assert res.data.buyer.source is None


def test_negative_debit_is_flagged(statement_page: OcrPage) -> None:
    bad = copy.deepcopy(GOOD_STATEMENT)
    bad["transactions"][1]["debit"] = "-1,450.00"
    res = extract_from_lines(group_page(statement_page), "bank_statement", FakeLLM(bad))
    assert res.data.transactions[1].debit.value == "1450.00"
    assert res.data.transactions[1].debit.raw == "-1,450.00"
    assert "sign_dropped" in [w.code for w in res.warnings]


def test_no_text_skips_model() -> None:
    llm = FakeLLM()
    res = extract_from_lines([], "invoice", llm)
    assert llm.calls == [] and res.warnings[0].code == "no_text"


def test_full_pipeline_on_pdf_with_recorded_ocr() -> None:
    llm = FakeLLM(GOOD_STATEMENT)
    res = extract(
        FIXTURES / "synthetic_statement.pdf",
        "bank_statement",
        RecordedOcr("synthetic_statement.ocr.json"),
        llm,
        dpi=72,
        send_images=True,
    )
    assert res.pages == 1 and res.file == "synthetic_statement.pdf"
    assert res.ocr_backend == "recorded" and res.model == "fake-model"
    assert llm.calls[0]["images"] and isinstance(llm.calls[0]["images"][0], str)
    out = json.loads(res.model_dump_json())
    assert out["schema_version"] == "0.1"
    assert out["data"]["transactions"][0]["balance"]["source"]["page"] == 1
