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
        try:
            resp = self._client.post(f"{self.url}/api/chat", json=body)
        except httpx.HTTPError as exc:
            raise LLMError(f"cannot reach Ollama at {self.url}: {exc}") from exc
        if resp.status_code == 400 and "think" in resp.text and "think" in body:
            # Some models reject the think flag; retry once without it.
            body.pop("think")
            resp = self._client.post(f"{self.url}/api/chat", json=body)
        if resp.status_code >= 400:
            raise LLMError(f"Ollama returned HTTP {resp.status_code}: {resp.text[:300]}")
        return str(resp.json().get("message", {}).get("content", ""))
