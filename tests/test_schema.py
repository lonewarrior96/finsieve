import json

import pytest
from pydantic import ValidationError

from finsieve.schema import (
    ExtractionResult,
    Field,
    Invoice,
    RawInvoice,
    RawStatement,
    model_schema,
)
from tests.conftest import GOOD_INVOICE, GOOD_STATEMENT


@pytest.mark.parametrize("doc_type", ["bank_statement", "invoice"])
def test_model_schema_has_no_refs(doc_type: str) -> None:
    schema = model_schema(doc_type)  # type: ignore[arg-type]
    text = json.dumps(schema)
    assert "$ref" not in text and "$defs" not in text
    assert schema["type"] == "object"


def test_statement_schema_lists_required_fields() -> None:
    props = model_schema("bank_statement")["properties"]
    for name in ("account_holder", "account_number", "opening_balance", "transactions"):
        assert name in props
    row = props["transactions"]["items"]["properties"]
    assert set(row) == {"line", "date", "description", "debit", "credit", "balance"}


def test_valid_answers_parse() -> None:
    assert RawStatement.model_validate(GOOD_STATEMENT).account_number.value == "0012 3456 7890"
    assert len(RawInvoice.model_validate(GOOD_INVOICE).line_items) == 3


def test_missing_fields_default_to_null_and_extra_keys_ignored() -> None:
    st = RawStatement.model_validate({"bank_name": {"value": "X"}, "unexpected": 1})
    assert st.account_holder.value is None
    assert st.transactions == []


def test_wrong_types_are_rejected() -> None:
    with pytest.raises(ValidationError):
        RawStatement.model_validate({"transactions": "not a list"})
    with pytest.raises(ValidationError):
        RawInvoice.model_validate({"total": {"value": {"nested": "object"}}})


def test_empty_invoice_result_loads_as_invoice() -> None:
    # Every field has a default, so without help pydantic picks the first union member.
    back = ExtractionResult.model_validate(
        {
            "document_type": "invoice",
            "file": "a",
            "pages": 1,
            "ocr_backend": "x",
            "model": "m",
            "data": {},
        }
    )
    assert isinstance(back.data, Invoice)


def test_result_from_a_newer_schema_with_extra_keys_still_loads() -> None:
    back = ExtractionResult.model_validate(
        {
            "document_type": "invoice",
            "file": "a",
            "pages": 1,
            "ocr_backend": "x",
            "model": "m",
            "data": {"total": {"value": "1.00"}, "payment_terms": {"value": "net 30"}},
        }
    )
    assert isinstance(back.data, Invoice) and back.data.total.value == "1.00"


def test_invoice_result_round_trips_as_invoice() -> None:
    res = ExtractionResult(
        document_type="invoice",
        file="a.pdf",
        pages=1,
        ocr_backend="x",
        model="m",
        data=Invoice(total=Field(value="9.99")),
    )
    back = ExtractionResult.model_validate_json(res.model_dump_json())
    assert isinstance(back.data, Invoice) and back.data.total.value == "9.99"


def test_result_rejects_data_that_does_not_match_document_type() -> None:
    with pytest.raises(ValidationError):
        ExtractionResult.model_validate(
            {
                "document_type": "invoice",
                "file": "a",
                "pages": 1,
                "ocr_backend": "x",
                "model": "m",
                "data": {"transactions": []},
            }
        )


def test_result_rejects_model_instance_of_the_wrong_type() -> None:
    with pytest.raises(ValidationError, match="needs BankStatement"):
        ExtractionResult(
            document_type="bank_statement",
            file="a",
            pages=1,
            ocr_backend="x",
            model="m",
            data=Invoice(),
        )


@pytest.mark.parametrize("doc_type", ["bank_statement", "invoice"])
def test_model_schema_requires_every_key(doc_type: str) -> None:
    # Without "required", grammar-constrained models may answer {} for every field.
    def walk(node: object) -> None:
        if isinstance(node, dict):
            if "properties" in node:
                assert set(node.get("required", [])) == set(node["properties"]), node
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(model_schema(doc_type))  # type: ignore[arg-type]
