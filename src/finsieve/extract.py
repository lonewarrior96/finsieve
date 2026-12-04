"""Pipeline: pages -> OCR -> numbered lines -> local model -> validate -> normalise -> checks."""

from __future__ import annotations

import base64
import io
import json
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from finsieve.checks import check_invoice, check_statement
from finsieve.documents import load_pages
from finsieve.layout import Line, group_pages, render_for_prompt
from finsieve.llm import ChatModel
from finsieve.ocr.base import OcrBackend
from finsieve.parsing import mask_account, parse_amount, parse_currency, parse_date
from finsieve.schema import (
    RAW_MODELS,
    BankStatement,
    CheckResult,
    DocType,
    ExtractionResult,
    Field,
    Invoice,
    LineItem,
    RawField,
    RawInvoice,
    RawStatement,
    ResultWarning,
    Scalar,
    Source,
    Transaction,
    model_schema,
)

log = logging.getLogger("finsieve")

_INSTRUCTIONS: dict[DocType, str] = {
    "bank_statement": (
        "The document is a bank account statement. Extract: account_holder, account_number, "
        "bank_name, period_start, period_end, opening_balance, closing_balance, currency "
        "(3-letter code if shown), and every transaction row in order with date, description, "
        "debit (money out), credit (money in) and balance. Put each amount in the column it "
        "appears under; leave the other column null."
    ),
    "invoice": (
        "The document is an invoice or bill. Extract: seller, buyer, invoice_number, "
        "invoice_date, due_date, currency (3-letter code if shown), every line item with "
        "description, quantity, unit_price and amount, then subtotal, tax (total tax) and total."
    ),
}

_SYSTEM = (
    "You read OCR text from financial documents and return JSON that matches the given schema. "
    "Each OCR line starts with an id in square brackets, like [p1-l7]. "
    "For every value, set `line` to the id of the line you read it from. "
    "Copy values exactly as printed; do not compute, correct or invent anything. "
    "If a value is not present, use null. Return only JSON."
)

AMOUNT_FIELDS = {
    "opening_balance",
    "closing_balance",
    "debit",
    "credit",
    "balance",
    "quantity",
    "unit_price",
    "amount",
    "subtotal",
    "tax",
    "total",
}
DATE_FIELDS = {"period_start", "period_end", "date", "invoice_date", "due_date"}


def build_messages(doc_type: DocType, lines: list[Line]) -> list[dict[str, Any]]:
    return [
        {"role": "system", "content": _SYSTEM},
        {
            "role": "user",
            "content": f"{_INSTRUCTIONS[doc_type]}\n\nOCR text:\n{render_for_prompt(lines)}",
        },
    ]


def ask_model(
    llm: ChatModel,
    doc_type: DocType,
    lines: list[Line],
    images: list[str] | None = None,
) -> tuple[RawStatement | RawInvoice | None, list[ResultWarning]]:
    """Ask once, retry once with the validation error, else give up and return ``None``."""
    raw_cls = RAW_MODELS[doc_type]
    schema = model_schema(doc_type)
    messages = build_messages(doc_type, lines)
    warnings: list[ResultWarning] = []
    for attempt in (1, 2):
        reply = llm.chat_json(messages, schema, images=images)
        try:
            parsed = raw_cls.model_validate(json.loads(reply))
            assert isinstance(parsed, RawStatement | RawInvoice)
            if attempt == 2:
                warnings.append(
                    ResultWarning(code="model_retry", message="first model answer was invalid")
                )
            return parsed, warnings
        except (json.JSONDecodeError, ValidationError) as exc:
            error = str(exc).splitlines()[0][:300]
            log.info("model answer %d invalid: %s", attempt, error)
            messages = [
                *messages,
                {"role": "assistant", "content": reply[:4000]},
                {
                    "role": "user",
                    "content": f"That was not valid JSON for the schema ({error}). "
                    "Answer again with only valid JSON.",
                },
            ]
    warnings.append(
        ResultWarning(
            code="model_invalid_json",
            message="the model gave invalid JSON twice; all fields are null",
        )
    )
    return None, warnings


class _Normaliser:
    def __init__(self, lines: list[Line], dayfirst: bool) -> None:
        self.by_id = {ln.id: ln for ln in lines}
        self.dayfirst = dayfirst
        self.warnings: list[ResultWarning] = []
        self.unsourced: list[str] = []
        self.unknown_lines: list[str] = []

    def source(self, line_id: str | None, path: str) -> Source | None:
        if line_id is None:
            self.unsourced.append(path)
            return None
        ln = self.by_id.get(line_id.strip().strip("[]"))
        if ln is None:
            self.unknown_lines.append(path)
            return None
        return Source(page=ln.page, bbox=ln.bbox, text=ln.text, line_id=ln.id)

    def field(self, name: str, value: Scalar, line_id: str | None, path: str) -> Field:
        if value is None or (isinstance(value, str) and not value.strip()):
            return Field()
        raw = str(value).strip()
        src = self.source(line_id, path)
        norm: str | None = raw
        if name in AMOUNT_FIELDS:
            d = parse_amount(value)
            if d is None:
                norm = None
            else:
                if name in ("debit", "credit") and d < 0:
                    self.warn("sign_dropped", f"{path}: negative {name} stored as positive", path)
                    d = -d
                norm = format(d, "f")
        elif name in DATE_FIELDS:
            dt = parse_date(value, dayfirst=self.dayfirst)
            norm = dt.isoformat() if dt else None
        elif name == "currency":
            norm = parse_currency(value)
        if norm is None:
            self.warn("unparsed_value", f"{path}: could not read {raw!r} as {name}", path)
        return Field(value=norm, raw=raw, source=src)

    def warn(self, code: str, message: str, path: str) -> None:
        self.warnings.append(ResultWarning(code=code, message=message, details={"field": path}))

    def from_raw_field(self, name: str, rf: RawField) -> Field:
        return self.field(name, rf.value, rf.line, name)

    def finish(self) -> list[ResultWarning]:
        out = list(self.warnings)
        if self.unsourced:
            out.append(
                ResultWarning(
                    code="missing_source",
                    message="the model did not cite a source line for some values",
                    details={"fields": self.unsourced},
                )
            )
        if self.unknown_lines:
            out.append(
                ResultWarning(
                    code="unknown_source_line",
                    message="the model cited line ids that do not exist",
                    details={"fields": self.unknown_lines},
                )
            )
        return out


def normalise(
    raw: RawStatement | RawInvoice | None,
    doc_type: DocType,
    lines: list[Line],
    dayfirst: bool = True,
) -> tuple[BankStatement | Invoice, list[ResultWarning]]:
    n = _Normaliser(lines, dayfirst)
    if doc_type == "bank_statement":
        st = BankStatement()
        if isinstance(raw, RawStatement):
            for name in BankStatement.model_fields:
                if name != "transactions":
                    setattr(st, name, n.from_raw_field(name, getattr(raw, name)))
            for i, t in enumerate(raw.transactions):
                st.transactions.append(
                    Transaction(
                        **{
                            k: n.field(k, getattr(t, k), t.line, f"transactions[{i}].{k}")
                            for k in Transaction.model_fields
                        }
                    )
                )
        return st, n.finish()
    inv = Invoice()
    if isinstance(raw, RawInvoice):
        for name in Invoice.model_fields:
            if name != "line_items":
                setattr(inv, name, n.from_raw_field(name, getattr(raw, name)))
        for i, li in enumerate(raw.line_items):
            inv.line_items.append(
                LineItem(
                    **{
                        k: n.field(k, getattr(li, k), li.line, f"line_items[{i}].{k}")
                        for k in LineItem.model_fields
                    }
                )
            )
    return inv, n.finish()


def run_checks(data: BankStatement | Invoice) -> tuple[list[CheckResult], list[ResultWarning]]:
    checks = check_statement(data) if isinstance(data, BankStatement) else check_invoice(data)
    warnings = [
        ResultWarning(code=f"check_failed:{c.name}", message=c.message, details=c.details)
        for c in checks
        if c.status == "fail"
    ]
    return checks, warnings


def extract_from_lines(
    lines: list[Line],
    doc_type: DocType,
    llm: ChatModel,
    *,
    file: str = "",
    pages: int = 0,
    ocr_backend: str = "",
    images: list[str] | None = None,
    dayfirst: bool = True,
) -> ExtractionResult:
    """Everything after OCR. Useful when you already have text lines."""
    warnings: list[ResultWarning] = []
    if not lines:
        warnings.append(ResultWarning(code="no_text", message="OCR found no text"))
    raw, w = ask_model(llm, doc_type, lines, images=images) if lines else (None, [])
    warnings += w
    data, w = normalise(raw, doc_type, lines, dayfirst=dayfirst)
    warnings += w
    checks, w = run_checks(data)
    warnings += w
    if isinstance(data, BankStatement) and data.account_number.value:
        log.info("account number %s", mask_account(data.account_number.value))
    return ExtractionResult(
        document_type=doc_type,
        file=file,
        pages=pages,
        ocr_backend=ocr_backend,
        model=llm.model,
        data=data,
        checks=checks,
        warnings=warnings,
    )


def _png_b64(img: Any) -> str:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def extract(
    path: str | Path,
    doc_type: DocType,
    ocr: OcrBackend,
    llm: ChatModel,
    *,
    dpi: int = 200,
    max_pages: int | None = 20,
    send_images: bool = False,
    dayfirst: bool = True,
    extra_warnings: list[ResultWarning] | None = None,
    progress: Callable[[str], None] | None = None,
) -> ExtractionResult:
    """Extract one document. ``send_images`` also gives the page images to a vision model."""
    images = load_pages(path, dpi=dpi, max_pages=max_pages)
    ocr_pages = []
    for i, img in enumerate(images, start=1):
        if progress:
            progress(f"OCR page {i}/{len(images)}")
        ocr_pages.append(ocr.read_page(img, i))
    lines = group_pages(ocr_pages)
    if progress:
        progress(f"asking {llm.model} ({len(lines)} lines)")
    result = extract_from_lines(
        lines,
        doc_type,
        llm,
        file=Path(path).name,
        pages=len(images),
        ocr_backend=ocr.name,
        images=[_png_b64(im) for im in images] if send_images else None,
        dayfirst=dayfirst,
    )
    if extra_warnings:
        result.warnings = [*extra_warnings, *result.warnings]
    return result
