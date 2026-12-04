"""End-to-end smoke run on the synthetic fixtures with a REAL local model.

    python scripts/smoke.py --model qwen3.5:4b --ollama-url http://127.0.0.1:11434

Compares extracted values with tests/fixtures/expected.json and prints a field-level score.
Not part of the unit tests: it needs a running Ollama with the model pulled.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any

from finsieve import OllamaChat, extract, get_backend
from finsieve.parsing import parse_amount, parse_date

FIX = Path(__file__).resolve().parent.parent / "tests" / "fixtures"


def same(expected: Any, got: str | None) -> bool:
    """Compare a ground-truth value with an extracted (normalised) value."""
    if expected is None:
        return got is None
    if got is None:
        return False
    d = parse_date(expected)
    if d is not None:
        return d.isoformat() == got
    e_amt, g_amt = parse_amount(expected), parse_amount(got)
    if e_amt is not None and g_amt is not None and " " not in str(expected):
        return e_amt == g_amt
    return str(expected).strip().lower() == got.strip().lower()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="qwen3.5:4b")
    ap.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    args = ap.parse_args()
    truth = json.loads((FIX / "expected.json").read_text())
    ocr = get_backend("rapidocr")
    llm = OllamaChat(model=args.model, url=args.ollama_url)
    total = right = 0
    for name, doc_type, rows_key in [
        ("synthetic_statement.pdf", "bank_statement", "transactions"),
        ("synthetic_invoice.pdf", "invoice", "line_items"),
    ]:
        t0 = time.time()
        res = extract(FIX / name, doc_type, ocr, llm)  # type: ignore[arg-type]
        data = res.data.model_dump()
        exp = truth[name]
        misses = []
        for k, v in exp.items():
            if k == rows_key:
                got_rows = data[rows_key]
                for i, row in enumerate(v):
                    for col, ev in row.items():
                        total += 1
                        g = got_rows[i][col]["value"] if i < len(got_rows) else None
                        if same(ev, g):
                            right += 1
                        else:
                            misses.append(f"{rows_key}[{i}].{col}: want {ev!r} got {g!r}")
            else:
                total += 1
                g = data[k]["value"]
                if same(v, g):
                    right += 1
                else:
                    misses.append(f"{k}: want {v!r} got {g!r}")
        print(f"== {name} ({time.time() - t0:.1f}s)")
        print("   checks:", {c.name: c.status for c in res.checks})
        print("   warnings:", [w.code for w in res.warnings])
        print("   misses:", misses or "none")
    print(f"field accuracy on synthetic fixtures: {right}/{total}")


if __name__ == "__main__":
    main()
