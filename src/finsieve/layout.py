"""Group OCR spans into numbered reading lines.

Each line gets an id such as ``p1-l7``. The model is asked to cite these ids, which is how
every extracted value gets its source (page, box, text) without trusting the model to copy
coordinates.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from statistics import median

from finsieve.ocr.base import OcrPage, OcrSpan, PixelBox


@dataclass(frozen=True)
class Line:
    id: str
    page: int
    text: str
    # Normalised to the page size: (x0, y0, x1, y1) in 0..1, origin top-left.
    bbox: tuple[float, float, float, float] | None
    # Text shown to the model. Same as ``text`` unless empty table cells were padded in.
    prompt_text: str = ""
    # Cell boxes in page pixels, used for column alignment.
    cells: tuple[tuple[str, PixelBox], ...] = ()


def _union(boxes: list[PixelBox]) -> PixelBox:
    return (
        min(b[0] for b in boxes),
        min(b[1] for b in boxes),
        max(b[2] for b in boxes),
        max(b[3] for b in boxes),
    )


def _same_row(a: PixelBox, b: PixelBox) -> bool:
    """True when two boxes overlap vertically by at least half the shorter height."""
    overlap = min(a[3], b[3]) - max(a[1], b[1])
    shorter = min(a[3] - a[1], b[3] - b[1])
    return shorter > 0 and overlap >= 0.5 * shorter


def group_page(page: OcrPage) -> list[Line]:
    """Turn one page of spans into lines, top to bottom, cells joined with `` | ``."""
    boxed = [s for s in page.spans if s.bbox is not None]
    unboxed = [s for s in page.spans if s.bbox is None]
    rows: list[list[OcrSpan]] = []
    for span in sorted(boxed, key=lambda s: ((s.bbox[1] + s.bbox[3]) / 2) if s.bbox else 0):
        assert span.bbox is not None
        if rows:
            row_box = _union([s.bbox for s in rows[-1] if s.bbox is not None])
            if _same_row(row_box, span.bbox):
                rows[-1].append(span)
                continue
        rows.append([span])

    heights = [s.bbox[3] - s.bbox[1] for s in boxed if s.bbox is not None]
    gap_for_cell = 1.5 * (median(heights) if heights else 10.0)
    w, h = float(page.width or 1), float(page.height or 1)

    lines: list[Line] = []
    for row in rows:
        row.sort(key=lambda s: s.bbox[0] if s.bbox else 0)
        cells: list[tuple[str, PixelBox]] = []
        for s in row:
            assert s.bbox is not None
            if cells and s.bbox[0] - cells[-1][1][2] <= gap_for_cell:
                text, b = cells[-1]
                cells[-1] = (f"{text} {s.text}", _union([b, s.bbox]))
            else:
                cells.append((s.text, s.bbox))
        box = _union([s.bbox for s in row if s.bbox is not None])
        norm = (
            round(box[0] / w, 4),
            round(box[1] / h, 4),
            round(box[2] / w, 4),
            round(box[3] / h, 4),
        )
        text = " | ".join(c[0] for c in cells)
        lines.append(
            Line(id="", page=page.page, text=text, bbox=norm, prompt_text=text, cells=tuple(cells))
        )
    for s in unboxed:
        lines.append(Line(id="", page=page.page, text=s.text, bbox=None, prompt_text=s.text))

    lines = _pad_table_rows(lines)
    return [replace(ln, id=f"p{page.page}-l{i + 1}") for i, ln in enumerate(lines)]


def _column_for(cell: PixelBox, columns: list[PixelBox]) -> int:
    """Index of the header column a cell sits under: most horizontal overlap, else nearest."""

    def score(col: PixelBox) -> float:
        # positive: width of the overlap; negative: gap between the two intervals
        return min(cell[2], col[2]) - max(cell[0], col[0])

    return max(range(len(columns)), key=lambda i: score(columns[i]))


def _pad_table_rows(lines: list[Line]) -> list[Line]:
    """Under a header-like row (3+ cells), show missing cells as empty ``|  |`` slots.

    This keeps e.g. a lone amount visibly under "Debit" or "Credit" for the model. Only the
    prompt text changes; ``text`` stays exactly what OCR read. Rows whose cells do not map
    one-to-one onto header columns are left alone.
    """
    header: list[PixelBox] | None = None
    out: list[Line] = []
    for ln in lines:
        n = len(ln.cells)
        if n >= 3 and (header is None or n >= len(header)):
            header = [c[1] for c in ln.cells]
            out.append(ln)
            continue
        if header is None or n < 2:
            if n < 2 and ln.cells and header is not None:
                # a full-width single cell (e.g. a section title) ends the table
                header = None
            out.append(ln)
            continue
        slots = [_column_for(c[1], header) for c in ln.cells]
        if len(set(slots)) != n or slots != sorted(slots):
            out.append(ln)
            continue
        padded = [""] * len(header)
        for (text, _), slot in zip(ln.cells, slots, strict=True):
            padded[slot] = text
        out.append(replace(ln, prompt_text=" | ".join(padded)))
    return out


def group_pages(pages: list[OcrPage]) -> list[Line]:
    out: list[Line] = []
    for p in pages:
        out.extend(group_page(p))
    return out


def render_for_prompt(lines: list[Line]) -> str:
    """The text the model sees: one ``[id] text`` per line, with page breaks marked."""
    out: list[str] = []
    page = None
    for ln in lines:
        if ln.page != page:
            page = ln.page
            out.append(f"=== page {page} ===")
        out.append(f"[{ln.id}] {ln.prompt_text or ln.text}")
    return "\n".join(out)
