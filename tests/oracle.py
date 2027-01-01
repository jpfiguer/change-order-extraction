"""a model that reads perfectly: it copies what the generator printed.

this is how the code around the model gets exercised on every synthetic document without
calling anything. it says nothing about how a real model does.
"""

import synth

from co_extract import evidence
from co_extract.models import lenient_reading

UNKNOWN = {"value": "unknown", "quote": None, "sure": None}
NO_TIME = {"form": "No change in contract time.", "letter": "does not change the contract time", "table": "no change",
           "agency": "None", "sub": "none", "email": "No time extension."}
SAID = {"approved": "so consider it approved", "pending": "Still pending owner sign-off.",
        "rejected": "the owner rejected this change order"}


def _amount(c, kind):
    a = c["amount"]
    if a is None:
        return None, "not_stated"
    if a == 0:
        return "$0.00", "unchanged"
    parens = c.get("clash") or (c["deduct"] == "parens" and c["layout"] in ("form", "table"))
    raw = synth.usd(a, "parens" if parens else "plain")
    if c["layout"] == "agency":
        raw = f"$ {abs(a):,.2f}"
    if c.get("amount_words"):
        raw = f"{synth._dollars(a)} ({synth.usd(a)})"
    if kind == "text" and c.get("ocr_amount"):  # a perfect reader of a wrong text layer reads the wrong figure
        raw = raw.replace(f"{abs(a):,.2f}", c["ocr_amount"])
    return raw, "increase" if a > 0 else "decrease"


def _days(c):
    d, lay = c["days"], c["layout"]
    if d is None:
        return None, "not_stated"
    if d == "tbd":
        return ("To be determined" if lay == "agency" else "TBD"), "not_stated"
    if d == 0:
        return NO_TIME[lay], "unchanged"
    if lay == "email" and not (c.get("plain") or c.get("stacked")):
        return f"{d} more calendar days", "increase"
    count = f"{synth._words(d)} ({d})" if c["days_words"] else str(d)
    return f"{count} {c['days_kind']} days", "increase"


def _sums(c):
    out = dict.fromkeys(("original_sum", "prior_changes", "sum_before", "sum_after"), {"raw": None, "quote": None})
    money = lambda d: {"raw": synth.usd(d, "parens" if d < 0 else "plain"), "quote": None}
    lay = c["layout"]
    if lay in ("form", "table") and c["sums"]:
        out = {"original_sum": money(c["original"]), "prior_changes": money(c["prior"]),
               "sum_before": money(c["before"]), "sum_after": money(c["after"])}
    elif lay == "agency" and c["sums"] and c["amount"] is not None and not c.get("not_a_co"):
        out = {**out, "original_sum": money(c["original"]), "prior_changes": money(c["prior"]), "sum_after": money(c["after"])}
    elif lay == "sub":
        out = {**out, "sum_before": money(c["before"]), "sum_after": money(c["after"])}
    return out


def _approval(c, source):
    if c["stamp"]:
        value, quote = ("rejected", "VOID") if c["stamp"] == "VOID" else ("approved", "APPROVED")
    elif c["status_line"] and c["layout"] == "table":
        value, quote = c["status_line"].lower(), f"Status: {c['status_line']}"
    elif c["status_line"]:
        value, quote = c["status_line"], SAID[c["status_line"]]
    else:
        return UNKNOWN
    if source is not None and evidence.find(quote, source) < evidence.GROUNDED:
        return UNKNOWN  # a perfect reader does not quote what its page does not show
    return {"value": value, "quote": quote, "sure": 0.9}


def perfect(c: dict, kind: str, source: str | None, typed: bool):
    """the reading a flawless model would return for generator case `c`, seen as `kind`."""
    F = lambda raw: {"raw": raw, "quote": None, "sure": 0.95 if raw else None}
    amount, amount_dir = _amount(c, kind)
    days, days_dir = _days(c)
    fmt = {"agency": "us", "sub": "short", "email": "us"}.get(c["layout"], c["date_fmt"])
    done = {"raw": None, "quote": None}, {"raw": None, "quote": None}
    if c["completion"] and isinstance(c["days"], int):
        show = synth.long_date if c["layout"] == "form" else (lambda d: synth.show_date(d, "us"))
        after = c["done_before"] + synth.dt.timedelta(days=c["days"])
        done = {"raw": show(c["done_before"]), "quote": None}, {"raw": show(after), "quote": None}
    sees_ink = kind != "text" or typed  # ink only shows in a picture; pasted text spells a signature out
    return lenient_reading({
        "document_type": "other" if c.get("not_a_co") else "directive" if c.get("directive")
        else "request_or_proposal" if c.get("proposal") else "change_order",
        "change_orders_in_file": 2 if c.get("second") else 1,
        "project_name": F(c["project"]),
        "contract_number": F(c["contract_no"]),
        "change_order_number": F(None if c.get("not_a_co") else c["co_no"]),
        "date": F(synth.show_date(c["date"], fmt) if c["date"] else None),
        "date_kind": "issue" if c["date"] else "none",
        "requested_by": F(c["requested_by"]),
        "description": F(None if c.get("not_a_co") else c["description"]),
        "amount": F(amount), "amount_direction": "increase" if c.get("clash") else amount_dir,
        **_sums(c),
        "schedule_impact_days": F(days), "days_direction": days_dir,
        "days_kind": c["days_kind"] if isinstance(c["days"], int) and c["days"] else "not_stated",
        "completion_before": done[0], "completion_after": done[1],
        "approval": _approval(c, source),
        "signatures": [{"party": p, "state": "signed" if sees_ink and p not in c["unsigned"] else "blank", "date": None}
                       for p, _, _ in synth.signers(c)],
    })


class Oracle:
    """stands in for llm.Client."""

    vision = True

    def __init__(self, c: dict, typed: bool):
        self.c, self.typed, self.asked, self._transcribed = c, typed, [], False

    def read(self, text=None, images=None, transcript=None):
        kind = "image" if images else "transcript" if transcript is not None else "text"
        self.asked.append(kind)
        return perfect(self.c, kind, None if images else (transcript if text is None else text), self.typed)

    def transcribe(self, images):
        self._transcribed = True
        self.asked.append("transcribe")
        rows = [s for page in self.c["drawn"] for *_, s in page]
        ink = [f"{label}: {'[blank]' if p in self.c['unsigned'] else '[signed]'}" for p, label, _ in synth.signers(self.c)]
        return "\n".join(rows + ink)

    def describe(self):
        return {"model": "oracle"}
