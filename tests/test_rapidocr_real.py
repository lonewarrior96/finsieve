"""Runs the real RapidOCR engine on the synthetic PDFs. Slower; deselect with -m 'not ocr'."""

import subprocess
import sys

import pytest

from finsieve.documents import load_pages
from finsieve.layout import group_page
from finsieve.ocr import get_backend
from tests.conftest import FIXTURES

pytestmark = pytest.mark.ocr


@pytest.fixture(scope="module")
def engine():  # type: ignore[no-untyped-def]
    return get_backend("rapidocr")


@pytest.mark.parametrize(
    ("pdf", "must_see"),
    [
        ("synthetic_statement.pdf", ["0012 3456 7890", "2,500.00", "4,279.69", "Rent transfer"]),
        ("synthetic_invoice.pdf", ["INV-2026-0042", "766.50", "153.30", "919.80"]),
    ],
)
def test_rapidocr_reads_fixture(engine, pdf: str, must_see: list[str]) -> None:  # type: ignore[no-untyped-def]
    pages = load_pages(FIXTURES / pdf, dpi=200)
    lines = group_page(engine.read_page(pages[0], 1))
    text = "\n".join(ln.text for ln in lines)
    for s in must_see:
        assert s in text
    assert all(ln.bbox is not None for ln in lines)


def test_load_pages_rejects_unknown_type(tmp_path) -> None:  # type: ignore[no-untyped-def]
    p = tmp_path / "x.docx"
    p.write_text("x")
    with pytest.raises(ValueError, match="unsupported"):
        load_pages(p)


@pytest.mark.parametrize(("quiet", "logs"), [(True, False), (False, True)])
def test_rapidocr_logging_follows_quiet(quiet: bool, logs: bool) -> None:
    # A fresh interpreter: RapidOCR binds its log handler to sys.stderr at import time, which
    # pytest's own capturing would otherwise hide.
    code = (
        "from finsieve.documents import load_pages\n"
        "from finsieve.ocr import get_backend\n"
        f"page = load_pages({str(FIXTURES / 'synthetic_invoice.pdf')!r}, dpi=72)[0]\n"
        f"get_backend('rapidocr', quiet={quiet}).read_page(page, 1)\n"
    )
    out = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True, timeout=120
    )
    assert ("[RapidOCR]" in out.stderr + out.stdout) is logs
