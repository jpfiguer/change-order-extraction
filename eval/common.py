"""what evaluate.py and run_outputs.py start from: the package, the client and the name a model gives its files."""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from co_extract import cli  # noqa: E402
from co_extract.llm import Client, Settings  # noqa: E402


def make_client() -> Client | None:
    """the model that .env or the environment asks for. None: no key."""
    cli.start(ROOT / ".env")
    os.environ.setdefault("LLM_CACHE", str(ROOT / ".cache" / "llm"))  # a rerun, or the second pass of --fit, costs nothing
    settings = Settings.from_env()
    return Client(settings) if settings else None


def slug(model: str) -> str:
    return re.sub(r"[^a-z0-9.]+", "-", model.lower()).strip("-")
