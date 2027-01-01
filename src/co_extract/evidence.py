"""is the quote really in the document, and is the value really in that part of the document."""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

from .normalize import OCR_SPACE

GROUNDED = 0.9  # below this a quote does not count as found

_SWAP = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-", "−": "-", "\u00a0": " "})


def squash(s: str | None) -> str:
    """same folding on both sides of every comparison."""
    s = unicodedata.normalize("NFKC", s or "").translate(_SWAP).casefold()
    return " ".join(s.split())


def _span(q: str, s: str) -> tuple[float, int, int]:
    """-> (how well q matches somewhere in s: 1.0 exact, 0 not there, where the match starts, where it ends)."""
    if not q or not s:
        return 0.0, 0, 0
    i = s.find(q)
    if i >= 0:
        return 1.0, i, i + len(q)
    tight = q.replace(" ", "")
    kept = [k for k, ch in enumerate(s) if ch != " "]
    j = "".join(s[k] for k in kept).find(tight)
    if j >= 0:  # line breaks and pdf spacing
        return 0.98, kept[j], kept[j + len(tight) - 1] + 1
    m = SequenceMatcher(None, s, q, autojunk=False)
    a, b, size = m.find_longest_match(0, len(s), 0, len(q))
    if size < min(6, len(q)):
        return 0.0, 0, 0
    start = max(0, a - b)
    score = SequenceMatcher(None, s[start : start + len(q)], q, autojunk=False).ratio()
    slack = len(q) // 10 + 2  # a near match may sit a few characters off
    return score, max(0, start - slack), start + len(q) + slack


_MANY = 40  # a short quote can be all over a long document


def places(quote: str | None, source: str | None, wide: int = 0) -> tuple[float, list[str]]:
    """-> (score, every stretch of the source the quote matches). the value is then looked for in
    those stretches, not in the quote. each is grown to whole words: a quote that stops at "2024-11"
    must not hide the 7 that follows. `wide` adds characters on both sides: the brackets around a figure."""
    s, q = squash(source), squash(quote)
    score, a, b = _span(q, s)
    if not score:
        return 0.0, []
    spans = [(a, b)]
    if score == 1.0:  # a bare "20" sits in "pw-2023-055" and in "change order no.: 20"
        spans = [m.span() for m in re.finditer(re.escape(q), s)][:_MANY]
    out = []
    for a, b in spans:
        while a > 0 and s[a - 1] != " ":
            a -= 1
        while b < len(s) and s[b] != " ":
            b += 1
        out.append(s[max(0, a - wide) : b + wide])
    return score, out


def locate(quote: str | None, source: str | None) -> tuple[float, str]:
    """-> (score, the first stretch of the source the quote matched)."""
    score, found = places(quote, source)
    return score, found[0] if found else ""


def context(quote: str | None, source: str | None, reach: int) -> tuple[float, str, str, str]:
    """-> (score, what the page has just before the matched stretch, the stretch, what comes after).
    for what a quote may have left out: the "has not been" in front of "approved"."""
    s = squash(source)
    score, a, b = _span(squash(quote), s)
    return score, s[max(0, a - reach) : a], s[a:b], s[b : b + reach]


def find(quote: str | None, source: str | None) -> float:
    return locate(quote, source)[0]


_NUMBER = re.compile(rf"\d(?:[\d,.]|{OCR_SPACE})*")


def _figures(s: str) -> set[str]:
    """every number in a text, written one way: no thousands commas, no padding zeros."""
    out = set()
    for tok in _NUMBER.findall(s):
        tok = re.sub(r"[\s,]", "", tok).rstrip(".")
        if re.fullmatch(r"\d+(?:\.\d+)?", tok):
            whole, _, cents = tok.partition(".")
            tok = (whole.lstrip("0") or "0") + (f".{cents.rstrip('0')}" if cents.rstrip("0") else "")
        out.add(tok)
    return out


def holds(raw: str | None, text: str | None, whole: bool = False) -> bool:
    """is the value in this text. figures are compared number by number, never fuzzily: "45" is
    not in "$12,345.67". whole: a code has to stand there as written, not inside a longer one."""
    r, t = squash(raw), squash(text)
    if not r or not t:
        return False
    if whole:
        as_written = re.escape(r).replace("\\ ", r"\s*")
        return re.search(rf"(?<![a-z0-9])0*{as_written}(?![a-z0-9])", t) is not None
    figures = _figures(r)
    if not figures <= _figures(t):
        return False
    if r in t:
        return True
    if figures and sum(ch.isalpha() for ch in r) < 3:
        return True  # the same figure written another way: "12345.67" for "$12,345.67"
    return find(r, t) >= GROUNDED
