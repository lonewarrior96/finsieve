"""The synthetic benchmark generator and scorer (scripts/bench.py). No model needed."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from finsieve.checks import check_invoice, check_statement
from finsieve.documents import load_pages
from finsieve.schema import BankStatement, Field, Invoice, LineItem, Transaction
from scripts.bench import make_set, same, score


@pytest.fixture(scope="module")
def bench_set(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, dict[str, Any]]:
    out = tmp_path_factory.mktemp("bench")
    return out, make_set(out, n=6, seed=3)


def _fields(d: dict[str, Any], names: Any) -> dict[str, Field]:
    return {k: Field(value=d[k]) for k in names if k in d and not isinstance(d[k], list)}


def test_generator_is_deterministic(tmp_path: Path, bench_set: Any) -> None:
    _, truth = bench_set
    assert make_set(tmp_path, n=6, seed=3) == truth
    assert json.loads((tmp_path / "truth.json").read_text()) == truth


def test_generated_pdfs_open_and_some_span_pages(bench_set: Any) -> None:
    out, truth = bench_set
    assert len(truth) == 12
    page_counts = {name: len(load_pages(out / name, dpi=36)) for name in truth}
    assert all(n >= 1 for n in page_counts.values())
    assert any(n > 1 for n in page_counts.values()), "expected a multi-page statement"


def test_ground_truth_passes_every_check(bench_set: Any) -> None:
    _, truth = bench_set
    for name, t in truth.items():
        if t["document_type"] == "bank_statement":
            st = BankStatement(
                **_fields(t, BankStatement.model_fields),
                transactions=[
                    Transaction(**{k: Field(value=v) for k, v in r.items()})
                    for r in t["transactions"]
                ],
            )
            results = check_statement(st)
        else:
            inv = Invoice(
                **_fields(t, Invoice.model_fields),
                line_items=[
                    LineItem(**{k: Field(value=v) for k, v in r.items()}) for r in t["line_items"]
                ],
            )
            results = check_invoice(inv)
        assert all(r.status == "pass" for r in results), (name, results)


def test_same() -> None:
    assert same("2026-03-05", "2026-03-05")
    assert not same("2026-03-05", "2026-05-03")
    assert same("1234.50", "1234.5")
    assert same("3", "3.00")
    assert same("Quillfern  Savings Bank", "quillfern savings bank")
    assert same(None, None)
    assert not same("1.00", None) and not same(None, "1.00")
    assert not same("0012 3456 7890", "001234567890")


def test_score_counts_missing_and_extra_rows() -> None:
    truth = {
        "document_type": "invoice",
        "total": "10.00",
        "line_items": [{"description": "Pens", "amount": "10.00"}],
    }
    data = {
        "total": {"value": "10.00"},
        "line_items": [
            {"description": {"value": "Pens"}, "amount": {"value": "10.00"}},
            {"description": {"value": "Ghost"}, "amount": {"value": "1.00"}},
        ],
    }
    right, total, misses = score(truth, data)
    assert (right, total) == (3, 4)
    assert misses == ["line_items[1]: extra row"]
    right, total, _ = score(truth, {"total": {"value": None}, "line_items": []})
    assert (right, total) == (0, 3)


def test_run_reports_missing_data_dir_without_traceback(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from scripts.bench import main

    with pytest.raises(SystemExit) as exc:
        main(["run", "--data", str(tmp_path / "nope")])
    assert exc.value.code == 1
    assert "bench: error:" in capsys.readouterr().err
