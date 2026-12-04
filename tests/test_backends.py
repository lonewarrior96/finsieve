"""OCRia and Ollama HTTP clients, tested against httpx.MockTransport (no network)."""

import json
from typing import Any

import httpx
import pytest
from PIL import Image

from finsieve.llm import LLMError, OllamaChat
from finsieve.ocr import get_backend
from finsieve.ocr.ocria import OCRIA_LICENSE_URL, OcriaBackend, markdown_to_spans


def client(handler: Any) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_markdown_to_spans() -> None:
    md = "# Invoice\n\n| Item | Amount |\n|---|---:|\n| Pens | 4.00 |\n\nTotal 4.00\n"
    assert [s.text for s in markdown_to_spans(md)] == [
        "# Invoice",
        "Item | Amount",
        "Pens | 4.00",
        "Total 4.00",
    ]
    assert all(s.bbox is None for s in markdown_to_spans(md))


def test_ocria_ollama_transport(capsys: pytest.CaptureFixture) -> None:
    seen: dict[str, Any] = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["url"] = str(req.url)
        seen["body"] = json.loads(req.content)
        return httpx.Response(200, json={"message": {"content": "Total | 5.00"}})

    b = OcriaBackend(url="http://h:1", client=client(handler))
    assert OCRIA_LICENSE_URL in capsys.readouterr().err
    page = b.read_page(Image.new("RGB", (20, 10), "white"), 3)
    assert seen["url"] == "http://h:1/api/chat"
    assert seen["body"]["think"] is False and seen["body"]["messages"][0]["images"]
    assert page.page == 3 and page.spans[0].text == "Total | 5.00"


def test_ocria_llamacpp_transport() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        assert req.url.path == "/v1/chat/completions"
        body = json.loads(req.content)
        assert body["chat_template_kwargs"] == {"enable_thinking": False}
        return httpx.Response(200, json={"choices": [{"message": {"content": "Hello"}}]})

    b = OcriaBackend(url="http://h:2", transport="llamacpp", client=client(handler), warn=False)
    assert b.read_page(Image.new("RGB", (5, 5)), 1).spans[0].text == "Hello"


def test_get_backend() -> None:
    assert get_backend("rapidocr").name == "rapidocr"
    with pytest.raises(ValueError, match="unknown OCR backend"):
        get_backend("tesseract")


def test_ollama_chat_sends_schema_and_images() -> None:
    seen: dict[str, Any] = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen.update(json.loads(req.content))
        return httpx.Response(200, json={"message": {"content": "{}"}})

    llm = OllamaChat(model="m", url="http://h:3/", client=client(handler))
    msgs = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]
    assert llm.chat_json(msgs, {"type": "object"}, images=["AAA"]) == "{}"
    assert seen["format"] == {"type": "object"} and seen["stream"] is False
    assert seen["messages"][1]["images"] == ["AAA"] and "images" not in msgs[1]
    assert seen["options"]["temperature"] == 0 and seen["think"] is False


def test_ollama_chat_retries_without_think() -> None:
    bodies: list[dict[str, Any]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(req.content))
        if "think" in bodies[-1]:
            return httpx.Response(400, text='{"error":"model does not support think"}')
        return httpx.Response(200, json={"message": {"content": "ok"}})

    assert OllamaChat(client=client(handler)).chat_json([], {}) == "ok"
    assert len(bodies) == 2


def test_ollama_chat_http_error() -> None:
    llm = OllamaChat(client=client(lambda r: httpx.Response(500, text="boom")))
    with pytest.raises(LLMError, match="HTTP 500"):
        llm.chat_json([], {})
