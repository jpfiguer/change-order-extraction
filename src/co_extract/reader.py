"""load a pdf or pasted text into pages, and render pages for a vision model."""

from __future__ import annotations

import io
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

MAX_PAGES = 6     # a change order is a cover sheet plus backup; the cover decides
MIN_WORDS = 50    # under this, a page that is one big picture has no usable text layer
_TEXT_TYPES = {".txt", ".md", ".text", ""}
_KEYWORDS = (
    "change order", "contract sum", "contract price", "contract amount", "contract time",
    "substantial completion", "approved", "signature", "owner", "contractor",
)


class Unsupported(Exception):
    """not a file type we read."""


@dataclass
class Page:
    number: int
    text: str
    kind: str  # digital | ocr_layer | image


@dataclass
class Doc:
    kind: str  # text | pdf
    pages: list[Page]
    form: dict[str, str] = field(default_factory=dict)
    data: bytes = b""           # the pdf itself, to draw its pages from
    problem: str | None = None  # set when the file opened badly; we still answer, with nulls

    def picked(self) -> list[Page]:
        """the pages worth sending: page one, then the ones that talk most like a change order."""
        most = max_pages()
        if len(self.pages) <= most:
            return self.pages
        first, rest = self.pages[0], self.pages[1:]
        rest = sorted(rest, key=lambda p: (-_score(p), p.number))[: most - 1]
        return [first] + sorted(rest, key=lambda p: p.number)

    @property
    def text(self) -> str:
        """text layer of the picked pages, plus filled-in form fields (extract_text does not see those)."""
        pages = [p for p in self.picked() if p.text.strip()]
        if self.kind == "text":
            return pages[0].text if pages else ""
        parts = [f"--- page {p.number} ---\n{p.text}" for p in pages]
        if self.form:
            parts.append("--- form fields ---\n" + "\n".join(f"{k}: {v}" for k, v in self.form.items()))
        return "\n\n".join(parts)

    @property
    def scanned(self) -> bool:
        return any(p.kind != "digital" for p in self.picked())

    @property
    def text_is_exact(self) -> bool:
        """true when the text was typed, not recognised from a picture, on every page that is read.
        a typed attachment behind a scanned form says nothing about the form."""
        return self.kind == "text" or all(p.kind == "digital" for p in self.picked())

    def images(self) -> list[tuple[str, bytes]]:
        """picked pages as (mime, bytes). scans go out as jpeg, typed pages as png."""
        import pypdfium2 as pdfium

        pdf = pdfium.PdfDocument(self.data)
        try:
            pdf.init_forms()  # without this, filled-in form fields render blank
        except Exception:
            pass
        out = []
        for p in self.picked():
            dpi = 150 if p.kind == "digital" else 200
            img = pdf[p.number - 1].render(scale=dpi / 72, may_draw_forms=True).to_pil().convert("RGB")
            img.thumbnail((2200, 2200))
            buf = io.BytesIO()
            if p.kind == "digital":
                img.save(buf, "PNG")
                out.append(("image/png", buf.getvalue()))
            else:
                img.save(buf, "JPEG", quality=88)
                out.append(("image/jpeg", buf.getvalue()))
        pdf.close()
        return out


def max_pages() -> int:
    """LLM_MAX_PAGES lowers the limit for models with a small context window."""
    try:
        return max(1, min(MAX_PAGES, int(os.environ.get("LLM_MAX_PAGES", MAX_PAGES))))
    except ValueError:
        return MAX_PAGES


def _score(page: Page) -> int:
    t = page.text.casefold()
    return sum(t.count(k) for k in _KEYWORDS) if t.strip() else 1


def load(path: str) -> Doc:
    """a pdf says so in its first bytes, which is all there is to go by on stdin or without an extension."""
    if path == "-":
        suffix, data = "", sys.stdin.buffer.read()
    else:
        suffix, data = Path(path).suffix.lower(), Path(path).read_bytes()
    if suffix == ".pdf" or b"%PDF-" in data[:1024]:
        return _pdf_doc(data)
    if suffix not in _TEXT_TYPES:
        raise Unsupported(f"{suffix} files are not supported; use .pdf, .txt or '-' for stdin")
    text = data.decode("utf-8", errors="replace")  # pasted text comes in whatever encoding the clipboard had
    return _text_doc(text.replace("\r\n", "\n").replace("\r", "\n"))


def _text_doc(text: str) -> Doc:
    return Doc("text", [Page(1, text, "digital")])


def _pdf_doc(data: bytes) -> Doc:
    import pdfplumber

    pages: list[Page] = []
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            for i, page in enumerate(pdf.pages, 1):
                text = page.extract_text() or ""
                pages.append(Page(i, text, _kind(page, text)))
    except Exception as e:  # encrypted, truncated, not really a pdf
        return Doc("pdf", [], data=data, problem=f"could not open pdf: {type(e).__name__}")
    return Doc("pdf", pages, _form_values(data), data)


def _kind(page, text: str) -> str:
    words = len(text.split())
    if not words:
        return "image"
    area = float(page.width) * float(page.height)
    covered = any(float(im["width"]) * float(im["height"]) >= 0.8 * area for im in page.images)
    if not covered:
        return "digital"
    return "image" if words < MIN_WORDS else "ocr_layer"


def _form_values(data: bytes) -> dict[str, str]:
    """filled-in acroform fields. checkboxes come out as checked/unchecked."""
    try:
        import pypdf

        fields = pypdf.PdfReader(io.BytesIO(data)).get_fields() or {}
    except Exception:
        return {}
    out = {}
    for name, f in fields.items():
        v = f.get("/V")
        if v is None or str(v).strip() == "":
            continue
        if f.get("/FT") == "/Btn":
            v = "unchecked" if str(v) in ("/Off", "Off") else "checked"
        out[str(name)] = str(v)
    return out
