"""Default OCR backend: RapidOCR (Apache-2.0), ONNX models shipped with the package."""

from __future__ import annotations

import logging
from typing import Any

import numpy as np
from PIL.Image import Image

from finsieve.ocr.base import OcrError, OcrPage, OcrSpan


class RapidOcrBackend:
    """Runs RapidOCR locally on CPU. Gives text plus a box for every span."""

    name = "rapidocr"

    def __init__(self, engine: Any | None = None, quiet: bool = True) -> None:
        self._engine = engine
        self.quiet = quiet

    def _get_engine(self) -> Any:
        if self._engine is None:
            from rapidocr import RapidOCR  # imported lazily: model load takes a moment

            # RapidOCR logs model loading at INFO on its own stderr handler, in the constructor
            # or on first use depending on the version, and its constructor resets the level.
            # When quiet: mute it while it is built, then keep only warnings and errors.
            rlog = logging.getLogger("RapidOCR")
            muted = rlog.disabled
            rlog.disabled = self.quiet or muted
            try:
                self._engine = RapidOCR()
            finally:
                rlog.disabled = muted
            if self.quiet:
                rlog.setLevel(logging.WARNING)
        return self._engine

    def read_page(self, image: Image, page: int) -> OcrPage:
        try:
            engine = self._get_engine()
            result = engine(np.asarray(image.convert("RGB")))
        except Exception as exc:  # any engine or ONNX Runtime failure
            raise OcrError(f"RapidOCR failed: {exc}") from exc
        spans: list[OcrSpan] = []
        boxes = getattr(result, "boxes", None)
        txts = getattr(result, "txts", None)
        scores = getattr(result, "scores", None)
        if boxes is not None and txts is not None:
            for i, text in enumerate(txts):
                quad = np.asarray(boxes[i], dtype=float)  # 4 corner points
                xs, ys = quad[:, 0], quad[:, 1]
                bbox = (float(xs.min()), float(ys.min()), float(xs.max()), float(ys.max()))
                conf = float(scores[i]) if scores is not None else None
                if text.strip():
                    spans.append(OcrSpan(text=text.strip(), bbox=bbox, confidence=conf))
        return OcrPage(page=page, width=image.width, height=image.height, spans=spans)
