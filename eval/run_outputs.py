"""run the samples through the pipeline and keep what it prints.

    python eval/run_outputs.py [FILE ...]      default: everything under samples/

outputs/<model>/<name>.json         what `make extract FILE=...` prints for that sample
outputs/<model>/detail/<name>.json  the same run with DETAIL=1: evidence, checks, model usage
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from common import ROOT, make_client, slug

from co_extract import pipeline, reader


def samples() -> list[Path]:
    found = [p for p in sorted((ROOT / "samples").glob("*/*")) if p.suffix.lower() in (".pdf", ".txt")]
    return [p for p in found if p.parent.name != "private"]  # what was sent to us in private stays out of the repo


def main(argv: list[str]) -> int:
    client = make_client()
    if client is None:
        print("LLM_API_KEY is not set. outputs without a model are not worth committing.", file=sys.stderr)
        return 2
    paths = [Path(a) for a in argv] or samples()
    out = ROOT / "outputs" / slug(client.model)
    (out / "detail").mkdir(parents=True, exist_ok=True)
    for i, path in enumerate(paths, 1):
        started = time.monotonic()
        try:
            result = pipeline.extract(reader.load(str(path)), client)
        except Exception as e:
            print(f"[{i}/{len(paths)}] {path.name}: FAILED {type(e).__name__}: {e}", file=sys.stderr, flush=True)
            continue
        for folder, detail in ((out, False), (out / "detail", True)):
            text = json.dumps(result.as_dict(detail), indent=2, ensure_ascii=False)
            (folder / f"{path.stem}.json").write_text(text + "\n")
        state = "review" if result.reasons else "ok"
        print(f"[{i}/{len(paths)}] {path.name}: {state} in {time.monotonic() - started:.0f}s", file=sys.stderr, flush=True)
        for line in result.reasons:
            print(f"    review: {line}", file=sys.stderr, flush=True)
        for line in result.notes:
            print(f"    note: {line}", file=sys.stderr, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
