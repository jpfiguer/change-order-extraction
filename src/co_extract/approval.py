"""is it approved. the words of the page against its signature blocks, and approved only when nothing says otherwise."""

from __future__ import annotations

import re

from . import candidates, evidence, normalize as nz
from .tiers import VISUAL, Field, View, finish, model_sure

_LEVEL = {"rejected": 0, "pending": 1, "approved": 2}
_REACH = 60  # characters of the page looked at on each side of the quote
_SENTENCE = re.compile(r"[.;!?]\s")
# "not valid until approved by the owner" states a condition, not a status
_NOT_YET = re.compile(r"\b(?:until|unless|if|when|once|upon|after|before|will\s+be|to\s+be|shall\s+be|must\s+be|subject\s+to"
                      r"|requires?|needs?)\b"
                      r"[^.;]{0,40}?\b(?:approv|accept|authoriz|execut)\w*", re.I)
_AUX = re.compile(r"\b(?:was|were|is|are|been|hereby|duly)\s+$", re.I)
_DATED = re.compile(r"\s+by\b[^:_]{0,60}?(?:\bon\b|\d)", re.I)
_CLASH = "the stated status and the signature blocks do not match"
_NOT_SAID = "a status was read but the quoted words do not state one"
_MISREAD = "the words on the page do not say what the model read in them"
_UNMARKED = "the transcription's own marks do not back the signatures read from it; they were not counted"
_UNREPORTED = "signature lines show in the text but no signature blocks were reported"
_EMPTY_LINE = "the transcription has no marks to back its signatures; the empty line read from it still counts"
_OPEN = "the line that heads the approval shows no signature and no date"
_NO_PLACE = "signatures were read from typed text that shows no place to sign; they were not counted"
_EMPTY_TYPED = "the typed text shows no place to sign; the empty line read from it still counts"
_DOUBTS = (_OPEN, _EMPTY_LINE, _EMPTY_TYPED)
_NO_DATE = re.compile(r"\b(?:Date|DATE)\s*:?[\s_]*(?i:\[blank\])?\s*$")  # the label of an empty slot, not "... the completion date"


def _is_label(text: str, m: re.Match) -> bool:
    """"Approved by:" and "Approved: ____" head a signature line. "was approved by the board on march 3" does not."""
    after = text[m.end() :]
    if re.match(r"\s*:", after):
        return True
    if not re.match(r"\s+by\b", after):
        return False
    return not (_AUX.search(text[: m.start()]) or _DATED.match(after))


def _named(text: str, start: int, end: int) -> tuple[list[str], list[str]]:
    """the statuses a stretch of the page names -> (in the quoted part, around it), denials first.
    a phrase that begins before the quote and runs into it belongs to the quote: the "not" in
    front of a quoted "approved"."""
    inside, outside = [], []
    for status, rx in nz.STATUS.items():
        hits = list(rx.finditer(text))
        for m in hits:
            one_word = len(m.group().split()) == 1
            if not (one_word and status != "pending" and _is_label(text, m)):
                where = inside if m.end() > start and m.start() < end else outside
                if status not in where:
                    where.append(status)
        for m in hits:  # blank it, so the "approved" inside "not approved" is not counted again
            text = text[: m.start()] + " " * (m.end() - m.start()) + text[m.end() :]
    return inside, outside


def _said(view: View) -> str | None:
    """a status stated in words. the words are read off the page, not off the model's copy of them."""
    a = view.reading.approval
    quote = nz.clean(a.quote)
    if not quote or quote.endswith(":"):
        return None
    lead, there, tail = "", evidence.squash(quote), ""
    if view.source is not None:
        score, lead, there, tail = evidence.context(quote, view.source, _REACH)
        if score < evidence.GROUNDED:
            return None
        lead, tail = _SENTENCE.split(lead)[-1], _SENTENCE.split(tail + " ")[0]  # the sentence it sits in
    text, start, end = lead + there + tail, len(lead), len(lead) + len(there)
    inside, outside = _named(text, start, end)
    if "approved" in inside and any(m.end() > start and m.start() < end for m in _NOT_YET.finditer(text)):
        inside.remove("approved")  # a condition, not a status
    if not inside:
        return None
    options = set(inside) | set(outside)
    if len(options) > 1:
        # a form that prints its options. which one is ticked only shows in a picture
        return a.value if view.kind in VISUAL and a.value in options else None
    if a.value == "unknown" or _LEVEL[inside[0]] < _LEVEL[a.value]:
        return inside[0]  # the page is plainer, or less approved, than the model's answer
    return a.value if inside[0] == a.value else None


def _by_signatures(view: View) -> tuple[str | None, str | None]:
    """-> (status, problem) from the signature blocks alone."""
    sigs = view.reading.signatures
    if not sigs:
        return None, None
    if any(s.state == "unclear" for s in sigs):
        return None, "a signature cannot be made out"
    everyone = all(s.state == "signed" for s in sigs)
    # one contractor signature is an offer, not an approval
    if everyone and (len(sigs) > 1 or sigs[0].party == "owner"):
        return "approved", None
    return "pending", None


def _left_open(source: str | None) -> bool:
    """the transcription shows the place where the approval is signed, with no mark and an empty
    date. the signatures a reading listed may all be there and this one still missing."""
    lines = (source or "").splitlines()
    for i, ln in enumerate(lines):
        if not any(_is_label(ln, m) for m in nz.STATUS["approved"].finditer(ln)):
            continue
        block = lines[i : i + 4]
        empty = next((k for k, b in enumerate(block) if _NO_DATE.search(b)), None)
        # one line more: the mark may sit under a row of labels
        if empty is not None and not any("[signed]" in b.casefold() for b in block[: empty + 2]):
            return True
    return False


def sees_ink(view: View) -> bool:
    """a text layer cannot show ink. typed text shows a signature only where it has a place to sign
    (a line, /s/, a label): the name under an email is not one. a transcription shows it only through
    the marks the transcriber left, so a reading that reports more signatures than marks made them up."""
    if view.kind == "rules":
        return False
    if view.kind == "text":
        return candidates.places_to_sign(view.source) > 0
    if view.kind != "transcript":
        return True
    src = (view.source or "").casefold()
    signed = sum(s.state == "signed" for s in view.reading.signatures)
    return ("[signed]" in src or "[blank]" in src) and signed <= src.count("[signed]")


def _status(view: View, ink: bool) -> tuple[str | None, list[str], bool]:
    """-> (status, notes, clash)."""
    said, claimed = _said(view), view.reading.approval.value
    notes = [_MISREAD] if said and claimed not in ("unknown", said) else []
    if said == "rejected":
        return "rejected", notes, False
    by_sig, problem = _by_signatures(view) if ink else (None, None)
    if problem:
        return None, [problem], False
    if by_sig == "pending" and said == "approved" and all(s.state == "signed" for s in view.reading.signatures):
        by_sig = None  # one signature was not enough to call it approved, and it is nothing against the page saying so
    # a signature needs ink, or a place to sign, behind it. an empty line is a doubt either way
    blank = not ink and any(s.state == "blank" for s in view.reading.signatures)
    if view.kind == "transcript" and blank:
        by_sig, notes = "pending", notes + [_EMPTY_LINE]
    elif view.kind == "text" and blank and said != "pending":  # when the words say pending the line adds nothing
        by_sig, notes = "pending", notes + [_EMPTY_TYPED]
    elif view.kind == "transcript" and by_sig != "pending" and _left_open(view.source):
        by_sig, notes = "pending", notes + [_OPEN]
    if by_sig and said and by_sig != said:
        return "pending", [_CLASH] + [n for n in notes if n in _DOUBTS], True  # approved only when nothing on the page says otherwise
    if said is None and claimed != "unknown":
        if by_sig is None:
            return None, [_NOT_SAID], False   # the model saw a status that we cannot stand behind
        if _LEVEL[claimed] < _LEVEL[by_sig]:
            return "pending", [_NOT_SAID], True  # it saw something against, even if it could not quote it
    return by_sig or said, notes, False


def approval(views: list[View], exact: bool, plain_text: bool) -> tuple[Field, View | None, bool, bool]:
    """-> (the field, the reading its signatures are taken from, words against blocks, the page states the status)."""
    visual = [v for v in views if v.kind in VISUAL]
    text = [v for v in views if v.kind == "text"]
    rules = [v for v in views if v.kind == "rules"]
    # ink only shows in a picture. the text layer decides on signatures when it is all there is
    judges = visual or text or rules
    votes, notes, clash, dropped, cap = [], [], False, False, None
    for v in judges:
        ink = sees_ink(v)
        status, why, bad = _status(v, ink)
        if v.reading.signatures and not ink and not set(_DOUBTS) & set(why):
            why = why + ([_UNMARKED] if v.kind == "transcript" else [_NO_PLACE] if v.kind == "text" else [])
        if _EMPTY_TYPED in why:
            cap = "C"
        notes += why
        clash = clash or bad
        dropped = dropped or (status is None and bool(why))
        if status:
            votes.append((v, status))
    agreed = votes[0][1] if votes and all(s == votes[0][1] for _, s in votes) else None
    # the readers that cannot see ink still read words: a status line, a note that it was rejected
    worded = [(v, s) for v in text + rules if v not in judges and (s := _said(v))]
    against = {s for _, s in worded} - {agreed} if votes else set()
    if agreed:
        votes += [(v, s) for v, s in worded if s == agreed]
    elif not votes:
        votes = worded
    if not visual and text and not plain_text and any(v.reading.signatures for v in text):
        notes.append("signatures judged from the text layer only")
        cap = "C"
    out = finish("approval_status", votes, views, exact, dropped=dropped, notes=notes, cap=cap,
                 sure=model_sure(views, lambda r: r.approval.sure))
    named = {s for _, s in votes} | against
    if out.value is not None and len(named) > 1:
        out.value = min(named, key=_LEVEL.get)  # approved only when nothing on the page says otherwise
        out.support = sorted({v.kind for v, s in votes + worded if s == out.value})
        out.tier = "D"
    if against and out.value is not None:
        clash = True
        out.notes.append(_CLASH)
    if (clash or _MISREAD in notes) and out.value is not None:
        out.tier = "D"
    if out.value is None and out.tier == "N1" and any(candidates.places_to_sign(v.source) for v in views):
        out.tier = "N2"
        out.notes.append(_UNREPORTED)
    source = next((v for v, s in votes if s == out.value and v in judges), None)
    stated = out.value is not None and any(s == out.value and _said(v) == out.value for v, s in votes)
    return out, source, clash, stated
