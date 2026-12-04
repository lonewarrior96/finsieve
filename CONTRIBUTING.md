# Contributing

Thanks for helping. finsieve is small on purpose; please keep changes focused.

## Setup

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e '.[dev]'
```

## Before you open a pull request

```bash
ruff check . && ruff format --check .
mypy
pytest
```

- Add or update tests for any behaviour change. Unit tests must not need a running model:
  use the `FakeLLM` and `RecordedOcr` helpers in `tests/conftest.py`.
- Keep the result format stable. If you must change it, bump `SCHEMA_VERSION` in
  `src/finsieve/schema.py` and describe the change in the pull request.
- Checks report; they never change extracted values.

## Test data

- **Only synthetic documents.** Never add real statements, invoices, IDs or any document that
  belongs to a real person or company, even redacted.
- Generate fixtures with `scripts/make_fixtures.py` (all names and numbers invented).
- To measure a change against a real local model, use the synthetic benchmark:
  `python scripts/bench.py make` then `python scripts/bench.py run --model <ollama-model>`.
  Quote its numbers as synthetic-only.

## New OCR backends or models

- Implement `OcrBackend` (`read_page(image, page) -> OcrPage`) in `src/finsieve/ocr/` and register
  it in `get_backend`.
- Never bundle model weights in the repository.
- State the model's licence in the backend's docstring and in the README. If the licence restricts
  use, the backend must warn when it is selected.

## Licence

By contributing you agree that your contribution is licensed under Apache-2.0.
