"""Load a PDF or image file as a list of page images."""

from __future__ import annotations

from pathlib import Path

from PIL import Image as PILImage
from PIL.Image import Image

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}


def check_input(path: str | Path) -> Path:
    """Cheap checks before any slow work: the file exists and has a supported type.

    Raises ``FileNotFoundError`` or ``ValueError``.
    """
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"no such file: {p}")
    suffix = p.suffix.lower()
    if suffix != ".pdf" and suffix not in IMAGE_SUFFIXES:
        raise ValueError(f"unsupported file type {suffix!r}: use a PDF or an image")
    return p


def load_pages(path: str | Path, dpi: int = 200, max_pages: int | None = None) -> list[Image]:
    """Render each page of a PDF at ``dpi``, or open an image (every frame of a TIFF).

    Unreadable or damaged files raise ``ValueError``.
    """
    p = check_input(path)
    if p.suffix.lower() == ".pdf":
        import pypdfium2 as pdfium

        try:
            pdf = pdfium.PdfDocument(str(p))
        except pdfium.PdfiumError as exc:
            raise ValueError(f"cannot read PDF {p.name}: {exc}") from exc
        try:
            n = len(pdf) if max_pages is None else min(len(pdf), max_pages)
            return [pdf[i].render(scale=dpi / 72).to_pil().convert("RGB") for i in range(n)]
        except pdfium.PdfiumError as exc:
            raise ValueError(f"cannot read PDF {p.name}: {exc}") from exc
        finally:
            pdf.close()
    try:
        with PILImage.open(p) as img:
            pages: list[Image] = []
            for i in range(getattr(img, "n_frames", 1)):
                if max_pages is not None and i >= max_pages:
                    break
                img.seek(i)
                pages.append(img.convert("RGB"))
            return pages
    except (OSError, PILImage.DecompressionBombError) as exc:
        raise ValueError(f"cannot read image {p.name}: {exc}") from exc
