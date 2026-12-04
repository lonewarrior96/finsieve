# finsieve

[![ci](https://github.com/lonewarrior96/finsieve/actions/workflows/ci.yml/badge.svg)](https://github.com/lonewarrior96/finsieve/actions/workflows/ci.yml)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)

Pull fields out of **bank statements** and **invoices** on your own machine.

finsieve runs OCR on a PDF or image, asks a small local model (through
[Ollama](https://ollama.com)) to fill a fixed JSON schema, then checks the arithmetic. Each
value comes back with the page, box and OCR line it was read from. Each failed check comes back
as a warning. Nothing leaves your computer.

> **Status: v0.1, basic.** It will miss and misread things. Treat every output as a draft and
> check it against the document.

## Quick start

```bash
# 1. Install (Python 3.10+). Until the first release is on PyPI, install from a clone:
pip install -e .

# 2. Get a small local model
ollama pull qwen3.5:4b

# 3. Extract
finsieve extract statement.pdf --type bank_statement > statement.json
finsieve extract invoice.pdf --type invoice
```

If Ollama is not running, or the model is not pulled, finsieve says so before it starts OCR:

```text
$ finsieve extract invoice.pdf --type invoice --model no-such-model:1b
finsieve: model error: model 'no-such-model:1b' is not available in Ollama at http://127.0.0.1:11434. Pull it with `ollama pull no-such-model:1b`, or pick another with --model.
```

Exit codes: `0` success (warnings may still be present), `1` model or OCR error, `2` bad
input or bad options.

## Example output

A real run with `qwen3.5:4b` on `tests/fixtures/synthetic_invoice.pdf` (a made-up invoice),
shortened. The model returned the total as the number `919.8`, so `raw` is `919.8`; `text`
shows what is printed on the page. `bbox` is the box
of the OCR line the value came from, as fractions of the page (x0, y0, x1, y1).

```jsonc
{
  "schema_version": "0.1",
  "document_type": "invoice",
  "file": "synthetic_invoice.pdf",
  "pages": 1,
  "ocr_backend": "rapidocr",
  "model": "qwen3.5:4b",
  "data": {
    "invoice_number": {
      "value": "INV-2026-0042",
      "raw": "INV-2026-0042",
      "source": {
        "page": 1,
        "bbox": [0.0803, 0.0872, 0.7564, 0.1033],
        "text": "From: Bluefinch Design Studio | Invoice no: INV-2026-0042",
        "line_id": "p1-l2"
      }
    },
    "invoice_date": {
      "value": "2026-04-10",
      "raw": "10 Apr 2026",
      "source": { "page": 1, "bbox": [0.0824, 0.1064, 0.7486, 0.1225], "text": "12 Imaginary Lane, Faketown | Invoice date: 10 Apr 2026", "line_id": "p1-l3" }
    },
    "total": {
      "value": "919.8",
      "raw": "919.8",
      "source": { "page": 1, "bbox": [0.6349, 0.3417, 0.9105, 0.3574], "text": "Total due | 919.80", "line_id": "p1-l12" }
    },
    "line_items": [ { "description": {}, "quantity": {}, "unit_price": {}, "amount": {} } ]
    // ... seller, buyer, due_date, currency, subtotal, tax
  },
  "checks": [
    { "name": "line_items_sum", "status": "pass", "message": "line items sum to the subtotal", "details": {} },
    { "name": "invoice_total", "status": "pass", "message": "subtotal + tax equals total", "details": {} },
    { "name": "line_item_arithmetic", "status": "pass", "message": "all 3 line items: quantity x unit price = amount", "details": {} }
  ],
  "warnings": []
}
```

- Amounts are exact decimal strings (`"1234.5"`, `"1234.50"`), never floats; dates are ISO
  8601; currency is a 3-letter code.
  `raw` keeps what the model read. If a value cannot be normalised, `value` is `null` and a
  warning says why.
- Debits and credits are positive numbers in their own fields.
- **bank_statement** fields: `account_holder`, `account_number`, `bank_name`, `period_start`,
  `period_end`, `opening_balance`, `closing_balance`, `currency`, `transactions[]` (`date`,
  `description`, `debit`, `credit`, `balance`).
- **invoice** fields: `seller`, `buyer`, `invoice_number`, `invoice_date`, `due_date`,
  `currency`, `line_items[]` (`description`, `quantity`, `unit_price`, `amount`), `subtotal`,
  `tax`, `total`.

## Checks

| Document | Check | Rule |
|---|---|---|
| Bank statement | `statement_reconciliation` | opening + credits - debits = closing |
| | `running_balance` | each row's balance = previous balance + credit - debit |
| | `row_debit_or_credit` | each row has exactly one of debit or credit |
| Invoice | `line_items_sum` | line amounts add up to the subtotal |
| | `invoice_total` | subtotal + tax = total |
| | `line_item_arithmetic` | quantity x unit price = amount |

Tolerance is 0.01. A check without enough data is `skipped`, never `pass`. A failed check also
appears under `warnings` as `check_failed:<name>`. Checks never change extracted values.

Other warning codes: `unparsed_value`, `missing_source`, `unknown_source_line`, `sign_dropped`,
`model_retry`, `model_invalid_json`, `no_text`, `ocr_licence_notice`.

## Accuracy (synthetic documents only)

<!-- accuracy:start -->
Model `qwen3.5:4b` through Ollama, RapidOCR, default settings, on an Apple-silicon Mac, 20 synthetic documents (`--n 10 --seed 7`):

| Documents | Count | Field accuracy | Fully correct | With a failed check | Mean time |
|---|---|---|---|---|---|
| Bank statements | 10 | 100.0% (825/825) | 10/10 | 0 | 42.7 s |
| Invoices | 10 | 99.6% (273/274) | 9/10 | 1 | 19.4 s |
| All | 20 | 99.9% (1098/1099) | 19/20 | 1 | 31.0 s |

Field accuracy counts every header field and every table cell; table rows are compared by position, so one dropped row counts every later row as wrong. The one error (a
quantity read as 6 instead of 9) was flagged by the `line_item_arithmetic` check.
<!-- accuracy:end -->

These numbers come from clean, digitally generated synthetic PDFs. They are **not** a measure
of accuracy on real statements or invoices, which have scans, stamps, logos and odd layouts and
will score lower. Reproduce them with:

```bash
pip install -e '.[dev]'
python scripts/bench.py make --out bench/synthetic --n 10 --seed 7
python scripts/bench.py run --data bench/synthetic --model qwen3.5:4b
```

## Options

| Option | Default | What it does |
|---|---|---|
| `--type` | required | `bank_statement` or `invoice` |
| `--model` | `qwen3.5:4b` or `$FINSIEVE_MODEL` | Ollama model for extraction |
| `--ollama-url` | `http://127.0.0.1:11434` or `$FINSIEVE_OLLAMA_URL` | Ollama server |
| `--ocr` | `rapidocr` | `rapidocr` or `ocria` (see the licence note below) |
| `--vision` | off | also send page images (for vision models) |
| `--monthfirst` | off | read `03/05/2026` as 5 March instead of 3 May |
| `--mask-account` | off | mask the account number in the output |
| `--dpi`, `--max-pages` | 200, 20 | page rendering |
| `--ocria-model`, `--ocria-url`, `--ocria-transport` | `llamaindex/ocria-1`, `--ollama-url`, `ollama` | OCRia server settings (`ollama` or `llamacpp`) |
| `--indent` | 2 | JSON indent; `0` for one line |
| `-v` | off | progress and OCR engine logs on stderr |

finsieve does not ship a model. Check the licence of the one you choose.

### From Python

```python
from finsieve import OllamaChat, extract, get_backend

result = extract(
    "invoice.pdf",
    "invoice",
    ocr=get_backend("rapidocr"),
    llm=OllamaChat(model="qwen3.5:4b"),
)
print(result.data.total.value, [w.code for w in result.warnings])
```

## How it works

1. **Pages.** PDFs are rendered with pypdfium2; images are read with Pillow.
2. **OCR.** A backend returns text spans with boxes. Spans are grouped into reading lines and
   numbered (`[p1-l7] ...`). Under a table header, empty cells are shown as empty slots so a
   lone amount stays under the right column.
3. **Extraction.** The numbered lines go to the model with a JSON schema (Ollama structured
   output). The model cites a line id for each value; finsieve, not the model, fills in the
   page, box and text from that line.
4. **Validation.** pydantic validates the answer. Invalid JSON gets one retry; if that fails
   too, every field is `null` and a warning says so.
5. **Normalisation and checks**, as above.

## OCR backends

OCR sits behind one small interface (`finsieve.ocr.OcrBackend`: `read_page(image, page) ->
OcrPage`), so adding an engine means writing one class.

**RapidOCR (default).** [RapidOCR](https://github.com/RapidAI/RapidOCR), Apache-2.0, runs on
CPU through ONNX Runtime and is installed with finsieve. It gives a box for every span.

**OCRia-1 (optional, licence restrictions apply).** `--ocr ocria` uses OCRia-1, a 4B
document-to-Markdown model published by LlamaIndex. finsieve **does not bundle or download**
it; you install it yourself:

```bash
ollama pull llamaindex/ocria-1          # or build from the GGUF files on Hugging Face
finsieve extract doc.pdf --type invoice --ocr ocria --ocria-model llamaindex/ocria-1
# llama.cpp server instead of Ollama:
finsieve extract doc.pdf --type invoice --ocr ocria --ocria-transport llamacpp --ocria-url http://127.0.0.1:8080
```

OCRia-1 is released under the **"OCRia-1 Model and Code License"** (`ocria-1-license` on
Hugging Face), a modified OpenRAIL-M licence:
<https://huggingface.co/llamaindex/OCRia-1/blob/main/LICENSE>. It is **not** an open-source
licence in the OSI sense. Its Attachment A restricts use, including (summary only; the licence
text governs):

- no use, beyond personal use or research, by an organisation that had more than USD 2 million
  gross revenue in the prior year or has raised more than USD 2 million;
- no use as, or as part of, a competing document-parsing, OCR or extraction product or
  service, except for research.

You are responsible for checking that your use is allowed. finsieve prints a warning and adds
an `ocr_licence_notice` warning to the result whenever this backend is selected. finsieve's
Apache-2.0 licence does not change the model's licence. OCRia-1 gives no boxes, so `bbox` is
`null` with this backend.

## Limitations

- Basic version. Expect misses and misreads, especially on scans, photos, handwriting,
  multi-column layouts and long multi-page statements.
- Small models can put an amount in the wrong column or copy a value from the wrong line. The
  checks catch some of this, not all.
- Statements listed newest-first fail the running-balance check; it assumes oldest-first.
- Numeric dates are read day-first unless you pass `--monthfirst`.
- `$`, `¥` and other shared symbols are not mapped to a currency code.
- Only the first `--max-pages` pages (default 20) are read.
- Only English-language documents have been tested.

## Privacy

Statements and invoices carry account numbers, names and amounts, so finsieve calls no hosted
API. It talks only to the model server you give it (default `127.0.0.1`). See
[SECURITY.md](SECURITY.md).

## Development

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e '.[dev]'
ruff check . && ruff format --check . && mypy
pytest                              # the model is always mocked; RapidOCR runs for real
python scripts/make_fixtures.py     # regenerate the synthetic test PDFs
```

All test documents are synthetic: every name, bank, company and number is invented. See
[CONTRIBUTING.md](CONTRIBUTING.md).

## Licence

Apache-2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
