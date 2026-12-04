"""The OCR interface every backend implements.

A backend turns one page image into a list of :class:`OcrSpan` objects. A span is a piece of
text, optionally with a bounding box. Backends that cannot give boxes (for example models that
write Markdown) return spans with ``bbox=None``; the rest of the pipeline handles both.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

from PIL.Image import Image

# (x0, y0, x1, y1) in page pixels, origin top-left.
PixelBox = tuple[float, float, float, float]


class OcrError(RuntimeError):
    """The OCR engine or OCR model server failed."""


@dataclass(frozen=True)
class OcrSpan:
    """A run of text that the OCR engine read, with its box in page pixels if known."""

    text: str
    bbox: PixelBox | None = None
    confidence: float | None = None


@dataclass
class OcrPage:
    """OCR output for one page."""

    page: int  # 1-based
    width: int
    height: int
    spans: list[OcrSpan] = field(default_factory=list)


@runtime_checkable
class OcrBackend(Protocol):
    """One small interface: give it a page image, get text spans back."""

    name: str

    def read_page(self, image: Image, page: int) -> OcrPage:
        """Run OCR on one rendered page. ``page`` is 1-based."""
        ...
