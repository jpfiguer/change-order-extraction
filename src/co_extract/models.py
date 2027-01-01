"""data shapes: what we ask the model for, and what we print."""

from __future__ import annotations

import re
from typing import Annotated, Any, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr

from . import normalize as nz

FIELDS = (
    "project_name",
    "contract_number",
    "change_order_number",
    "date",
    "requested_by",
    "description",
    "amount",
    "schedule_impact_days",
    "approval_status",
)

Direction = Literal["increase", "decrease", "unchanged", "unclear", "not_stated"]


# ---- what the model returns -------------------------------------------------
# everything is text as written plus the line it came from. no maths, no dates
# parsed, no signs applied. every key is required so the schema works in strict
# mode on providers that have one.


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Found(_Strict):
    raw: str | None = Field(description="the value exactly as written; null if the document does not state it")
    quote: str | None = Field(description="the shortest verbatim line or phrase that contains it")
    sure: float | None = Field(description="your own 0-1 estimate that raw is right")


class Figure(_Strict):
    raw: str | None = Field(description="exactly as written, with any $ ( ) or minus sign")
    quote: str | None = Field(description="the verbatim line it sits on")


class Signature(_Strict):
    party: Literal["owner", "contractor", "architect", "engineer", "other"]
    state: Literal["signed", "blank", "unclear"]
    date: str | None = Field(description="date written next to this signature, as written")


class Approval(_Strict):
    value: Literal["approved", "pending", "rejected", "unknown"]
    quote: str | None = Field(description="explicit status text or stamp, verbatim; null if there is none")
    sure: float | None = Field(description="your own 0-1 estimate")


class Reading(_Strict):
    document_type: Literal["change_order", "request_or_proposal", "directive", "other"]
    change_orders_in_file: int = Field(description="how many separate change orders this file holds")
    project_name: Found
    contract_number: Found
    change_order_number: Found
    date: Found
    date_kind: Literal["issue", "effective", "signature", "other", "none"]
    requested_by: Found
    description: Found
    amount: Found
    amount_direction: Direction
    original_sum: Figure
    prior_changes: Figure
    sum_before: Figure
    sum_after: Figure
    schedule_impact_days: Found
    days_direction: Direction
    days_kind: Literal["calendar", "working", "not_stated"]
    completion_before: Figure
    completion_after: Figure
    approval: Approval
    signatures: list[Signature]

    _skipped: set = PrivateAttr(default_factory=set)   # keys missing from the reply, see lenient_reading


def _strict(node: Any) -> Any:
    """strip what strict structured outputs reject (titles, defaults) from a pydantic schema."""
    if isinstance(node, dict):
        node = {k: _strict(v) for k, v in node.items() if k not in ("title", "default")}
        if node.get("type") == "object":
            node["required"] = list(node.get("properties", {}))
            node["additionalProperties"] = False
    elif isinstance(node, list):
        node = [_strict(v) for v in node]
    return node


def reading_schema() -> dict:
    return _strict(Reading.model_json_schema())


# a reply that was not held to the schema by the endpoint can come back in any shape.
# the shape is forgiven. an answer outside the options it was given becomes the option
# that means "could not tell", never the convenient one.
_UNSURE = {
    "document_type": "other", "date_kind": "other", "days_kind": "not_stated",
    "amount_direction": "unclear", "days_direction": "unclear",
    "value": "unknown", "party": "other", "state": "unclear",
}
_MISSING = {
    "document_type": "change_order", "date_kind": "none", "days_kind": "not_stated",
    "amount_direction": "not_stated", "days_direction": "not_stated",
    "value": "unknown", "party": "other", "state": "unclear",
}


# words that answer "what is the status" but do not state one when a page says them. the rest are in normalize.STATUS,
# and anything in neither stays "could not tell"
_ANSWERS = {"approve": "approved", "signed": "approved", "open": "pending"}


def _option(model, name: str, got: Any) -> str:
    if got is None:
        return _MISSING[name]
    words = re.sub(r"[^a-z]+", " ", str(got).lower()).strip()
    said = words.replace(" ", "_")
    if model is Approval:
        said = nz.status(words) or _ANSWERS.get(words, said)
    return said if said in get_args(model.model_fields[name].annotation) else _UNSURE[name]


def _text(got: Any) -> str | None:
    if isinstance(got, bool) or not isinstance(got, (str, int, float)):
        return None
    return str(got)


def _zero_to_one(got: Any) -> float | None:
    if isinstance(got, bool) or not isinstance(got, (int, float)):
        return None
    return float(got) if 0 <= got <= 1 else None


_RAW_KEYS = ("raw", "value", "text", "content", "answer")


def _item(got: Any, sure: bool) -> tuple[dict, bool]:
    """-> (the item, whether the reply really answered it)."""
    if got is None or isinstance(got, (str, int, float)):
        got = {"raw": got}  # a bare "$5.00" where an object was asked for
    if not isinstance(got, dict):
        got = {}            # a list, or anything else we cannot read an answer from
    named = next((k for k in _RAW_KEYS if k in got), None)
    out = {"raw": _text(got.get(named)) if named else None, "quote": _text(got.get("quote"))}
    return ({**out, "sure": _zero_to_one(got.get("sure"))} if sure else out), named is not None


def _count(got: Any) -> int | None:
    """2, "2" and 2.0 are all two change orders. None: not a count."""
    if isinstance(got, bool):
        return None
    if isinstance(got, str) and got.strip().isdigit():
        got = int(got.strip())
    if isinstance(got, float) and got.is_integer():
        got = int(got)
    return got if isinstance(got, int) and got >= 0 else None


def _signature(got: Any) -> dict:
    if isinstance(got, (list, tuple)) and len(got) == 2:
        got = {"party": got[0], "state": got[1]}  # {"owner": "blank"} came in as a mapping
    if not isinstance(got, dict):
        got = {}  # an entry we cannot read still counts as a block, with an unknown state
    return {"party": _option(Signature, "party", got.get("party")), "state": _option(Signature, "state", got.get("state")),
            "date": _text(got.get("date"))}


def lenient_reading(data: dict) -> Reading:
    """build a Reading out of whatever came back. raises ValueError if nothing in it is usable."""
    if not isinstance(data, dict) or not set(data) & set(Reading.model_fields):
        raise ValueError("none of the expected keys are in the reply")
    out: dict = {}
    unread = set()  # asked for, and what came back says nothing either way
    for name, info in Reading.model_fields.items():
        kind, got = info.annotation, data.get(name)
        if kind in (Found, Figure):
            out[name], answered = _item(got, sure=kind is Found)
            if not answered:
                unread.add(name)
        elif kind is Approval:
            got = got if isinstance(got, dict) else {"value": got}
            out[name] = {"value": _option(Approval, "value", got.get("value")), "quote": _text(got.get("quote")),
                         "sure": _zero_to_one(got.get("sure"))}
        elif name == "signatures":
            if isinstance(got, dict):
                got = [v if isinstance(v, dict) else (k, v) for k, v in got.items()]
            if not isinstance(got, list):
                unread.add(name)
            out[name] = [_signature(x) for x in got] if isinstance(got, list) else []
        elif name == "change_orders_in_file":
            count = _count(got)
            if count is None:
                unread.add(name)
            out[name] = 1 if count is None else count
        else:
            out[name] = _option(Reading, name, got)
    reading = Reading.model_validate(out)
    # a key the model left out is not the same as a null it wrote down: it may not have looked
    reading._skipped = {name for name in Reading.model_fields if name not in data} | unread
    return reading


# ---- what we print -----------------------------------------------------------

_CONF = ("0 to 1, set by the kind of evidence behind the field and not by the model's own estimate. For a value: how often values "
         "backed by that kind of evidence are right. For null: how likely it is that the document really does not state the field.")


def _conf():
    return Field(ge=0, le=1, description=_CONF)


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TextField(_Out):
    value: str | None = Field(description="As written in the document. Null if the document does not state it.")
    confidence: float = _conf()


class DateField(_Out):
    value: Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}$", json_schema_extra={"format": "date"})] | None = Field(
        description="ISO 8601 date of the change order itself. A date that only stands beside a signature does not count. "
                    "Null if the document does not state it."
    )
    confidence: float = _conf()


class AmountField(_Out):
    value: float | None = Field(description="Net change in US dollars: increase positive, decrease negative, 0 when the document "
                                            "says the price does not change. Null if not stated.")
    confidence: float = _conf()


class DaysField(_Out):
    value: int | None = Field(description="Days added to (positive) or removed from (negative) the contract time, 0 when the "
                                          "document says it does not change. Null if not stated or still to be determined.")
    confidence: float = _conf()


class StatusField(_Out):
    value: Literal["approved", "pending", "rejected"] | None = Field(
        description="approved: the document states the approval or every signature block is signed (a lone contractor signature "
                    "does not count), and nothing on the page says otherwise. pending: unsigned, partly signed, or stated as pending. "
                    "rejected: stated as rejected, void, denied, cancelled or withdrawn. "
                    "Null if the document shows neither signature blocks nor a status."
    )
    confidence: float = _conf()


class ChangeOrder(BaseModel):
    """One change order as extracted. Every field carries its own confidence."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    project_name: TextField
    contract_number: TextField
    change_order_number: TextField
    date: DateField
    requested_by: TextField
    description: TextField
    amount: AmountField
    schedule_impact_days: DaysField
    approval_status: StatusField
    needs_review: bool = Field(description="True when a validation check failed, a field is below the review threshold, the "
                                           "readings of a field disagree, or the document could not be read cleanly.")
    meta: dict | None = Field(default=None, alias="_meta",
                              description="Only with DETAIL=1: evidence, checks and model usage behind this result.")


def output_schema() -> dict:
    schema = ChangeOrder.model_json_schema(by_alias=True)
    return {"$schema": "https://json-schema.org/draft/2020-12/schema", **schema}
