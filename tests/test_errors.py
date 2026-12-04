"""Clear errors instead of tracebacks: model server down, model missing, bad input files."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from PIL import Image

from finsieve import cli
from finsieve.documents import load_pages
from finsieve.llm import LLMError, OllamaChat
from finsieve.ocr.base import OcrError
from finsieve.ocr.ocria import OcriaBackend
from tests.conftest import FIXTURES, RecordedOcr


def client(handler: Any) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def refuse(req: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("Connection refused", request=req)


# --- Ollama: preflight and error messages ------------------------------------------------


def test_ensure_ready_passes_when_model_present() -> None:
    seen: dict[str, Any] = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["path"] = req.url.path
        seen["body"] = json.loads(req.content)
        return httpx.Response(200, json={"details": {}})

    OllamaChat(model="m:1b", url="http://h:1", client=client(handler)).ensure_ready()
    assert seen == {"path": "/api/show", "body": {"model": "m:1b"}}


def test_ensure_ready_missing_model_says_how_to_pull() -> None:
    llm = OllamaChat(
        model="m:1b",
        client=client(lambda r: httpx.Response(404, json={"error": "model 'm:1b' not found"})),
    )
    with pytest.raises(LLMError, match=r"ollama pull m:1b"):
        llm.ensure_ready()


def test_ensure_ready_server_down_says_how_to_start() -> None:
    llm = OllamaChat(url="http://127.0.0.1:9", client=client(refuse))
    with pytest.raises(LLMError, match=r"cannot reach Ollama at http://127.0.0.1:9.*ollama serve"):
        llm.ensure_ready()


def test_chat_missing_model_says_how_to_pull() -> None:
    llm = OllamaChat(
        model="m:1b",
        client=client(lambda r: httpx.Response(404, json={"error": "model 'm:1b' not found"})),
    )
    with pytest.raises(LLMError, match=r"ollama pull m:1b"):
        llm.chat_json([], {})


def test_chat_retry_without_think_wraps_connection_errors() -> None:
    calls = {"n": 0}

    def handler(req: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(400, text='{"error":"model does not support think"}')
        raise httpx.ConnectError("Connection reset", request=req)

    with pytest.raises(LLMError, match="cannot reach Ollama"):
        OllamaChat(client=client(handler)).chat_json([], {})


def test_chat_non_json_body_is_llm_error() -> None:
    llm = OllamaChat(client=client(lambda r: httpx.Response(200, text="<html>proxy</html>")))
    with pytest.raises(LLMError, match="not JSON"):
        llm.chat_json([], {})


# --- OCRia: HTTP failures become OcrError --------------------------------------------------


@pytest.mark.parametrize("transport", ["ollama", "llamacpp"])
def test_ocria_http_error_is_ocr_error(transport: Any) -> None:
    b = OcriaBackend(
        transport=transport,
        client=client(lambda r: httpx.Response(404, json={"error": "model not found"})),
        warn=False,
    )
    with pytest.raises(OcrError, match="HTTP 404"):
        b.read_page(Image.new("RGB", (5, 5)), 1)


def test_ocria_server_down_is_ocr_error() -> None:
    b = OcriaBackend(url="http://127.0.0.1:9", client=client(refuse), warn=False)
    with pytest.raises(OcrError, match="cannot reach"):
        b.read_page(Image.new("RGB", (5, 5)), 1)


def test_ocria_unexpected_reply_is_ocr_error() -> None:
    b = OcriaBackend(client=client(lambda r: httpx.Response(200, json={"x": 1})), warn=False)
    with pytest.raises(OcrError, match="unexpected reply"):
        b.read_page(Image.new("RGB", (5, 5)), 1)


# --- Bad input files -----------------------------------------------------------------------


def test_corrupt_pdf_is_value_error(tmp_path: Path) -> None:
    p = tmp_path / "broken.pdf"
    p.write_bytes(b"%PDF-1.4 this is not really a pdf")
    with pytest.raises(ValueError, match="cannot read PDF"):
        load_pages(p)


def test_corrupt_image_is_value_error(tmp_path: Path) -> None:
    p = tmp_path / "broken.png"
    p.write_bytes(b"not a png")
    with pytest.raises(ValueError, match="cannot read image"):
        load_pages(p)


# --- CLI ---------------------------------------------------------------------------------


class ExplodingOcr:
    name = "exploding"

    def read_page(self, image: Any, page: int) -> Any:
        raise AssertionError("OCR must not run when the model is unavailable")


def test_cli_checks_model_before_ocr(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "make_ocr", lambda a: ExplodingOcr())
    monkeypatch.setattr(
        cli, "make_llm", lambda a: OllamaChat(url="http://127.0.0.1:9", client=client(refuse))
    )
    code = cli.main(["extract", str(FIXTURES / "synthetic_invoice.pdf"), "--type", "invoice"])
    assert code == 1
    err = capsys.readouterr().err
    assert "ollama serve" in err and "Traceback" not in err


def test_cli_ocr_error_exit_1(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    class FailingOcr(RecordedOcr):
        def read_page(self, image: Any, page: int) -> Any:
            raise OcrError("cannot reach OCR server")

    from tests.conftest import GOOD_INVOICE, FakeLLM

    monkeypatch.setattr(cli, "make_ocr", lambda a: FailingOcr("synthetic_invoice.ocr.json"))
    monkeypatch.setattr(cli, "make_llm", lambda a: FakeLLM(GOOD_INVOICE))
    code = cli.main(
        ["extract", str(FIXTURES / "synthetic_invoice.pdf"), "--type", "invoice", "--dpi", "72"]
    )
    assert code == 1
    assert "OCR error: cannot reach OCR server" in capsys.readouterr().err


def _server_down(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        cli, "make_llm", lambda a: OllamaChat(url="http://127.0.0.1:9", client=client(refuse))
    )


def test_cli_corrupt_pdf_exit_2(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tests.conftest import GOOD_INVOICE, FakeLLM

    monkeypatch.setattr(cli, "make_llm", lambda a: FakeLLM(GOOD_INVOICE))
    p = tmp_path / "broken.pdf"
    p.write_bytes(b"garbage")
    assert cli.main(["extract", str(p), "--type", "invoice", "--ocr", "rapidocr"]) == 2
    assert "cannot read PDF" in capsys.readouterr().err


@pytest.mark.parametrize("name", ["missing.pdf", "notes.docx"])
def test_cli_bad_input_is_exit_2_even_when_server_is_down(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    name: str,
) -> None:
    _server_down(monkeypatch)
    p = tmp_path / name
    if name.endswith(".docx"):
        p.write_text("x")
    assert cli.main(["extract", str(p), "--type", "invoice"]) == 2
    assert "ollama" not in capsys.readouterr().err.lower()


def test_truncated_image_is_value_error(tmp_path: Path) -> None:
    import io

    buf = io.BytesIO()
    Image.new("RGB", (200, 200), "white").save(buf, format="PNG")
    p = tmp_path / "cut.png"
    p.write_bytes(buf.getvalue()[: len(buf.getvalue()) // 2])
    with pytest.raises(ValueError, match="cannot read image"):
        load_pages(p)


def test_rapidocr_engine_failure_is_ocr_error() -> None:
    from finsieve.ocr.rapid import RapidOcrBackend

    def broken_engine(img: Any) -> Any:
        raise RuntimeError("onnxruntime exploded")

    with pytest.raises(OcrError, match="RapidOCR failed: onnxruntime exploded"):
        RapidOcrBackend(engine=broken_engine).read_page(Image.new("RGB", (5, 5)), 1)


def test_invalid_ollama_url_is_llm_error() -> None:
    with pytest.raises(LLMError, match="cannot reach Ollama"):
        OllamaChat(url="http://[").ensure_ready()


@pytest.mark.parametrize("opt", ["--dpi", "--max-pages"])
@pytest.mark.parametrize("bad", ["0", "-5", "abc"])
def test_cli_rejects_non_positive_numbers(opt: str, bad: str) -> None:
    with pytest.raises(SystemExit) as exc:
        cli.main(["extract", "x.pdf", "--type", "invoice", opt, bad])
    assert exc.value.code == 2
