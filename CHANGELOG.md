# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[semantic versioning](https://semver.org/). The result JSON has its own `schema_version`.

## [0.1.0] - unreleased

First public version.

### Added

- `finsieve extract FILE --type bank_statement|invoice`: PDF or image in, JSON out.
- Every value carries its source: page, box (fractions of the page) and OCR line text.
- Arithmetic checks: statement reconciliation, running balance, one-of debit/credit; invoice
  line-item sum, subtotal + tax = total, quantity x unit price. Checks report; they never change
  values.
- OCR backends: RapidOCR (default, Apache-2.0) and optional OCRia-1 (user-installed, restrictive
  licence, warns when selected).
- Local models through Ollama structured output, one retry on invalid JSON.
- The CLI checks the Ollama server and model before OCR and explains how to fix either.
- `scripts/bench.py`: seeded synthetic statement and invoice generator and field-level scorer.
- Python 3.10 to 3.13.
