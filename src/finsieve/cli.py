"""Command line: ``finsieve extract FILE --type bank_statement|invoice --ocr rapidocr|ocria``."""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence

from finsieve import __version__
from finsieve.documents import check_input
from finsieve.extract import extract
from finsieve.llm import DEFAULT_MODEL, DEFAULT_OLLAMA_URL, ChatModel, LLMError, OllamaChat
from finsieve.ocr import BACKENDS, OcrBackend, OcrError, get_backend
from finsieve.parsing import mask_account
from finsieve.schema import DOC_TYPES, ResultWarning


def _positive_int(text: str) -> int:
    try:
        n = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a whole number") from None
    if n <= 0:
        raise argparse.ArgumentTypeError(f"must be greater than 0, got {n}")
    return n


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="finsieve",
        description="Extract fields from bank statements and invoices, locally. "
        "Output is JSON on stdout. Always verify the output.",
    )
    p.add_argument("--version", action="version", version=f"finsieve {__version__}")
    sub = p.add_subparsers(dest="command", required=True)
    e = sub.add_parser("extract", help="extract one PDF or image")
    e.add_argument("file")
    e.add_argument("--type", required=True, choices=DOC_TYPES, dest="doc_type")
    e.add_argument("--ocr", default="rapidocr", choices=BACKENDS)
    e.add_argument("--model", default=DEFAULT_MODEL, help=f"Ollama model (default {DEFAULT_MODEL})")
    e.add_argument("--ollama-url", default=DEFAULT_OLLAMA_URL)
    e.add_argument("--vision", action="store_true", help="also send page images to the model")
    e.add_argument("--dpi", type=_positive_int, default=200)
    e.add_argument("--max-pages", type=_positive_int, default=20)
    e.add_argument(
        "--monthfirst", action="store_true", help="read 03/05/2026 as 5 March (default: 3 May)"
    )
    e.add_argument("--ocria-url", default=None, help="server for OCRia (default: --ollama-url)")
    e.add_argument("--ocria-model", default="llamaindex/ocria-1")
    e.add_argument("--ocria-transport", choices=("ollama", "llamacpp"), default="ollama")
    e.add_argument("--mask-account", action="store_true", help="mask account number in output")
    e.add_argument("--indent", type=int, default=2)
    e.add_argument("-v", "--verbose", action="store_true", help="progress on stderr")
    return p


def make_ocr(args: argparse.Namespace) -> OcrBackend:
    if args.ocr == "ocria":
        return get_backend(
            "ocria",
            url=args.ocria_url or args.ollama_url,
            model=args.ocria_model,
            transport=args.ocria_transport,
        )
    return get_backend(args.ocr, quiet=not args.verbose)


def make_llm(args: argparse.Namespace) -> ChatModel:
    return OllamaChat(model=args.model, url=args.ollama_url)


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="finsieve: %(message)s",
        stream=sys.stderr,
    )
    extra: list[ResultWarning] = []
    try:
        check_input(args.file)
        llm = make_llm(args)
        # Fail before the (slow) OCR step if the model server is down or the model is missing.
        ensure_ready = getattr(llm, "ensure_ready", None)
        if callable(ensure_ready):
            ensure_ready()
        ocr = make_ocr(args)
        if args.ocr == "ocria":
            from finsieve.ocr.ocria import OCRIA_WARNING

            extra.append(ResultWarning(code="ocr_licence_notice", message=OCRIA_WARNING))
        result = extract(
            args.file,
            args.doc_type,
            ocr,
            llm,
            dpi=args.dpi,
            max_pages=args.max_pages,
            send_images=args.vision,
            dayfirst=not args.monthfirst,
            extra_warnings=extra,
            progress=(lambda m: print(f"finsieve: {m}", file=sys.stderr)) if args.verbose else None,
        )
    except (FileNotFoundError, ValueError) as exc:
        print(f"finsieve: error: {exc}", file=sys.stderr)
        return 2
    except LLMError as exc:
        print(f"finsieve: model error: {exc}", file=sys.stderr)
        return 1
    except OcrError as exc:
        print(f"finsieve: OCR error: {exc}", file=sys.stderr)
        return 1
    if args.mask_account and hasattr(result.data, "account_number"):
        acct = result.data.account_number
        if acct.value:
            acct.value = mask_account(acct.value)
            acct.raw = None
            if acct.source:
                acct.source.text = None
    print(result.model_dump_json(indent=args.indent or None))
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
