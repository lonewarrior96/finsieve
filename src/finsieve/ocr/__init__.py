"""Pluggable OCR backends."""

from __future__ import annotations

from typing import Any

from finsieve.ocr.base import OcrBackend, OcrError, OcrPage, OcrSpan

BACKENDS = ("rapidocr", "ocria")


def get_backend(name: str, **kwargs: Any) -> OcrBackend:
    """Build an OCR backend by name. Extra keyword arguments go to the backend constructor."""
    if name == "rapidocr":
        from finsieve.ocr.rapid import RapidOcrBackend

        return RapidOcrBackend(**kwargs)
    if name == "ocria":
        from finsieve.ocr.ocria import OcriaBackend

        return OcriaBackend(**kwargs)
    raise ValueError(f"unknown OCR backend {name!r}; choose one of {', '.join(BACKENDS)}")


__all__ = ["BACKENDS", "OcrBackend", "OcrError", "OcrPage", "OcrSpan", "get_backend"]
