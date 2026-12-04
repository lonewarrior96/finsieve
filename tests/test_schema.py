import json

import pytest
from pydantic import ValidationError

from finsieve.schema import RawInvoice, RawStatement, model_schema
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
