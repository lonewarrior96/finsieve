# Security policy

## Supported versions

Only the latest release gets fixes.

## Reporting a vulnerability

Please report security problems privately through
[GitHub security advisories](https://github.com/lonewarrior96/finsieve/security/advisories/new),
not in a public issue. Include steps to reproduce with a synthetic document. You should get a
reply within 7 days.

## What finsieve does with your documents

- Everything runs on your machine. finsieve makes HTTP requests only to the model server you
  point it at (`--ollama-url`, `--ocria-url`; default `127.0.0.1`). It sends that server the OCR
  text and, with `--vision` or the OCRia backend, the page images.
- If you point those URLs at another machine, your document content goes there. Use a host you
  trust, preferably over a private network.
- Output JSON contains the extracted values and the OCR text they came from, which can include
  account numbers and names. `--mask-account` masks the account number in the output; logs never
  print it in full. Treat output files as sensitive as the input documents.
- finsieve does not download models. RapidOCR ships its ONNX models inside its package.
