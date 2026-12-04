# finsieve

Basic, local extraction of fields from **bank statements** and **invoices**.

finsieve reads a PDF or image with OCR, asks a small model running on your own machine (through
[Ollama](https://ollama.com)) to fill a fixed JSON schema, then checks the arithmetic. Every
value comes back with where it was read from, and every failed check comes back as a warning.

> **Status: early and basic.** No accuracy guarantees. Treat every output as a draft and verify
> it against the document before you rely on it.

## Quick start

```bash
# 1. Install (Python 3.11+)
pip install -e .            # from a clone of this repo

# 2. Run a local model with Ollama (any small instruct model; default qwen3.5:4b)
ollama pull qwen3.5:4b

# 3. Extract
finsieve extract statement.pdf --type bank_statement > statement.json
finsieve extract invoice.pdf  --type invoice --ocr rapidocr
```

Useful options:

| Option | Default | What it does |
|---|---|---|
| `--type` | (required) | `bank_statement` or `invoice` |
| `--ocr` | `rapidocr` | `rapidocr` or `ocria` (see licence note below) |
| `--model` | `qwen3.5:4b` or `$FINSIEVE_MODEL` | Ollama model used for extraction |
| `--ollama-url` | `http://127.0.0.1:11434` or `$FINSIEVE_OLLAMA_URL` | Ollama server |
| `--vision` | off | also send page images (for vision models) |
| `--monthfirst` | off | read `03/05/2026` as 5 March instead of 3 May |
| `--mask-account` | off | mask the account number in the output |
| `--dpi`, `--max-pages` | 200, 20 | page rendering |
| `-v` | off | progress on stderr |

Check the licence of whichever model you choose; finsieve does not ship one.

Exit codes: `0` success (warnings may still be present), `1` model server error, `2` bad input.

### From Python

```python
from finsieve import OllamaChat, extract, get_backend

result = extract(
    "invoice.pdf",
    "invoice",
    ocr=get_backend("rapidocr"),
    llm=OllamaChat(model="qwen3.5:4b", url="http://127.0.0.1:11434"),
)
print(result.data.total.value, result.warnings)
```

## How it works

1. **Pages**: PDFs are rendered with pypdfium2; images are read with Pillow.
2. **OCR**: a backend returns text spans with boxes. Spans are grouped into reading lines and
   numbered (`[p1-l7] ...`). Under a table header, empty cells are shown as empty slots so a lone
   amount stays under the right column.
3. **Extraction**: the numbered lines go to the model with a JSON schema for the document type
   (Ollama structured output). The model must cite the line id for each value.
4. **Validation**: the answer is validated with pydantic. Invalid JSON gets one retry with the
   error message; if it fails again, every field is `null` and a warning says so.
5. **Normalisation**: amounts become exact decimal strings, dates ISO 8601, currency a
   3-letter code. Anything that cannot be normalised keeps its `raw` text, gets `value: null`,
   and a warning.
6. **Checks**: arithmetic is checked and reported. Nothing is corrected.

Account numbers are masked (last 4 digits only) in log output.

### Checks

| Document | Check | Rule |
|---|---|---|
| Bank statement | `statement_reconciliation` | opening + credits - debits = closing |
| | `running_balance` | each row's balance = previous balance + credit - debit |
| | `row_debit_or_credit` | each row has exactly one of debit or credit |
| Invoice | `line_items_sum` | line amounts sum to the subtotal |
| | `invoice_total` | subtotal + tax = total |
| | `line_item_arithmetic` | quantity x unit price = amount |

Tolerance is 0.01. A check without enough data is `skipped`, never `pass`. A failed check is
also listed under `warnings`; the extracted values are left exactly as read.

## Result format

```jsonc
{
  "schema_version": "0.1",
  "document_type": "bank_statement",      // or "invoice"
  "file": "statement.pdf",
  "pages": 1,
  "ocr_backend": "rapidocr",
  "model": "qwen3.5:4b",
  "data": {
    "account_number": {
      "value": "0012 3456 7890",          // normalised value, or null
      "raw": "0012 3456 7890",            // what the model returned
      "source": {
        "page": 1,
        "bbox": [0.084, 0.135, 0.29, 0.147],  // x0,y0,x1,y1 as fractions of the page; null if the OCR gives no boxes
        "text": "Account number: | 0012 3456 7890",  // the OCR line it was read from
        "line_id": "p1-l3"
      }
    },
    "opening_balance": { "value": "2500.00", "raw": "2,500.00", "source": { "...": "..." } },
    "transactions": [
      { "date": {...}, "description": {...}, "debit": {...}, "credit": {...}, "balance": {...} }
    ]
    // ... see below for all fields
  },
  "checks": [
    { "name": "statement_reconciliation", "status": "pass", "message": "...", "details": {} }
  ],
  "warnings": [
    { "code": "check_failed:running_balance", "message": "...", "details": {} }
  ]
}
```

Fields:

- **bank_statement**: `account_holder`, `account_number`, `bank_name`, `period_start`,
  `period_end`, `opening_balance`, `closing_balance`, `currency`, `transactions[]` with `date`,
  `description`, `debit`, `credit`, `balance`.
- **invoice**: `seller`, `buyer`, `invoice_number`, `invoice_date`, `due_date`, `currency`,
  `line_items[]` with `description`, `quantity`, `unit_price`, `amount`, then `subtotal`, `tax`,
  `total`.

Amounts are strings (`"1234.50"`) so no precision is lost. Debits and credits are positive
numbers in their own columns.

Warning codes: `check_failed:<check>`, `unparsed_value`, `missing_source`,
`unknown_source_line`, `sign_dropped`, `model_retry`, `model_invalid_json`, `no_text`,
`ocr_licence_notice`.

## OCR backends

OCR sits behind one small interface (`finsieve.ocr.base.OcrBackend`: `read_page(image, page) ->
OcrPage`). Adding a backend means writing one class.

### RapidOCR (default)

[RapidOCR](https://github.com/RapidAI/RapidOCR), Apache-2.0, runs on CPU through ONNX Runtime
and is installed with finsieve. It gives a box for every span.

### OCRia-1 (optional) - licence restrictions apply

`--ocr ocria` uses OCRia-1, a 4B document-to-Markdown model published by LlamaIndex. finsieve
**does not bundle or download** its weights; you install it yourself, for example:

```bash
ollama pull llamaindex/ocria-1          # or build from the GGUF files on Hugging Face
finsieve extract doc.pdf --type invoice --ocr ocria --ocria-model llamaindex/ocria-1
# llama.cpp server instead of Ollama:
finsieve extract doc.pdf --type invoice --ocr ocria --ocria-transport llamacpp --ocria-url http://127.0.0.1:8080
```

**Licence:** OCRia-1 is released under the **"OCRia-1 Model and Code License"**
(`ocria-1-license` on Hugging Face), a modified OpenRAIL-M licence:
<https://huggingface.co/llamaindex/OCRia-1/blob/main/LICENSE>. It is **not** an open-source
licence in the OSI sense. Its Attachment A restricts use, including (summary only; the licence
text governs):

- no use, beyond personal use or research, by an organisation that had more than USD 2 million
  gross revenue in the prior year or has raised more than USD 2 million;
- no use as, or as part of, a competing document-parsing, OCR or extraction product or service,
  except for research.

You are responsible for checking that your use is allowed. finsieve prints a warning to stderr
and adds an `ocr_licence_notice` warning to the result whenever this backend is selected.
finsieve's own Apache-2.0 licence does not change the model's licence. OCRia-1 gives no boxes,
so `source.bbox` is `null` with this backend.

## Why local

- **Documents stay on your machine.** Statements and invoices carry account numbers, names and
  amounts. Nothing here calls a hosted API.
- **No per-page cost** and no rate limits.
- **Inspectable.** Every value points back to the OCR line it came from, so a person can check it.
- **Swappable parts.** OCR engine and model are configuration, not code changes.

## Limits

- Basic version. It will miss fields and misread values, especially on scans, handwriting,
  multi-column layouts, or statements whose tables span many pages.
- Small models can put an amount in the wrong column or copy a value from the wrong line. The
  checks catch some of this, not all of it.
- Statements listed newest-first will fail the running-balance check; it assumes oldest-first.
- Ambiguous numeric dates use day-first unless you pass `--monthfirst`.
- `$`, `¥` and similar shared symbols are not mapped to a currency code.
- Only the first `--max-pages` pages (default 20) are read.
- No guarantees of any kind. Verify outputs before using them for anything that matters.

## Development

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e '.[dev]'
ruff check . && ruff format --check . && mypy
pytest                      # unit tests mock the model; one test runs real RapidOCR
python scripts/make_fixtures.py   # regenerate the synthetic PDFs
```

The fixtures in `tests/fixtures/` are synthetic: every name, bank, company and number is
invented.

## Licence

Apache-2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
