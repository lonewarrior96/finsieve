"""Data models.

Two layers:

* ``Raw*`` models describe what the language model must return. Every scalar is
  ``{"value": ..., "line": "p1-l7"}`` so the model cites the OCR line it read the value from.
  Their JSON schema is sent to Ollama as the response format, and the reply is validated with
  pydantic.
* ``Field``/``BankStatement``/``Invoice``/``ExtractionResult`` are the public result format.
  Every value carries a ``source`` (page, normalised box, text).
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, model_validator
from pydantic import Field as PydField

DocType = Literal["bank_statement", "invoice"]
DOC_TYPES: tuple[DocType, ...] = ("bank_statement", "invoice")
SCHEMA_VERSION = "0.1"

Scalar = str | float | int | None

# --------------------------------------------------------------------------------------------
# What the model returns
# --------------------------------------------------------------------------------------------


class _Raw(BaseModel):
    model_config = ConfigDict(extra="ignore")


class RawField(_Raw):
    value: Scalar = None
    line: str | None = None


class RawTransaction(_Raw):
    line: str | None = None
    date: Scalar = None
    description: Scalar = None
    debit: Scalar = None
    credit: Scalar = None
    balance: Scalar = None


class RawStatement(_Raw):
    account_holder: RawField = PydField(default_factory=RawField)
    account_number: RawField = PydField(default_factory=RawField)
    bank_name: RawField = PydField(default_factory=RawField)
    period_start: RawField = PydField(default_factory=RawField)
    period_end: RawField = PydField(default_factory=RawField)
    opening_balance: RawField = PydField(default_factory=RawField)
    closing_balance: RawField = PydField(default_factory=RawField)
    currency: RawField = PydField(default_factory=RawField)
    transactions: list[RawTransaction] = PydField(default_factory=list)


class RawLineItem(_Raw):
    line: str | None = None
    description: Scalar = None
    quantity: Scalar = None
    unit_price: Scalar = None
    amount: Scalar = None


class RawInvoice(_Raw):
    seller: RawField = PydField(default_factory=RawField)
    buyer: RawField = PydField(default_factory=RawField)
    invoice_number: RawField = PydField(default_factory=RawField)
    invoice_date: RawField = PydField(default_factory=RawField)
    due_date: RawField = PydField(default_factory=RawField)
    currency: RawField = PydField(default_factory=RawField)
    line_items: list[RawLineItem] = PydField(default_factory=list)
    subtotal: RawField = PydField(default_factory=RawField)
    tax: RawField = PydField(default_factory=RawField)
    total: RawField = PydField(default_factory=RawField)


RAW_MODELS: dict[DocType, type[_Raw]] = {"bank_statement": RawStatement, "invoice": RawInvoice}


def _inline_refs(schema: dict[str, Any]) -> dict[str, Any]:
    """Return the schema with ``$ref``s inlined (simpler for grammars) and all keys required."""
    defs = schema.get("$defs", {})

    def walk(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                return walk(defs[node["$ref"].split("/")[-1]])
            out = {k: walk(v) for k, v in node.items() if k not in ("$defs", "title", "default")}
            if isinstance(out.get("properties"), dict):
                # Every key required (values stay nullable): otherwise grammar-constrained
                # models may answer {} and skip the field and its source line.
                out["required"] = list(out["properties"])
            return out
        if isinstance(node, list):
            return [walk(v) for v in node]
        return node

    out: dict[str, Any] = walk(schema)
    return out


def model_schema(doc_type: DocType) -> dict[str, Any]:
    """JSON schema the model's answer must follow, with refs inlined."""
    return _inline_refs(RAW_MODELS[doc_type].model_json_schema())


# --------------------------------------------------------------------------------------------
# Public result format
# --------------------------------------------------------------------------------------------


class Source(BaseModel):
    """Where a value was read. ``bbox`` is (x0, y0, x1, y1) in 0..1 of the page, or null."""

    page: int | None = None
    bbox: tuple[float, float, float, float] | None = None
    text: str | None = None
    line_id: str | None = None


class Field(BaseModel):
    """One extracted value.

    ``value`` is normalised: amounts are decimal strings (``"1234.50"``), dates ISO
    (``"2026-03-05"``), currency a 3-letter code. ``raw`` is what the model returned before
    normalisation. ``value`` is null when the field was not found or could not be normalised.
    """

    value: str | None = None
    raw: str | None = None
    source: Source | None = None


class Transaction(BaseModel):
    date: Field = PydField(default_factory=Field)
    description: Field = PydField(default_factory=Field)
    debit: Field = PydField(default_factory=Field)
    credit: Field = PydField(default_factory=Field)
    balance: Field = PydField(default_factory=Field)


class BankStatement(BaseModel):
    account_holder: Field = PydField(default_factory=Field)
    account_number: Field = PydField(default_factory=Field)
    bank_name: Field = PydField(default_factory=Field)
    period_start: Field = PydField(default_factory=Field)
    period_end: Field = PydField(default_factory=Field)
    opening_balance: Field = PydField(default_factory=Field)
    closing_balance: Field = PydField(default_factory=Field)
    currency: Field = PydField(default_factory=Field)
    transactions: list[Transaction] = PydField(default_factory=list)


class LineItem(BaseModel):
    description: Field = PydField(default_factory=Field)
    quantity: Field = PydField(default_factory=Field)
    unit_price: Field = PydField(default_factory=Field)
    amount: Field = PydField(default_factory=Field)


class Invoice(BaseModel):
    seller: Field = PydField(default_factory=Field)
    buyer: Field = PydField(default_factory=Field)
    invoice_number: Field = PydField(default_factory=Field)
    invoice_date: Field = PydField(default_factory=Field)
    due_date: Field = PydField(default_factory=Field)
    currency: Field = PydField(default_factory=Field)
    line_items: list[LineItem] = PydField(default_factory=list)
    subtotal: Field = PydField(default_factory=Field)
    tax: Field = PydField(default_factory=Field)
    total: Field = PydField(default_factory=Field)


_DATA_MODELS: dict[str, type[BankStatement] | type[Invoice]] = {
    "bank_statement": BankStatement,
    "invoice": Invoice,
}

CheckStatus = Literal["pass", "fail", "skipped"]


class CheckResult(BaseModel):
    name: str
    status: CheckStatus
    message: str
    details: dict[str, Any] = PydField(default_factory=dict)


class ResultWarning(BaseModel):
    """A problem worth a human look. Failed checks appear here too; nothing is auto-fixed."""

    code: str
    message: str
    details: dict[str, Any] = PydField(default_factory=dict)


class ExtractionResult(BaseModel):
    schema_version: str = SCHEMA_VERSION
    document_type: DocType
    file: str
    pages: int
    ocr_backend: str
    model: str
    data: BankStatement | Invoice
    checks: list[CheckResult] = PydField(default_factory=list)
    warnings: list[ResultWarning] = PydField(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _data_matches_document_type(cls, values: Any) -> Any:
        """Parse ``data`` with the model named by ``document_type``.

        Without this, loading a saved invoice result could silently pick ``BankStatement``
        (every field has a default), losing the invoice fields.
        """
        if not isinstance(values, dict):
            return values
        data_cls = _DATA_MODELS.get(str(values.get("document_type")))
        data = values.get("data")
        if data_cls is None or data is None:
            return values
        if isinstance(data, dict):
            # Keys of the *other* document type mean a mix-up. Keys neither model knows are
            # allowed, so results written by a newer finsieve still load.
            other = Invoice if data_cls is BankStatement else BankStatement
            foreign = sorted(set(data) & (set(other.model_fields) - set(data_cls.model_fields)))
            if foreign:
                raise ValueError(f"data has {other.__name__} fields: {foreign}")
            return {**values, "data": data_cls.model_validate(data)}
        if isinstance(data, BaseModel) and not isinstance(data, data_cls):
            raise ValueError(f"document_type {values['document_type']!r} needs {data_cls.__name__}")
        return values
