"""combine the readings of one document into nine fields, each with the evidence behind it.

a reading is what one pass over the document says: the model on the text layer, the model
on the page images, the model on its own transcription of a scan, or the regex rules.
the model only reports text as written. signs, dates and sums are worked out here, the status in approval.py.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal

from . import candidates, evidence, normalize as nz
from .approval import approval
from .tiers import RANK, Field, View, finish, grade, model_sure, pick, worse


@dataclass
class Aux:
    """side facts the checks need."""
    doc_type: str = "change_order"
    count: int = 1
    figures: dict = field(default_factory=dict)     # original_sum, prior_changes, sum_before, sum_after
    amount_direction: str = "not_stated"
    days_kind: str = "not_stated"
    completion: dict = field(default_factory=dict)  # before, after as iso dates
    signatures: list = field(default_factory=list)  # {party, state, date}
    status_clash: bool = False                      # the words say one thing, the signature blocks another
    status_stated: bool = False                     # the page says the status in words; it is not inferred from ink
    subcontract: bool = False                       # contractor and subcontractor sign; no owner line to expect


# ---- what one reading shows -----------------------------------------------------


def _backed(view: View, raw: str | None, quote: str | None, whole: bool = False) -> bool | None:
    """is the value in the part of the view's own source that its quote points at. None: nothing to check.
    the quote only says where to look: a misread value quoted with its own misreading is not on the page."""
    if view.source is None:
        return None
    score, places = evidence.places(quote or raw, view.source)
    return score >= evidence.GROUNDED and any(evidence.holds(raw, there, whole) for there in places)


_NEGATED = re.compile(r"\b(?:no|not|nor|without)\b", re.I)


def _typed(views: list[View], exact: bool) -> str | None:
    """the text layer, when it was typed and not recognised from a picture."""
    return next((v.source for v in views if v.kind == "text"), None) if exact else None


def _shown(view: View, item, typed: str | None) -> list[str]:
    """where this reading saw the value: the stretch of its source the quote points at (the quote
    itself when there is no source to hold it against), else the source lines that carry the value.
    a reading of the picture has no source of its own; `typed` is the text layer of a typed page,
    which shows the words around the figure it read."""
    quote = nz.clean(item.quote)
    source = view.source if view.source is not None else typed
    if quote and source is None:
        return [quote]
    if quote:
        score, there = evidence.locate(quote, source)
        if score >= evidence.GROUNDED:
            return [there]
        return [quote] if view.source is None else []
    raw = evidence.squash(item.raw)
    if not raw or source is None:
        return []
    return [ln for ln in source.splitlines() if raw in evidence.squash(ln)]


_NO_QUOTE = "a value was read but it is not in the document where its quote points"


def _stated(view: View, item, out) -> bool:
    """the reading has something written down for this item, other than "TBD". what is not on the page is dropped."""
    if nz.clean(item.raw) is None or nz.undetermined(item.raw):
        return False
    out.dropped = _backed(view, item.raw, item.quote) is False
    if out.dropped:
        out.notes.append(_NO_QUOTE)
    return not out.dropped


def _no_change(raw: str | None, direction: str) -> bool:
    """"no change", said in words, is a zero. a figure that did not parse is not."""
    return direction == "unchanged" and bool((raw or "").strip()) and not re.search(r"[1-9]", raw)


_BRACKETS_UP = "figure is in parentheses but the wording says increase"
_PLUS_DOWN = "figure carries a plus sign but the wording says decrease"
_SUMS_VS_MARK = "the contract sums and the sign on the figure point opposite ways"
_UP_OR_DOWN = "cannot tell whether the time goes up or down"


def _argues(winners: list) -> bool:
    """the page pulls the sign two ways, or the wording says one thing and no reading saw it that way on its own."""
    if any(n in (_BRACKETS_UP, _PLUS_DOWN, _SUMS_VS_MARK) for m in winners for n in m.notes):
        return True
    return all(any(n.startswith("the wording says") for n in m.notes) for m in winners)


# where a sentence ends, or a figure does and another one begins
_STOP = re.compile(rf"(?<=[.;!?])\s+(?=[A-Za-z($])|(?<=\d[.,;])(?!{nz.OCR_SPACE})\s+(?=\d)")


def _sentence(line: str, raw: str | None) -> str:
    """the sentence of a line that holds the figure. "... a credit of $5.00 to the contract sum.
    It extends the contract time by" argues both ways as a line and says credit about the figure."""
    key = evidence.squash(raw)
    held = [part for part in _STOP.split(line) if key and key in evidence.squash(part)]
    return held[0] if len(held) == 1 else line


def _direction(view: View, item, said: str, typed: str | None) -> tuple[str, str | None]:
    """-> (direction, note). the words next to the figure settle it when they say one thing.
    the model's own call is for what words do not show: a ticked box, a column heading."""
    lines = _shown(view, item, typed)
    if said == "unchanged" or not lines or any(_NEGATED.search(ln) for ln in lines):
        return said, None
    words = {candidates.direction(ln) for ln in lines} - {"not_stated"}
    if "unclear" in words:  # two sentences may share the line
        words = {candidates.direction(_sentence(ln, item.raw)) for ln in lines} - {"not_stated"}
    if len(words) != 1 or "unclear" in words:
        return said, None
    worded = words.pop()
    if said in ("increase", "decrease") and said != worded:
        return worded, f"the wording says {worded}; the model read it as {said[:-1]}ing"
    return worded, None


# ---- plain fields ---------------------------------------------------------------

_CODES = ("contract_number", "change_order_number")


def _simple(name: str, views: list[View], exact: bool, parse, rivals: int = 0) -> Field:
    votes, dropped, notes, cap = [], False, [], None
    for v in views:
        f = getattr(v.reading, name)
        value = parse(f.raw)
        if value is None:
            continue
        if _backed(v, f.raw, f.quote, whole=name in _CODES) is False:  # made up, or tidied beyond recognition
            dropped = True
            notes.append(_NO_QUOTE)
            continue
        votes.append((v, value))
    if rivals > 1:
        notes.append(f"{rivals} different labelled values in the document")
        cap = "B"
    return finish(name, votes, views, exact, dropped=dropped, notes=notes, cap=cap,
                  sure=model_sure(views, lambda r: getattr(r, name).sure))


# "Date: July 6, 2020 Date: February 19, 2021": aia g701-2017 prints the contract date and the change
# order date side by side, and in a text layer they end up on one line under the same label
_PAIR = re.compile(rf"(?P<contract>contract\s+)?date\s*:\s*(?P<a>{candidates.DATE})\s+date\s*:\s*(?P<b>{candidates.DATE})", re.I)
_COLUMNS = re.compile(r"contract\s+information\b.{0,600}?change\s+order\s+information\b", re.I | re.S)
_SECOND = "two dates share a label on that line; took the one under change order information"
_EITHER = "another date shares the label on that line"
_SIGNED_ONLY = "only a signature date; not taken as the change order date"
_BESIDE = "another reading saw this date only beside a signature"
_NOT_ISSUE = "a date was read as the document's, but the page shows it only beside a signature"


def _twins(views: list[View], order: str) -> dict[str, str | None]:
    """dates printed side by side under one label -> {date: the change order's date, or None when the page does not say which is which}."""
    out: dict[str, str | None] = {}
    beside_ink = {nz.date(s.date, order)[0] for v in views for s in v.reading.signatures if s.date}
    for v in views:
        src = v.source or ""
        for m in _PAIR.finditer(src):
            a, b = nz.date(m["a"], order)[0], nz.date(m["b"], order)[0]
            if not a or not b or a == b:
                continue
            if m["contract"] or _COLUMNS.search(src[: m.start()]):
                out[a] = b  # the first one is the contract's
            elif a in beside_ink and b in beside_ink:
                continue    # a row of signature dates, not two dates under one heading
            else:
                out.setdefault(a, None)
                out.setdefault(b, None)
    return out


# who signs, or a mark that somebody did: what a form prints beside a signature date, or over it.
# a public owner signs through an office: "County Commissioner Precinct 1 Date"
_OFFICE = r"commissioner|director|manager|mayor|superintendent|chair(?:man|person)?|president|clerk|judge"
_WHO_SIGNS = re.compile(rf"\b(?:owner|(?:sub)?contractor|architect|engineer|{_OFFICE}|signature|signed|by)\b"
                        rf"|\[(?:signed|blank)\]|/s/", re.I)
# "Date: 06/02/2025 Date: 06/05/2025 Date: ____" and nothing else: the last line of signature blocks set side by side
_DATE_ROW = re.compile(rf"(?:date\s*(?::\s*)?(?:(?:{candidates.DATE}|_+|\[blank\])\s*)?){{2,}}", re.I)


def _in_a_row(lines: list[str], i: int) -> bool:
    """line i is a row of dates and the people who sign are named, side by side too, right over it."""
    return bool(_DATE_ROW.fullmatch(lines[i].strip())) and any(len(_WHO_SIGNS.findall(ln)) > 1 for ln in lines[max(0, i - 2): i])


def _only_signed(view: View, iso: str, order: str, typed: str | None) -> bool:
    """every place the page shows this date is a signature's. a row of dates under the signers says so itself. any
    other place needs a signature the same reading reported with it: no line is left over to be the date of the document.
    a reading of the picture is held against the typed page for the row only: the dates it saw in ink are not in that text,
    so they cannot be counted against its lines."""
    source = view.source if view.source is not None else typed
    if source is None:
        return False
    lines = source.splitlines()
    shown = [i for i, ln in enumerate(lines) for m in re.finditer(candidates.DATE, ln) if nz.date(m.group(), order)[0] == iso]
    if shown and all(_in_a_row(lines, i) for i in shown):
        return True
    if view.source is None:
        return False
    signed = sum(nz.date(s.date, order)[0] == iso for s in view.reading.signatures if s.date)
    return 0 < len(shown) <= signed and all(any(_WHO_SIGNS.search(ln) for ln in lines[max(0, i - 2): i + 1]) for i in shown)


def _date(views: list[View], exact: bool, order: str, order_known: bool) -> Field:
    votes, dropped, notes, assumed, cap = [], False, [], False, None
    beside = set()  # dates a reading found only next to a signature
    twins = _twins(views, order)
    for v in views:
        f = v.reading.date
        iso, guess = nz.date(f.raw, order)
        if iso is None:
            if nz.clean(f.raw) and v.kind != "rules":
                dropped = True
                notes.append("a date was read but could not be parsed")
            continue
        if v.reading.date_kind == "signature":
            beside.add(iso)  # by definition not the change order's date
            continue
        if _only_signed(v, iso, order, _typed(views, exact)):
            beside.add(iso)  # the reading called it the document's date and the page says otherwise
            dropped = True
            notes.append(_NOT_ISSUE)
            continue
        if _backed(v, f.raw, f.quote) is False:
            dropped = True
            notes.append(_NO_QUOTE)
            continue
        assumed = assumed or guess
        if iso in twins:
            if twins[iso]:
                iso, cap = twins[iso], worse(cap, "B")
                notes.append(_SECOND)
            else:
                cap = "C"
                notes.append(_EITHER)
        votes.append((v, iso))
    if beside and not votes and not dropped:
        notes.append(_SIGNED_ONLY)  # a null, and not a doubtful one: we know why there is no date
    elif beside & {iso for _, iso in votes}:
        notes.append(_BESIDE)       # the readings do not agree on what that date is
        cap = "C"
    out = finish("date", votes, views, exact, dropped=dropped, notes=notes, cap=cap, sure=model_sure(views, lambda r: r.date.sure))
    if out.value and assumed and not order_known:
        out.notes.append("numeric date read month first")
    return out


# ---- amount ---------------------------------------------------------------------

_DERIVED = "amount taken from the contract sums; no change line was read"


@dataclass
class _Money:
    view: View
    value: Decimal | None = None
    closes: bool = False   # before + amount = after, to the cent, on figures from this same reading
    mark: int = 0          # the sign the figure carries on the page: brackets, a minus, a plus
    figures: dict = field(default_factory=dict)
    direction: str = "not_stated"   # what the document says, after the wording had its say
    notes: list[str] = field(default_factory=list)
    dropped: bool = False


def _figure(view: View, fig) -> Decimal | None:
    mag, mark = nz.money(fig.raw)
    if mag is None or _backed(view, fig.raw, fig.quote) is False:
        return None
    return -mag if mark < 0 else mag


_LEAD = 24  # enough of the page around a figure to see "... hundred dollars (" in front of it


def _page_marks(view: View, item, mag: Decimal, typed: str | None) -> set[int]:
    """the marks the page puts on this figure where the reading saw it. 0: it stands there bare.
    a reading of the picture has no text of its own; on a typed page the text layer shows what
    stands around the figure it quoted."""
    where = nz.clean(item.quote) or nz.clean(item.raw)
    source = view.source if view.source is not None else typed
    if source is None or not where:
        return nz.marks(where, mag)
    score, places = evidence.places(where, source, wide=_LEAD)
    found = {m for stretch in places for m in nz.marks(stretch, mag)} if score >= evidence.GROUNDED else set()
    return found or (nz.marks(where, mag) if view.source is None else set())


def _money_view(view: View, typed: str | None) -> _Money:
    r = view.reading
    out = _Money(view)
    stated = _stated(view, r.amount, out)
    mag, mark = (None, 0) if out.dropped else nz.money(r.amount.raw)
    if mag is not None:
        # a model may copy the figure without its brackets, or with brackets that only repeat an
        # amount written out in words. the page has the last word on both
        page = _page_marks(view, r.amount, mag, typed)
        if len(page - {0}) == 1:
            mark = (page - {0}).pop()
        elif page == {0} and mark < 0 and nz.money(re.sub(r"[()<>\[\]]", " ", r.amount.raw))[1] == 0:
            mark = 0
    out.mark = mark
    fig = {k: _figure(view, getattr(r, k)) for k in ("original_sum", "prior_changes", "sum_before", "sum_after")}
    out.figures = fig
    before, after = fig["sum_before"], fig["sum_after"]
    if before is None and fig["original_sum"] is not None and fig["prior_changes"] is not None:
        before = fig["original_sum"] + fig["prior_changes"]
    delta = after - before if before is not None and after is not None else None
    direction, reread = _direction(view, r.amount, r.amount_direction, typed)
    out.direction = direction

    if mag is None:
        if not out.dropped and _no_change(r.amount.raw, direction):
            out.value = Decimal(0)
        elif delta is not None:
            out.value = delta
            out.notes.append(_DERIVED)
        elif stated:
            out.dropped = True
            out.notes.append("an amount was read but could not be parsed")
        return out
    if delta is None and after is not None and fig["original_sum"] is not None and abs(after - fig["original_sum"]) == mag:
        # no line for earlier change orders: original + this = new proves something only when it holds
        delta = after - fig["original_sum"]
    if delta is not None and abs(delta) == mag:
        out.value, out.closes = delta, True  # the printed sums settle the sign
        if mark and delta and (mark < 0) != (delta < 0):
            out.notes.append(_SUMS_VS_MARK)
        return out
    # nothing to add up: go by the marks on the figure and the wording
    if reread:
        out.notes.append(reread)
    if direction == "unchanged":
        if mag == 0:
            out.value = Decimal(0)
        else:
            out.dropped = True
            out.notes.append("says the price is unchanged but shows an amount")
    elif mag == 0:
        out.value = Decimal(0)
    elif mark < 0 or direction == "decrease":
        out.value = -mag
        if mark < 0 and direction == "increase":
            out.notes.append(_BRACKETS_UP)
        if mark > 0:
            out.notes.append(_PLUS_DOWN)
    elif mark > 0 or direction == "increase":
        out.value = mag
    elif direction == "unclear":
        out.dropped = True
        out.notes.append("cannot tell an increase from a decrease")
    else:
        out.value = mag
        out.notes.append("no direction stated; read as an increase")
    return out


def _amount(views: list[View], exact: bool) -> tuple[Field, _Money | None]:
    per = [_money_view(v, _typed(views, exact)) for v in views]
    judges = [m for m in per if m.view.kind != "rules"] or per
    closers = [m for m in judges if m.closes]
    pool = closers or [m for m in judges if m.value is not None]
    dropped = any(m.dropped for m in judges)
    sure = model_sure(views, lambda r: r.amount.sure)
    rules = [m for m in per if m not in judges and m.value is not None]
    if not pool:
        out = finish("amount", [(m.view, m.value) for m in rules], views, exact, dropped=dropped,
                     notes=[n for m in judges for n in m.notes], sure=sure)
        return out, None
    value, _, split = pick("amount", [(m.view, m.value) for m in rules + pool], exact)
    winners = [m for m in pool if m.value == value]
    # a reading whose own sums did not close still counts if it read the same figure. the rules are bad at
    # wording, so for them the size is enough, unless they saw brackets or a minus on the page
    agree = {m.view.kind for m in judges if m.value == value}
    agree |= {"rules" for m in rules if abs(m.value) == abs(value) and not (m.mark and (m.value < 0) != (value < 0))}
    notes = [n for m in winners for n in m.notes]
    out = grade("amount", float(value), agree, exact, split=split, labelled=bool(rules), closes=bool(closers),
                dropped=dropped and not closers, notes=notes, cap="C" if _DERIVED in notes else None, sure=sure)
    if _argues(winners):
        out.tier = "D"
    return out, min(winners, key=lambda m: RANK[m.view.kind])


# ---- schedule -------------------------------------------------------------------

_FROM_DATES = "days worked out from the completion dates; no day count was read"


@dataclass
class _Days:
    view: View
    value: int | None = None
    closes: bool = False   # the two completion dates are exactly this many days apart
    completion: dict = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    dropped: bool = False


def _days_view(view: View, order: str, typed: str | None) -> _Days:
    r = view.reading
    out = _Days(view)
    f = r.schedule_impact_days
    stated = _stated(view, f, out)
    n = None if out.dropped else nz.day_count(f.raw)
    out.completion = {k: nz.date(getattr(r, f"completion_{k}").raw, order)[0] for k in ("before", "after")}
    span = nz.days_between(**out.completion)
    direction, reread = _direction(view, f, r.days_direction, typed)
    if reread:
        out.notes.append(reread)
    if n and nz.day_sign(f.raw) < 0:  # "-14 calendar days"
        if direction == "increase":
            out.dropped = True
            out.notes.append(_UP_OR_DOWN)
            return out
        direction = "decrease"

    if n is None:
        if not out.dropped and _no_change(f.raw, direction):
            out.value = 0
        elif span is not None and not stated:
            out.value = span
            out.notes.append(_FROM_DATES)
        elif stated:  # "3 weeks", "five to ten days": something is there and it is not a count of days
            out.dropped = True
            out.notes.append("a time change was read but is not a plain count of days")
        return out
    if n == 0 or direction == "unchanged":
        if n == 0:
            out.value = 0
        else:
            out.dropped = True
            out.notes.append("says the time is unchanged but shows days")
        return out
    if direction == "decrease":
        out.value = -n
    elif direction == "unclear":
        if span is None or abs(span) != n:
            out.dropped = True
            out.notes.append(_UP_OR_DOWN)
            return out
        out.value = span
    else:
        out.value = n
    out.closes = span == out.value and r.days_kind != "working"
    return out


def _days(views: list[View], exact: bool, order: str) -> tuple[Field, _Days | None]:
    per = [_days_view(v, order, _typed(views, exact)) for v in views]
    judges = [d for d in per if d.view.kind != "rules"] or per
    pool = [d for d in judges if d.value is not None]
    dropped = any(d.dropped for d in judges)
    sure = model_sure(views, lambda r: r.schedule_impact_days.sure)
    rules = [d for d in per if d not in judges and d.value is not None]
    if not pool:
        out = finish("schedule_impact_days", [(d.view, d.value) for d in rules], views, exact, dropped=dropped,
                     notes=[n for d in judges for n in d.notes], sure=sure)
        return out, None
    value, agree, split = pick("schedule_impact_days", [(d.view, d.value) for d in rules + pool], exact)
    winners = [d for d in pool if d.value == value]
    closes = any(d.closes for d in winners)
    notes = [n for d in winners for n in d.notes]
    out = grade("schedule_impact_days", value, agree, exact, split=split, labelled=bool(rules), closes=closes,
                dropped=dropped, notes=notes, cap="C" if _FROM_DATES in notes else None, sure=sure)
    if _argues(winners) and not closes:
        out.tier = "D"
    return out, min(winners, key=lambda d: RANK[d.view.kind])


# ---- the whole document ---------------------------------------------------------

_TYPES = ("change_order", "request_or_proposal", "directive", "other")  # from fine to not a change order at all


def resolve(views: list[View], rivals: dict[str, int], exact: bool, plain_text: bool,
            order: str = "mdy", order_known: bool = False) -> tuple[dict[str, Field], Aux]:
    fields: dict[str, Field] = {
        "project_name": _simple("project_name", views, exact, nz.clean),
        "contract_number": _simple("contract_number", views, exact, nz.ident, rivals.get("contract_number", 0)),
        "change_order_number": _simple("change_order_number", views, exact, nz.ident, rivals.get("change_order_number", 0)),
        "date": _date(views, exact, order, order_known),
        "requested_by": _simple("requested_by", views, exact, nz.clean),
        "description": _simple("description", views, exact, nz.clean),
    }
    fields["amount"], money = _amount(views, exact)
    fields["schedule_impact_days"], days = _days(views, exact, order)
    fields["approval_status"], status_view, clash, stated = approval(views, exact, plain_text)

    model = [v for v in views if v.kind != "rules"] or views
    types = [v.reading.document_type for v in model] or ["change_order"]
    # a count the model left out is not a count of one: fall back on the labels in the text
    counted = [v.reading.change_orders_in_file for v in model if "change_orders_in_file" not in v.reading._skipped]
    labelled = [v.reading.change_orders_in_file for v in views if v.kind == "rules"]
    aux = Aux(
        doc_type=max(_TYPES, key=lambda t: (types.count(t), _TYPES.index(t))),  # most readings win; a tie goes to the worse news
        count=max(counted or labelled or [1]),
        figures=money.figures if money else {},
        amount_direction=money.direction if money else "not_stated",
        days_kind=days.view.reading.days_kind if days else "not_stated",
        completion=days.completion if days else {},
        signatures=[
            {"party": s.party, "state": s.state, "date": nz.date(s.date, order)[0]}
            for s in (status_view.reading.signatures if status_view else [])
        ],
        status_clash=clash,
        status_stated=stated,
        subcontract=any(candidates.subcontract(v.source) for v in views),
    )
    return fields, aux
