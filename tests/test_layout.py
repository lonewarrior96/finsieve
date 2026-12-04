from finsieve.layout import group_page, render_for_prompt
from finsieve.ocr.base import OcrPage, OcrSpan


def test_groups_spans_into_rows_with_ids(statement_page: OcrPage) -> None:
    lines = group_page(statement_page)
    assert lines[0].id == "p1-l1"
    assert lines[0].text == "Harbourline Savings Bank"
    by_text = {ln.text: ln for ln in lines}
    assert "Account number: | 0012 3456 7890" in by_text
    for ln in lines:
        assert ln.bbox is not None
        x0, y0, x1, y1 = ln.bbox
        assert 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1


def test_pads_empty_columns_under_header(statement_page: OcrPage) -> None:
    lines = group_page(statement_page)
    salary = next(ln for ln in lines if "Salary" in ln.text)
    rent = next(ln for ln in lines if "Rent" in ln.text)
    # credit-only row: empty debit slot before the amount
    assert salary.prompt_text.split(" | ")[2:] == ["", "3,200.00", "5,700.00"]
    # debit-only row: empty credit slot after the amount
    assert rent.prompt_text.split(" | ")[2:] == ["1,450.00", "", "4,250.00"]
    # the source text is never changed
    assert rent.text == "04/03/2026 | Rent transfer | 1,450.00 | 4,250.00"


def test_unboxed_spans_and_rendering() -> None:
    page = OcrPage(page=2, width=100, height=100, spans=[OcrSpan("Total | 5.00")])
    lines = group_page(page)
    assert lines[0].id == "p2-l1" and lines[0].bbox is None
    assert render_for_prompt(lines) == "=== page 2 ===\n[p2-l1] Total | 5.00"


def test_close_spans_merge_into_one_cell() -> None:
    page = OcrPage(
        page=1,
        width=1000,
        height=1000,
        spans=[OcrSpan("Opening", (10, 10, 60, 20)), OcrSpan("balance", (64, 11, 120, 21))],
    )
    assert group_page(page)[0].text == "Opening balance"
