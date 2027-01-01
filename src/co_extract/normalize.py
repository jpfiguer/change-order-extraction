"""text as written -> typed values. nothing here guesses: if it does not parse, it is None."""

from __future__ import annotations

import datetime as dt
import re
import unicodedata
from decimal import Decimal
from difflib import SequenceMatcher

# what people write when there is nothing to write
_BLANK = {
    "", "n/a", "na", "n.a.", "none", "nil", "null", "tbd", "t.b.d.", "to be determined",
    "not applicable", "not stated", "not provided", "unknown", "blank",
}


# "TBD (est. 10 days)", "N/A - see contract": still nothing stated
_BLANK_LEAD = re.compile(r"(?:tbd|t\.b\.d\.?|to be determined|n/a|not applicable|none)\s*(?:[(\-–—:;,.]|$)", re.I)


def clean(raw) -> str | None:
    """trim and collapse whitespace. blank-ish strings and empty form lines become None."""
    if raw is None:
        return None
    s = " ".join(unicodedata.normalize("NFKC", str(raw)).split()).strip(" \t:;,")
    if s.casefold() in _BLANK or _BLANK_LEAD.match(s) or not s.strip("_.-–— "):
        return None
    return s


_OPEN = re.compile(r"\b(?:tbd|t\.b\.d|to be determined|not yet determined)\b", re.I)


def undetermined(raw) -> bool:
    """"time extension TBD pending lead times", "price to be determined": the document says it is
    still open, which is an answer and not a value we failed to read. no figure in it."""
    s = str(raw or "")
    return bool(_OPEN.search(s)) and not re.search(r"\d", s)


# ---- money ---------------------------------------------------------------------

# dollars come with two decimals or none. "$12.500" and "$1.2" are not amounts we can stand behind
_NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d\d)?|\d+(?:\.\d\d)?"
# a figure that runs into a letter or a percent sign ("12.5k", "15%") is not an amount we can read
_MONEY = re.compile(
    rf"(?P<pre>[(<\[]?\s*[-–—−+]?\s*\$?\s*[-–—−+]?\s*)(?P<num>{_NUM})"
    rf"(?![\d.,]*\s?%)(?![\d.,]*[A-Za-z])(?P<post>\s*[)>\]]|[-–—−](?![\w$(])|)"
)
_DAYS = r"(?:calendar|working|business|work|consecutive)?\s*days?\b"
# ocr puts a space after a separator: "3, 180. 00". what follows is another number when the cents are already there, when
# it is one digit long or when it counts days: "$5,000.00, 14 copies", "$5,000. 7 copies", "$850, 120 days"
OCR_SPACE = rf"(?<=\d[.,])(?<!\.\d\d[.,])\s+(?=\d\d)(?!\d+[\s-]*(?i:{_DAYS}))"
_GAPPED = re.compile(OCR_SPACE)
_RUN = re.compile(r"\d[\d.,]*\d|\d")
_WHOLE = re.compile(_NUM)
_ZERO_DASH = re.compile(r"\$\s*[-–—−]+")
# an amount written out in words, ending right where the bracket opens: "... Five Hundred Dollars (", "... and 00/100 ("
_SPELLED = re.compile(r"(?:\b(?:dollars?|cents?|hundred|thousand|million)|\d/100)\s*$", re.I)
_SCALED = re.compile(r"\d\s*(?:thousand|million|billion|mm|bn)\b", re.I)  # "$1.2 million" is a round figure, not a sum
_DASH = "-–—−"
MAX_DIGITS = 12


def money(raw) -> tuple[Decimal | None, int]:
    """-> (magnitude, mark). mark is -1 for (x), <x>, -x, x- or x CR, +1 for an explicit plus, 0 if unmarked."""
    s = clean(raw)
    if s is None:
        return None, 0
    if _ZERO_DASH.fullmatch(s):  # "$ -" is how spreadsheets print zero
        return Decimal(0), 0
    s = _GAPPED.sub("", s)
    if _SCALED.search(s) or any(not _WHOLE.fullmatch(run) for run in _RUN.findall(s)):
        return None, 0  # "14.802.01", "234,282,00": a figure we cannot read, so not one we pass on
    hits = [m for m in _MONEY.finditer(s) if not _inside_word(s, m)]
    shaped = [m for m in hits if "$" in m["pre"] or "," in m["num"] or re.search(r"\.\d\d$", m["num"])]
    pool = shaped or hits
    values = {Decimal(m["num"].replace(",", "")) for m in pool}
    if len(values) != 1:  # no figure, or two different ones: not ours to pick
        return None, 0
    value = values.pop()
    if len(str(int(value))) > MAX_DIGITS:
        return None, 0
    m = pool[0]
    return value, _mark(s, m, strict=bool(re.search(r"[A-Za-z]", s[: m.start()])))


def _mark(s: str, m: re.Match, strict: bool) -> int:
    """the sign a figure carries on itself. strict: a dash only counts when it is glued to the
    figure, because in running text "Total - $500" is a separator."""
    pre, post = m["pre"], m["post"]
    wrapped = bool(re.search(r"[(<\[]", pre)) and bool(re.search(r"[)>\]]", post))
    if wrapped and _SPELLED.search(s[: m.start()]):
        wrapped = False  # "Twelve Thousand Dollars ($12,000.00)" repeats the figure, it does not negate it
    dash = re.search(rf"[{_DASH}]\$?\s?$" if strict else rf"[{_DASH}]", pre)
    minus = bool(dash) or post[:1] in tuple(_DASH) or bool(re.match(r"\s*(?:cr|credit)\b", s[m.end():], re.I))
    return -1 if (wrapped or minus) else (1 if "+" in pre else 0)


def marks(text, magnitude: Decimal) -> set[int]:
    """the mark on every figure of this size in a stretch of text. empty: the figure is not in it."""
    s = _GAPPED.sub("", unicodedata.normalize("NFKC", str(text or "")))
    out = set()
    for m in _MONEY.finditer(s):
        if not _inside_word(s, m) and Decimal(m["num"].replace(",", "")) == magnitude:
            out.add(_mark(s, m, strict=True))
    return out


def _inside_word(s: str, m: re.Match) -> bool:
    """skip digits glued to letters, like the 3 in 'RFI3', and the 50 of '$.50'."""
    i = m.start("num")
    return i > 0 and (s[i - 1].isalpha() or s[i - 1] == ".")


# ---- days ----------------------------------------------------------------------

_ONES = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen "
         "nineteen").split()
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_NO_DAYS = re.compile(r"\b(no change|unchanged|none|no (?:time |schedule )?(?:extension|impact)|not (?:changed|affected|impacted))\b")
_RANGE = re.compile(rf"\d+\s*(?:-|–|to|and|or)\s*\d+\s*{_DAYS}")
_BEFORE_DAYS = re.compile(rf"(\d+)\s*\)?\s*{_DAYS}")
# weeks and months are not days, and an estimate is not a count
_NOT_A_COUNT = re.compile(r"\b(?:weeks?|wks?|months?|years?|yrs?|hours?|hrs?|tbd|t\.b\.d|to be determined|est|estimated?"
                          r"|approx\w*|about|roughly)\b|\d\.\d|~")
_MINUS_DAYS = re.compile(rf"(?<![\w.)])[{_DASH}]\d")


def _spelled_out(s: str) -> set[int]:
    """every number written in words. 'twenty one' is 21; 'five to ten' is 5 and 10."""
    out, total, last = set(), None, None
    for w in re.findall(r"[a-z]+", s) + [""]:
        if w in _TENS and last not in ("tens", "ones"):
            total, last = (total or 0) + _TENS[w], "tens"
        elif w in _ONES and (last in (None, "hundred") or (last == "tens" and _ONES.index(w) < 10)):
            total, last = (total or 0) + _ONES.index(w), "ones"
        elif w == "hundred" and last == "ones":
            total, last = total * 100, "hundred"
        elif w == "and" and last == "hundred":
            continue
        else:
            if total is not None:
                out.add(total)
            total, last = None, None
            if w in _TENS:
                total, last = _TENS[w], "tens"
            elif w in _ONES:
                total, last = _ONES.index(w), "ones"
    return out


def day_count(raw) -> int | None:
    """-> a non-negative count. '( 47) Days' is 47, 'Eight (8)' is 8, 'no change' is 0, 'TBD' and '3 weeks' are None."""
    if raw is None:
        return None
    s = unicodedata.normalize("NFKC", str(raw)).casefold().replace(",", "")
    if _NOT_A_COUNT.search(s) or _RANGE.search(s):  # "5 to 10 days" is an estimate, not a count
        return None
    near = {int(n) for n in _BEFORE_DAYS.findall(s)}
    if len(near) == 1:
        return near.pop()
    digits = {int(n) for n in re.findall(r"\d+", s)}
    if len(digits) == 1:
        return digits.pop()
    if digits:
        return None
    if _NO_DAYS.search(s):
        return 0
    words = _spelled_out(s)
    return words.pop() if len(words) == 1 else None


def day_sign(raw) -> int:
    """-1 when the count carries its own minus, as in '-14 calendar days'. brackets do not count: forms print '( 14 ) days'."""
    return -1 if _MINUS_DAYS.search(unicodedata.normalize("NFKC", str(raw or ""))) else 0


# ---- dates ---------------------------------------------------------------------

_MON = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
_D_NUM = re.compile(r"(?<![\d/.-])(\d{1,4})([/.-])(\d{1,2})\2(\d{1,4})(?![\d/-])")
_D_MDY = re.compile(r"\b([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?\s*,?\s+(\d{4})\b")
_D_DMY = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?([A-Za-z]{3,9})\.?\s*,?\s+(\d{4})\b")


def _year(y: str) -> int:
    n = int(y)
    if len(y) <= 2:
        return 2000 + n if n <= 69 else 1900 + n
    return n


def _numeric(a: str, b: str, c: str, order: str):
    """-> (y, m, d, assumed) or None."""
    if len(a) == 4:
        return int(a), int(b), int(c), False
    if len(c) == 3 or len(a) > 2:
        return None
    p, q, y = int(a), int(b), _year(c)
    if p > 12 >= q:
        return y, q, p, False
    if q > 12 >= p:
        return y, p, q, False
    m, d = (p, q) if order == "mdy" else (q, p)
    return y, m, d, p != q


def date(raw, order: str = "mdy") -> tuple[str | None, bool]:
    """-> (iso, assumed). assumed means a numeric date read month-first only because we had to pick."""
    if raw is None:
        return None, False
    s = unicodedata.normalize("NFKC", str(raw))
    found: dict[dt.date, bool] = {}

    def add(y, m, d, assumed=False):
        try:
            found.setdefault(dt.date(y, m, d), assumed)
        except ValueError:
            pass

    for a, _, b, c in _D_NUM.findall(s):
        got = _numeric(a, b, c, order)
        if got:
            add(*got)
    for mon, d, y in _D_MDY.findall(s):
        if mon[:3].casefold() in _MON:
            add(int(y), _MON[mon[:3].casefold()], int(d))
    for d, mon, y in _D_DMY.findall(s):
        if mon[:3].casefold() in _MON:
            add(int(y), _MON[mon[:3].casefold()], int(d))
    if len(found) != 1:
        return None, False
    (day, assumed), = found.items()
    return day.isoformat(), assumed


def date_order(text: str) -> tuple[str, bool]:
    """how this document writes numeric dates, judged by the ones that can only be read one way.

    -> (order, known). 03/25/2026 proves month-first, 25/03/2026 proves day-first.
    with no proof we fall back to month-first, since these are US documents.
    """
    mdy = dmy = 0
    for a, sep, b, c in _D_NUM.findall(text or ""):
        # "Section 15.1.5", "Job No. 24-06-118" and spec section "26.05.19" are not dates
        if len(a) > 2 or len(c) not in (2, 4) or (sep == "." and len(c) != 4):
            continue
        p, q = int(a), int(b)
        if not (1 <= p <= 31 and 1 <= q <= 31 and 1990 <= _year(c) <= 2100):
            continue
        if p > 12 >= q:
            dmy += 1
        elif q > 12 >= p:
            mdy += 1
    if dmy and not mdy:
        return "dmy", True
    return "mdy", bool(mdy) and not dmy


def days_between(before: str | None, after: str | None) -> int | None:
    """calendar days from one iso date to another, negative when it moves back. None unless both are there."""
    if not (before and after):
        return None
    return (dt.date.fromisoformat(after) - dt.date.fromisoformat(before)).days


# ---- status --------------------------------------------------------------------

_OK = r"(?:approved|accepted|authorized|executed|signed)"
# the words for each status: on a status line, in a sentence of the page, in a model's answer. order matters:
# "not approved" is a rejection, "not yet approved" and "has not been approved" are still pending
STATUS = {
    "rejected": re.compile(r"\b(?:reject\w*|void\w*|denied|declined|cancell?ed|withdrawn|disapproved"
                           r"|not\s+(?:approved|accepted|authorized))\b", re.I),
    "pending": re.compile(rf"\b(?:(?:pending|awaiting)(?:\s+approval)?|not\s+yet(?:\s+been)?(?:\s+{_OK})?"
                          rf"|(?:has|have|is|was)\s+not\s+been\s+{_OK}|not\s+(?:signed|executed)|unsigned|unexecuted"
                          r"|under\s+review|in\s+review|draft|for\s+approval|request(?:s|ed|ing)?\s+approval"
                          r"|approval\s+requested)\b", re.I),
    "approved": re.compile(r"\b(?:approved|accepted|authorized|executed)\b", re.I),
}


def status(said: str) -> str | None:
    """the status these words name, when they say that and nothing else. "approved with conditions" is not ours to round up."""
    return next((name for name, words in STATUS.items() if words.fullmatch(said)), None)


# ---- names, numbers and codes --------------------------------------------------


def ident(raw) -> str | None:
    """a number or code as written, minus the label. 'Eight (8)' and '8 (Eight)' -> '8', 'No. 003' -> '003'."""
    s = clean(raw)
    if s is None:
        return None
    spelled = re.fullmatch(r"[A-Za-z][A-Za-z\- ]*\(\s*(\d+)\s*\)", s)
    if spelled:
        return spelled.group(1)
    other_way = re.fullmatch(r"(\d+)\s*\(\s*([A-Za-z][A-Za-z\- ]*?)\s*\)", s)  # "1 (One)", but not "3 (rev)"
    if other_way and all(w in _ONES or w in _TENS or w == "hundred" for w in re.split(r"[\s-]+", other_way.group(2).casefold())):
        return other_way.group(1)
    s = re.sub(r"^(?:no|nos|number|num|nbr)(?:[.:#]|\s)+\s*", "", s, flags=re.I)
    s = re.sub(r"^#\s*", "", s)
    return clean(s)


def _tokens(v) -> list[str]:
    return re.findall(r"[a-z0-9]+", str(v).casefold())


_CO_PREFIX = ("co", "cco", "sco", "changeorder", "changeorderno", "no", "number")  # the label, not a series


def _code(v) -> list[str]:
    """letters and digits in runs, zeros stripped: 'CO003' and 'CO-003' read alike, '20241-17' and '2024-117' do not."""
    out: list[str] = []
    for t in re.findall(r"[a-z]+|\d+", str(v).casefold()):
        if t.isdigit():
            out.append(t.lstrip("0") or "0")
        elif out and out[-1].isalpha():
            out[-1] += t
        else:
            out.append(t)
    return out


def key(field: str, v):
    """a loose key to answer 'do these two readings mean the same thing'."""
    if v is None:
        return None
    if field in ("change_order_number", "contract_number"):
        parts = _code(v)
        if field == "change_order_number" and len(parts) > 1 and parts[0] in _CO_PREFIX:
            parts = parts[1:]
        return "-".join(parts)
    if field in _WORDY:
        return " ".join(_tokens(v))
    if field == "amount":
        return Decimal(str(v)).quantize(Decimal("0.01"))
    return v


_WORDY = ("project_name", "requested_by", "description")
# words that tell two things apart on their own: "Phase 2"/"Phase 3", "Building A"/"Building B", "North"/"South"
_TELLING = set(_ONES) | set(_TENS) | set("i ii iii iv v vi vii viii ix x first second third north south east west".split())


def _telling(t: str) -> bool:
    return len(t) == 1 or t in _TELLING or any(ch.isdigit() for ch in t)


def _misspelt(t: str, others: set[str]) -> bool:
    return any(abs(len(t) - len(u)) <= 2 and SequenceMatcher(None, t, u).ratio() >= 0.8 for u in others)


def _title_left_off(a, b) -> bool:
    """'Tom Gallagher' against 'Tom Gallagher, Project Engineer': the same person without the title.
    the other way round, a title without its name, is not the same answer."""
    short, long = sorted((" ".join(str(v).casefold().split()) for v in (a, b)), key=len)
    return len(_tokens(short)) >= 2 and long.startswith(short) and bool(re.match(r"\s*[,;(/|\-–—]", long[len(short):]))


def _lined_up(short: list[str], long: list[str]) -> tuple[list[str], list[str]] | None:
    """-> (words of short with no partner, the words of long they sit against). None when short
    is not one stretch of long: its words may all be there and still be scattered over a page."""
    blocks = [b for b in SequenceMatcher(None, short, long, autojunk=False).get_matching_blocks() if b.size]
    if not blocks:
        return None
    first, last = blocks[0], blocks[-1]
    start = max(0, first.b - first.a)
    end = min(len(long), last.b + last.size + len(short) - (last.a + last.size))
    if end - start > 1.25 * len(short) + 1:
        return None
    hit_a = {i for b in blocks for i in range(b.a, b.a + b.size)}
    hit_b = {j for b in blocks for j in range(b.b, b.b + b.size)}
    return [t for i, t in enumerate(short) if i not in hit_a], [long[j] for j in range(start, end) if j not in hit_b]


_CUT = 8  # a cut of the other answer, not a sentence against the page it came from


def same(field: str, a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    ka, kb = key(field, a), key(field, b)
    if ka == kb:
        return True
    if field not in _WORDY:
        return False
    # one may be a shorter cut of the other ("name" against "name and address"). the shorter one
    # has to be one stretch of the longer one, give or take an ocr slip in a plain word
    short, long = sorted((ka.split(), kb.split()), key=len)
    if len(set(short)) < (4 if field == "description" else 2) or len(long) > _CUT * len(short):
        return False
    lined_up = _lined_up(short, long)
    if lined_up is None:
        return False
    stray, against = lined_up
    if len(stray) > 0.2 * len(short) or any(_telling(t) or not _misspelt(t, set(against)) for t in stray):
        return False
    return field != "requested_by" or len(short) >= 0.75 * len(long) or _title_left_off(a, b)
