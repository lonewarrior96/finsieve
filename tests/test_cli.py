import json
from typing import Any

import pytest

from finsieve import cli
from tests.conftest import FIXTURES, GOOD_INVOICE, GOOD_STATEMENT, FakeLLM, RecordedOcr


@pytest.fixture
def patch_backends(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    state: dict[str, Any] = {}

    def make_ocr(args: Any) -> RecordedOcr:
        state["ocr_args"] = args
        name = "synthetic_invoice" if args.doc_type == "invoice" else "synthetic_statement"
        return RecordedOcr(f"{name}.ocr.json")

    def make_llm(args: Any) -> FakeLLM:
        state["llm_args"] = args
        return FakeLLM(GOOD_INVOICE if args.doc_type == "invoice" else GOOD_STATEMENT)

    monkeypatch.setattr(cli, "make_ocr", make_ocr)
    monkeypatch.setattr(cli, "make_llm", make_llm)
    return state


def test_extract_invoice_prints_json(patch_backends: dict, capsys: pytest.CaptureFixture) -> None:
    code = cli.main(
        ["extract", str(FIXTURES / "synthetic_invoice.pdf"), "--type", "invoice", "--dpi", "72"]
    )
    assert code == 0
    out = json.loads(capsys.readouterr().out)
    assert out["document_type"] == "invoice"
    assert out["data"]["total"]["value"] == "919.80"


def test_options_reach_backends(patch_backends: dict, capsys: pytest.CaptureFixture) -> None:
    cli.main(
        [
            "extract",
            str(FIXTURES / "synthetic_statement.pdf"),
            "--type",
            "bank_statement",
            "--model",
            "m1",
            "--ollama-url",
            "http://127.0.0.1:9",
            "--dpi",
            "72",
        ]
    )
    args = patch_backends["llm_args"]
    assert args.model == "m1" and args.ollama_url == "http://127.0.0.1:9"


def test_mask_account(patch_backends: dict, capsys: pytest.CaptureFixture) -> None:
    cli.main(
        [
            "extract",
            str(FIXTURES / "synthetic_statement.pdf"),
            "--type",
            "bank_statement",
            "--mask-account",
            "--dpi",
            "72",
        ]
    )
    text = capsys.readouterr().out
    acct = json.loads(text)["data"]["account_number"]
    assert acct["value"] == "********7890"
    assert "3456" not in text


def test_missing_file_exit_2(patch_backends: dict, capsys: pytest.CaptureFixture) -> None:
    assert cli.main(["extract", "nope.pdf", "--type", "invoice"]) == 2
    assert "no such file" in capsys.readouterr().err


def test_bad_type_is_usage_error() -> None:
    with pytest.raises(SystemExit) as exc:
        cli.main(["extract", "x.pdf", "--type", "receipt"])
    assert exc.value.code == 2


def test_ocria_prints_licence_warning(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    monkeypatch.setattr(cli, "make_llm", lambda args: FakeLLM(GOOD_INVOICE))
    import finsieve.ocr.ocria as ocria

    class Stub(ocria.OcriaBackend):
        def read_page(self, image, page):  # type: ignore[no-untyped-def]
            return RecordedOcr("synthetic_invoice.ocr.json").read_page(image, page)

    monkeypatch.setattr(ocria, "OcriaBackend", Stub)
    code = cli.main(
        [
            "extract",
            str(FIXTURES / "synthetic_invoice.pdf"),
            "--type",
            "invoice",
            "--ocr",
            "ocria",
            "--dpi",
            "72",
        ]
    )
    assert code == 0
    captured = capsys.readouterr()
    assert "WARNING" in captured.err and "ocria-1-license" in captured.err
    out = json.loads(captured.out)
    assert out["warnings"][0]["code"] == "ocr_licence_notice"


def test_model_error_exit_1(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture) -> None:
    from finsieve.llm import OllamaChat

    monkeypatch.setattr(cli, "make_ocr", lambda a: RecordedOcr("synthetic_invoice.ocr.json"))
    monkeypatch.setattr(cli, "make_llm", lambda a: OllamaChat(url="http://127.0.0.1:9"))
    code = cli.main(
        ["extract", str(FIXTURES / "synthetic_invoice.pdf"), "--type", "invoice", "--dpi", "72"]
    )
    assert code == 1
    assert "cannot reach Ollama" in capsys.readouterr().err
