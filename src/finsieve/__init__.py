"""finsieve: basic local extraction for bank statements and invoices."""

from __future__ import annotations

__version__ = "0.1.0.dev0"

from finsieve.extract import extract, extract_from_lines
from finsieve.llm import OllamaChat
from finsieve.ocr import get_backend
from finsieve.schema import ExtractionResult

__all__ = [
    "ExtractionResult",
    "OllamaChat",
    "__version__",
    "extract",
    "extract_from_lines",
    "get_backend",
]
