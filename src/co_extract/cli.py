"""python -m co_extract FILE   (FILE can be a pdf, a text file, or - for stdin)

stdout carries the json and nothing else. everything a person might want to read goes to stderr.
exit 0: a result was printed. exit 2: there was nothing to run on.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
from pathlib import Path

from . import pipeline, reader
from .llm import Client, Settings


def _dotenv(path: str | Path) -> None:
    """KEY=VALUE lines. whatever is already in the environment wins."""
    try:
        lines = Path(path).read_text().splitlines()
    except OSError:
        return
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if value[:1] in ("'", '"') and value[:1] in value[1:]:
            value = value[1 : value.index(value[0], 1)]
        else:
            value = re.split(r"\s+#", value, maxsplit=1)[0].strip()  # KEY=value   # a comment
        os.environ.setdefault(key.removeprefix("export ").strip(), value)


def start(env: str | Path = ".env") -> None:
    """before anything else: the settings in .env, and no chatter from the pdf libraries about odd files."""
    for library in ("pdfminer", "pypdf"):
        logging.getLogger(library).setLevel(logging.ERROR)
    _dotenv(env)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="co_extract", description="change order (pdf or text) -> validated json")
    ap.add_argument("file", help="path to a .pdf or .txt, or - to read a pdf or pasted text from stdin")
    ap.add_argument("--detail", action="store_true", help="add _meta: evidence, checks and model usage (same as DETAIL=1)")
    args = ap.parse_args(argv)
    if not args.file.strip():  # make passes FILE through even when it was not given
        print("usage: make extract FILE=<pdf, txt or - for stdin>", file=sys.stderr)
        return 2

    start()
    try:
        doc = reader.load(args.file)
    except OSError as e:  # not there, a folder, no permission
        print(f"cannot read {args.file}: {e.strerror}", file=sys.stderr)
        return 2
    except reader.Unsupported as e:
        print(str(e), file=sys.stderr)
        return 2

    settings = Settings.from_env()
    try:
        result = pipeline.extract(doc, Client(settings) if settings else None)
    except Exception as e:  # whatever broke, the caller still gets valid json and a reason to look
        print(f"error: {type(e).__name__}: {e}", file=sys.stderr)
        result = pipeline.unreadable(f"internal error: {type(e).__name__}", model=settings.model if settings else None)
    detail = args.detail or os.environ.get("DETAIL", "").strip() not in ("", "0")
    print(json.dumps(result.as_dict(detail), indent=2, ensure_ascii=False))
    for line in result.notes:
        print(f"note: {line}", file=sys.stderr)
    for line in result.reasons:
        print(f"review: {line}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
