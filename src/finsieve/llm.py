"""Minimal client for a local Ollama server, behind a one-method protocol so tests can mock it."""

from __future__ import annotations

import os
from typing import Any, Protocol

import httpx

DEFAULT_MODEL = os.environ.get("FINSIEVE_MODEL", "qwen3.5:4b")
DEFAULT_OLLAMA_URL = os.environ.get("FINSIEVE_OLLAMA_URL", "http://127.0.0.1:11434")


class LLMError(RuntimeError):
    """The model server could not be reached or returned an error."""


class ChatModel(Protocol):
    """Anything that can answer a chat with a JSON string."""

    model: str

    def chat_json(
        self,
        messages: list[dict[str, Any]],
        schema: dict[str, Any],
        images: list[str] | None = None,
    ) -> str:
        """Return the model's reply text. ``images`` are base64 PNGs for vision models."""
        ...


class OllamaChat:
    """Calls ``POST /api/chat`` with ``format`` set to a JSON schema (structured output)."""

    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        url: str = DEFAULT_OLLAMA_URL,
        timeout: float = 600.0,
        num_ctx: int = 16384,
        think: bool | None = False,
        client: httpx.Client | None = None,
    ) -> None:
        self.model = model
        self.url = url.rstrip("/")
        self.num_ctx = num_ctx
        self.think = think
        self._client = client or httpx.Client(timeout=timeout)

    def _post(self, path: str, body: dict[str, Any]) -> httpx.Response:
        try:
            return self._client.post(f"{self.url}{path}", json=body)
        except httpx.HTTPError as exc:
            raise LLMError(
                f"cannot reach Ollama at {self.url} ({exc}). "
                "Is it running? Start it with `ollama serve`, or set --ollama-url."
            ) from exc

    def _raise_for_status(self, resp: httpx.Response) -> None:
        if resp.status_code == 404 and "not found" in resp.text:
            raise LLMError(
                f"model {self.model!r} is not available in Ollama at {self.url}. "
                f"Pull it with `ollama pull {self.model}`, or pick another with --model."
            )
        if resp.status_code >= 400:
            raise LLMError(f"Ollama returned HTTP {resp.status_code}: {resp.text[:300]}")

    def ensure_ready(self) -> None:
        """Fail fast, before any OCR work, if the server is down or the model is not pulled."""
        self._raise_for_status(self._post("/api/show", {"model": self.model}))

    def chat_json(
        self,
        messages: list[dict[str, Any]],
        schema: dict[str, Any],
        images: list[str] | None = None,
    ) -> str:
        msgs = [dict(m) for m in messages]
        if images:
            # Attach page images to the first user message.
            for m in msgs:
                if m.get("role") == "user":
                    m["images"] = images
                    break
        body: dict[str, Any] = {
            "model": self.model,
            "messages": msgs,
            "format": schema,
            "stream": False,
            "options": {"temperature": 0, "num_ctx": self.num_ctx},
        }
        if self.think is not None:
            body["think"] = self.think
        resp = self._post("/api/chat", body)
        if resp.status_code == 400 and "think" in resp.text and "think" in body:
            # Some models reject the think flag; retry once without it.
            body.pop("think")
            resp = self._post("/api/chat", body)
        self._raise_for_status(resp)
        try:
            payload = resp.json()
        except ValueError as exc:
            raise LLMError(f"Ollama reply was not JSON: {resp.text[:200]!r}") from exc
        message = payload.get("message") if isinstance(payload, dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        return str(content or "")
