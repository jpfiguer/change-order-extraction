"""one value out of the readings of a field, and the tier of the evidence behind it: A to D, or N1 and N2 for a null.
a vote is a pair: a reading, and the value it gives for the field."""

from __future__ import annotations

from dataclasses import dataclass, field

from . import normalize as nz
from .models import Reading

VISUAL = ("image", "transcript")
RANK = {"text": 0, "image": 1, "transcript": 2, "rules": 4}  # whose copy of a value is used when several agree on it


@dataclass
class View:
    kind: str                  # text | image | transcript | rules
    reading: Reading
    source: str | None = None  # the text its quotes must show up in. None: nothing to check against


@dataclass
class Field:
    value: object = None
    tier: str = "N1"
    support: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    sure: float | None = None  # the model's own number. kept as a baseline, never printed as confidence
    dropped: bool = False      # something was read and thrown away


_ORDER = "ABCD"


def tier_for(support: set[str], exact: bool) -> str:
    """A: two readers that cannot share a mistake agree, or the printed sums close.
    B: one solid reader. C: one weak reader. `exact` means the text was typed, not ocr."""
    if "math" in support:
        return "A"
    readers = set()
    if "text" in support:
        readers.add("typed" if exact else "ocr")
    if "rules" in support:
        readers.add("regex" if exact else "ocr")
    if support & set(VISUAL):
        readers.add("vision")
    if len(readers) >= 2:
        return "A"
    if "typed" in readers or set(VISUAL) <= support:
        return "B"
    return "C"


def worse(a: str | None, b: str | None) -> str | None:
    if a is None or b is None:
        return a or b
    return max(a, b, key=_ORDER.index)


def _null_tier(dropped: bool, kinds: set[str], exact: bool) -> str:
    """a null is clean only if someone able to see the whole page looked and found nothing."""
    if dropped or not kinds:
        return "N2"
    if exact and "text" in kinds:
        return "N1"
    twice = set(VISUAL) <= kinds or {"text", "image"} <= kinds
    return "N1" if twice else "N2"


def pick(name: str, votes: list, exact: bool):
    """-> (value, kinds that agree on it, whether two model readings disagree).
    a regex hit never outweighs a reading. all it can do is settle a tie."""
    groups: list[list] = []
    for vote in votes:
        for g in groups:
            if nz.same(name, g[0][1], vote[1]):
                g.append(vote)
                break
        else:
            groups.append([vote])

    def weight(g):
        kinds = {v.kind for v, _ in g}
        w = (4 if exact else 2) * ("text" in kinds) + 2 * ("image" in kinds) + 2 * ("transcript" in kinds)
        w += 0.5 if not exact and "image" in kinds else 0  # on a scan the picture breaks ties
        return w, "rules" in kinds

    def by_model(g):
        return any(v.kind != "rules" for v, _ in g)

    groups.sort(key=weight, reverse=True)
    best = groups[0]
    split = by_model(best) and any(by_model(g) for g in groups[1:])
    rank = lambda vote: 3 if vote[0].kind == "text" and not exact else RANK[vote[0].kind]
    return min(best, key=rank)[1], {v.kind for v, _ in best}, split


def model_sure(views: list[View], get) -> float | None:
    got = [s for v in views if v.kind != "rules" and (s := get(v.reading)) is not None]
    return round(sum(got) / len(got), 3) if got else None


_ASKED_AS = {"approval_status": ("approval", "signatures")}
_SPELT_OUT = ("contract_number", "change_order_number", "date", "amount", "schedule_impact_days")


def _answered(view: View, name: str) -> bool:
    """false when the model left this item out of its reply, which is not the same as saying null."""
    return not any(key in view.reading._skipped for key in _ASKED_AS.get(name, (name,)))


def finish(name, votes, views, exact, *, dropped=False, notes=(), cap=None, sure=None) -> Field:
    """shared tail: pick a value among the votes and grade the evidence behind it."""
    kinds = {v.kind for v in views if v.kind != "rules" and _answered(v, name)}
    if all(v.kind == "rules" for v, _ in votes) and (kinds or not votes):
        # a regex hit on its own does not overrule a model that looked and passed
        if votes:
            notes = [*notes, "a labelled value shows in the text but the model did not take it"]
        return Field(None, _null_tier(dropped or bool(votes), kinds, exact), notes=list(dict.fromkeys(notes)), sure=sure, dropped=dropped)
    value, agree, split = pick(name, votes, exact)
    return grade(name, value, agree, exact, split=split, labelled=any(v.kind == "rules" for v, _ in votes), dropped=dropped,
                 notes=notes, cap=cap, sure=sure)


def grade(name, value, agree: set[str], exact, *, split, labelled, closes=False, dropped=False, notes=(), cap=None, sure=None) -> Field:
    """the value is chosen; grade what stands behind it. agree: the kinds that read the same. split: another
    reading differs. labelled: the rules found a value too. closes: the figures printed around it add up to it."""
    notes = list(dict.fromkeys(notes))
    support = agree | ({"math"} if closes else set())
    if labelled and "rules" not in support:
        notes.append("a labelled value in the text differs")
        # on typed text a label with another value beside it is a second reader saying no
        cap = worse(cap, "C" if exact and name in _SPELT_OUT else "B")
    if split:
        notes.append("readings disagree")
    tier = "D" if split else worse(tier_for(support, exact), cap)
    return Field(value, tier, sorted(support), notes, sure, dropped)
