"""Optional OCR backend: OCRia-1, a 4B document-to-Markdown model published by LlamaIndex.

LICENCE WARNING - read before use
---------------------------------
OCRia-1 is NOT open source in the OSI sense. Its weights are released under the
"OCRia-1 Model and Code License" (license name on Hugging Face: ``ocria-1-license``), a modified
OpenRAIL-M licence: https://huggingface.co/llamaindex/OCRia-1/blob/main/LICENSE

Its Attachment A restricts use. In short (the licence text is what counts, not this summary):

* no use, other than personal use or research, by anyone whose organisation had more than
  USD 2 million in gross revenue in the prior year, or has raised more than USD 2 million;
* no use as, or as part of, a "Competing Service" (any document parsing, OCR or extraction
  product or service that competes with the licensor's), except for research.

finsieve does not ship, download or bundle the OCRia-1 weights. You download them yourself
and you are responsible for checking that your use is allowed. finsieve itself is Apache-2.0;
that does not change the model's licence.

How it runs
-----------
Through a local Ollama (``/api/chat``) or a llama.cpp ``llama-server``
(OpenAI-compatible ``/v1/chat/completions``). The model writes Markdown and gives no boxes, so
spans from this backend have ``bbox=None``; values extracted from them carry the page and text
as their source, but no box.
"""

from __future__ import annotations

import base64
import io
import sys
from typing import Any, Literal

import httpx
from PIL.Image import Image

from finsieve.ocr.base import OcrError, OcrPage, OcrSpan

OCRIA_LICENSE_NAME = "OCRia-1 Model and Code License (ocria-1-license, modified OpenRAIL-M)"
OCRIA_LICENSE_URL = "https://huggingface.co/llamaindex/OCRia-1/blob/main/LICENSE"
OCRIA_WARNING = (
    "OCRia-1 is licensed under the "
    + OCRIA_LICENSE_NAME
    + ", which restricts commercial use (revenue/funding thresholds) and use in competing "
    "document-parsing services. Check "
    + OCRIA_LICENSE_URL
    + " before using it. finsieve does not bundle its weights."
)

# Our own short instruction. When serving through Ollama the model's Modelfile normally sets its
# own system prompt, so we send the page image with no extra text.
_LLAMACPP_SYSTEM = "Transcribe this page to Markdown exactly. Keep tables as Markdown tables."


def _png_b64(image: Image) -> str:
    buf = io.BytesIO()
    image.convert("RGB").save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def markdown_to_spans(markdown: str) -> list[OcrSpan]:
    """Split Markdown into one span per non-empty line; table rows become ``a | b | c``."""
    spans: list[OcrSpan] = []
    for raw in markdown.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("|"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            if all(set(c) <= set("-: ") for c in cells):
                continue  # table separator row
            line = " | ".join(cells)
        spans.append(OcrSpan(text=line))
    return spans


class OcriaBackend:
    """OCRia-1 via Ollama or llama.cpp. Prints a licence warning when created."""

    name = "ocria"

    def __init__(
        self,
        url: str = "http://127.0.0.1:11434",
        model: str = "llamaindex/ocria-1",
        transport: Literal["ollama", "llamacpp"] = "ollama",
        timeout: float = 600.0,
        client: httpx.Client | None = None,
        warn: bool = True,
    ) -> None:
        self.url = url.rstrip("/")
        self.model = model
        self.transport = transport
        self._client = client or httpx.Client(timeout=timeout)
        if warn:
            print(f"WARNING: {OCRIA_WARNING}", file=sys.stderr)

    def _post(self, path: str, body: dict[str, Any]) -> Any:
        """POST and return the decoded JSON, turning every transport failure into OcrError."""
        try:
            resp = self._client.post(f"{self.url}{path}", json=body)
        except httpx.HTTPError as exc:
            raise OcrError(f"cannot reach the OCRia server at {self.url}: {exc}") from exc
        if resp.status_code >= 400:
            raise OcrError(
                f"OCRia server returned HTTP {resp.status_code}: {resp.text[:300]} "
                f"(is the model {self.model!r} installed?)"
            )
        try:
            return resp.json()
        except ValueError as exc:
            raise OcrError(f"OCRia server reply was not JSON: {resp.text[:200]!r}") from exc

    def _call_ollama(self, b64: str) -> str:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": [{"role": "user", "content": "", "images": [b64]}],
            "stream": False,
            "think": False,
            "options": {"temperature": 0, "num_ctx": 32768},
        }
        reply = self._post("/api/chat", body)
        try:
            return str(reply["message"]["content"])
        except (KeyError, TypeError) as exc:
            raise OcrError(f"unexpected reply from OCRia server: {str(reply)[:200]}") from exc

    def _call_llamacpp(self, b64: str) -> str:
        body: dict[str, Any] = {
            "model": self.model,
            "temperature": 0,
            "messages": [
                {"role": "system", "content": _LLAMACPP_SYSTEM},
                {
                    "role": "user",
                    "content": [
                        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}}
                    ],
                },
            ],
            "chat_template_kwargs": {"enable_thinking": False},
        }
        reply = self._post("/v1/chat/completions", body)
        try:
            return str(reply["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError) as exc:
            raise OcrError(f"unexpected reply from OCRia server: {str(reply)[:200]}") from exc

    def read_page(self, image: Image, page: int) -> OcrPage:
        b64 = _png_b64(image)
        if self.transport == "ollama":
            md = self._call_ollama(b64)
        else:
            md = self._call_llamacpp(b64)
        return OcrPage(
            page=page, width=image.width, height=image.height, spans=markdown_to_spans(md)
        )
