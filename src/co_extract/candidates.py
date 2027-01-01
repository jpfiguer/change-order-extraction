"""a second opinion that needs no model: values that sit right next to a label we know.

used three ways: as extra support for what the model read, to tell a clean null from a
doubtful one, and to give some answer when there is no api key. it only speaks when the
label is unambiguous, and it shuts up when the same label shows two different values.
"""

from __future__ import annotations

import re

from . import normalize as nz
from .models import Reading

# the figure with whatever wraps it, in either order: "($6,724.50)", "$ (6,724.50)", "-$500". ocr may put
# a space after a separator ("3, 180. 00"); normalize decides later whether the whole thing parses
_MONEY = rf"[(<]?\s*[-–−]?\s*\$?\s*[(<]?\s*[-–−]?\s*\d(?:[\d,.]|{nz.OCR_SPACE})*(?<=\d)\s*[)>]?"
# what may sit between a label and its figure. it must not swallow the bracket or minus that belongs to the figure
_GAP = r"(?:[^$\d\n(<–−-]|[-–−]{2,}|[-–−](?!\s*\$?\s*[\d(<])|\((?!\s*[$\d<–−-])[^)\n]*\))*"
DATE = (r"(?:[A-Za-z]{3,9}\.?\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{4}|\d{1,2}(?:st|nd|rd|th)?\s+(?:of\s+)?[A-Za-z]{3,9}\.?\s*,?\s+\d{4}"
        r"|\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}|\d{4}-\d{2}-\d{2})")
_CO = r"change\s+order"
_CODE = r"[A-Za-z0-9][\w./-]*"

_RULES: dict[str, list[str]] = {
    "change_order_number": [
        rf"{_CO}\s*(?:no|number|num|nbr)\b\.?\s*[:#]?\s*(?P<v>[A-Za-z]{{3,12}}\s*\(\s*\d+\s*\)|\d+\s*\(\s*[A-Za-z]{{3,12}}\s*\))",
        rf"{_CO}\s*(?:no|number|num|nbr)\b\.?\s*[:#]?\s*(?P<v>[A-Za-z]{{0,3}}[\s-]{{0,3}}\d[\w-]*)",
        rf"{_CO}\s*#\s*(?P<v>[A-Za-z]{{0,3}}-?\d[\w-]*)",
        r"\bC\.?O\.?\s*(?:no\.?|#)\s*:?\s*(?P<v>\d[\w-]*)",
    ],
    "contract_number": [
        # "W.O. 15-10": a short prefix may stand apart from the part with the digits
        rf"(?:sub)?contract\s*(?:no|number|num|nbr)\b\.?\s*[:#]?\s*(?P<v>(?:[A-Za-z][A-Za-z.]{{0,5}}\s(?=\d))?{_CODE})",
        rf"(?:sub)?contract\s*#\s*:?\s*(?P<v>(?:[A-Za-z][A-Za-z.]{{0,5}}\s(?=\d))?{_CODE})",
    ],
    "project_name": [r"^\s*project(?:\s+name|\s+title)?\s*:\s*(?P<v>\S.*?)\s*$"],
    "requested_by": [r"(?:requested|initiated|originated)\s+by\s*:\s*(?P<v>\S.*?)\s*$"],
    "date": [rf"^\s*(?:{_CO}\s+date|date\s+of\s+issuance|date\s+issued|issue\s+date|date)\s*:\s*(?P<v>{DATE})"],
    "amount": [
        rf"(?:amount\s+of\s+(?:this\s+)?(?:{_CO}|c\.?\s?c\.?\s?o\b\.?)|this\s+{_CO}\s+(?:amount|total)|{_CO}\s+(?:amount|total)"
        rf"|net\s+(?:amount|change)\s+(?:of|by|for)\s+this\s+{_CO}|amount\s+(?:added|deducted|reduced)\s+by\s+this\s+{_CO})"
        rf"(?:\s*\([a-z/ ]{{1,20}}\))?\s*[:.]*\s*(?P<v>{_MONEY})",
        rf"by\s+this\s+{_CO}\s+in\s+the\s+amount\s+of\s*:?\s*(?P<v>{_MONEY})",
        rf"(?:increase|decrease)[sd]?\s+(?:the\s+)?contract\s+(?:sum|price|amount)\s+by\s*:?\s*(?P<v>{_MONEY})",
        rf"contract\s+(?:sum|price|amount)\s+(?:is|will\s+be|shall\s+be)\s+(?:hereby\s+)?(?:increased|decreased)\s+by{_GAP}(?P<v>{_MONEY})",
        rf"total\s+this\s+{_CO}\b{_GAP}(?P<v>{_MONEY})",
    ],
    "original_sum": [rf"original\s+contract\s+(?:sum|price|amount)\b{_GAP}(?P<v>{_MONEY})"],
    "prior_changes": [rf"(?:net\s+change\s+by\s+)?previous(?:ly\s+authorized)?\s+{_CO}s?\b{_GAP}(?P<v>{_MONEY})"],
    "sum_before": [rf"contract\s+(?:sum|price|amount)\s+(?:prior\s+to|before)\s+this\s+{_CO}\b{_GAP}(?P<v>{_MONEY})"],
    "sum_after": [rf"(?:new|revised)\s+contract\s+(?:sum|price|amount)\b{_GAP}(?P<v>{_MONEY})"],
    "schedule_impact_days": [
        r"(?:contract\s+time|time\s+extension|schedule\s+impact)\b[^\n]*?(?P<v>-?\(?\s*\d+\s*\)?\s*(?:calendar|working|business)?\s*days?)",
    ],
}
_COMPILED = {k: [re.compile(p, re.I) for p in v] for k, v in _RULES.items()}
_WORDED = "|".join(f"(?P<{name}>{rx.pattern})" for name, rx in nz.STATUS.items())
_STATUS = re.compile(rf"\b(?:approval\s+)?status\s*:\s*(?:{_WORDED})", re.I)
# up or down, said in words. a word only counts where it governs the figure or the contract sum:
# "a credit of $475.00" and "contract time is reduced" do, "reduced pressure valve: $4,500.00" does not
_DOWN = r"(?:decreas(?:e[sd]?|ing)|deduct(?:s|ed|ion|ive)?|credit(?:s|ed)?|reduc(?:e[sd]?|tion|ing))"
_UP = r"(?:increas(?:e[sd]?|ing)|add(?:s|ed|ition|itional|ing)?|extend(?:s|ed)?|extension)"
_FILL = (r"(?:(?:\s+|\s*[:=,]\s*)(?:of|by|in|to|the|this|that|a|an|amount|sum|total|net|change|order|contract|price"
         r"|time|is|are|was|will|be|shall|hereby|been|has|for))*")
_COUNT = "|".join(nz._ONES + list(nz._TENS))
_FIGURE = rf"(?:[$(<\[+–−-]\s*)*\d|(?:{_COUNT})\b"
_WHAT = r"contract\s+(?:sum|price|amount|value|time|duration)"


def _governs(word: str) -> re.Pattern:
    return re.compile(
        rf"\b{word}\b\)?{_FILL}[\s:=]*(?:{_FIGURE})"                                  # "credit of $475.00", "extended by seven"
        rf"|\d[\d,.]*\s*\)?\s*(?:(?:calendar|working|business|work)\s+)?(?:days?\s+)?{word}\b"  # "$1,200.00 credit", "14 days added"
        rf"|{_WHAT}\s+(?:(?:is|was|will\s+be|shall\s+be|has\s+been)\s+)?(?:hereby\s+)?{word}\b"   # "contract sum will be decreased"
        rf"|\b{word}\s+(?:(?:in|of|to)\s+)?(?:the\s+)?{_WHAT}", re.I)                # "decrease in contract price"


_GOES_DOWN, _GOES_UP = _governs(_DOWN), _governs(_UP)
_ANY_DOWN, _ANY_UP = re.compile(rf"\b{_DOWN}\b", re.I), re.compile(rf"\b{_UP}\b", re.I)
_DATE_LABEL = re.compile(r"\bdate\s*:", re.I)
_CODES = ("change_order_number", "contract_number")
_HELPER = re.compile(r"^\(|\b[A-Z][A-Za-z']*(?: [A-Za-z']+){0,3}:")  # "(Name and address) CONTRACT INFORMATION:" is the form talking
_FOUND = ("project_name", "contract_number", "change_order_number", "date", "requested_by", "amount", "schedule_impact_days")


def _same_as(name: str, value: str) -> str:
    """two hits with this key are one value written twice, not rivals."""
    if name in _CODES:
        return nz.key(name, nz.ident(value))
    return re.sub(r"\W", "", value).casefold()


def direction(line: str) -> str:
    """what the words on a line say about up or down. not_stated unless they say it about the figure."""
    down, up = bool(_GOES_DOWN.search(line)), bool(_GOES_UP.search(line))
    if not (down or up):
        return "unclear" if _ANY_DOWN.search(line) and _ANY_UP.search(line) else "not_stated"
    if (down and up) or (down and _ANY_UP.search(line)) or (up and _ANY_DOWN.search(line)):
        return "unclear"  # a form that prints both options, or a line that argues both ways
    return "decrease" if down else "increase"


# a place to sign: an empty line, a mark, or the words that go with one
_PLACE_TO_SIGN = re.compile(r"/s/|_{5,}|\[(?:signed|blank)\]|\bsignatures?\b|\bsigned\s+by\b|\bby\s*:\s*$", re.I)
_SUB = re.compile(r"\bsub-?contract\s+(?:change\s+order|agreement|no\b|number|#|sum|price|amount|value)"
                  r"|\bsub-?contractor\s*(?::|\(|signature|by\b)", re.I)


_MARK = re.compile(r"\[(signed|blank)\]", re.I)
_PARTY = (("owner", r"\bowner"), ("contractor", r"(?<!sub)contractor"), ("architect", r"architect"), ("engineer", r"engineer"))


def marked_lines(text: str | None) -> list[dict]:
    """"Owner: [blank]" lines -> signature blocks. who signs is read off the label, as far as it says."""
    out = []
    for line in (text or "").splitlines():
        start = 0
        for m in _MARK.finditer(line):
            label = line[start : m.start()]
            party = next((p for p, rx in _PARTY if re.search(rx, label, re.I)), "other")
            out.append({"party": party, "state": m[1].casefold(), "date": None})
            start = m.end()
    return out


def places_to_sign(text: str | None) -> int:
    """how many lines look like one. used to doubt a reading that reports no signature blocks."""
    return sum(bool(_PLACE_TO_SIGN.search(ln)) for ln in (text or "").splitlines())


def subcontract(text: str | None) -> bool:
    """a change order to a subcontract is signed by contractor and subcontractor; there is no owner line to miss."""
    return bool(_SUB.search(text or ""))


def scan(text: str) -> tuple[Reading, dict[str, int]]:
    """-> (a Reading built only from labelled values, how many different values each label showed)."""
    hits: dict[str, dict[str, str]] = {k: {} for k in _COMPILED}
    lines = [ln for ln in (text or "").splitlines() if ln.strip()]
    for line in lines:
        for name, patterns in _COMPILED.items():
            if name == "date" and len(_DATE_LABEL.findall(line)) > 1:
                continue  # "Date: ... Date: ..." on one line is a row of signature dates
            for rx in patterns:
                found = [" ".join(m["v"].split()) for m in rx.finditer(line)]
                for value in found:  # two labelled values on one line are rivals too
                    if name in _CODES and not any(ch.isdigit() for ch in value):
                        continue  # "Contract No. N/A"
                    if name == "project_name" and _HELPER.search(value):
                        continue
                    hits[name].setdefault(_same_as(name, value), (value, line.strip()))
                if found:
                    break

    def one(name: str) -> tuple[str | None, str | None]:
        return next(iter(hits[name].values())) if len(hits[name]) == 1 else (None, None)

    data: dict = {}
    for name in _FOUND:
        raw, quote = one(name)
        data[name] = {"raw": raw, "quote": quote, "sure": None}
    for name in ("original_sum", "prior_changes", "sum_before", "sum_after"):
        raw, quote = one(name)
        data[name] = {"raw": raw, "quote": quote}
    data["description"] = {"raw": None, "quote": None, "sure": None}
    data["completion_before"] = data["completion_after"] = {"raw": None, "quote": None}
    data["amount_direction"] = direction(data["amount"]["quote"] or "")
    data["days_direction"] = direction(data["schedule_impact_days"]["quote"] or "")
    data["days_kind"] = "not_stated"
    data["date_kind"] = "issue" if data["date"]["raw"] else "none"
    status = next((m for m in map(_STATUS.search, lines) if m), None)
    data["approval"] = {"value": status.lastgroup if status else "unknown", "quote": status.group() if status else None, "sure": None}
    data["signatures"] = []
    data["document_type"] = "change_order" if re.search(_CO, text or "", re.I) else "other"
    data["change_orders_in_file"] = max(1, len(hits["change_order_number"]))
    rivals = {name: len(found) for name, found in hits.items()}
    return Reading.model_validate(data), rivals
