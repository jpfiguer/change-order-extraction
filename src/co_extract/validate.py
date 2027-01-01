"""checks beyond types. each one has a name and the fields it speaks about.

any failure sends the document to review and pulls those fields down. so a rule only belongs
here if a sound change order passes it: "dated before the new completion date" sounded right
and failed on a real close-out change order, so it is gone.
"""

from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass
from decimal import Decimal

from . import normalize as nz
from .resolve import Aux
from .tiers import Field

CENT = Decimal("0.01")
MAX_AMOUNT = 1_000_000_000  # a single change order above a billion is a misread, not a project
MAX_DAYS = 3650
EARLIEST = dt.date(1990, 1, 1)
FUTURE_SLACK = 90           # days a change order may be dated ahead of today


@dataclass
class Check:
    name: str
    ok: bool
    fields: tuple[str, ...] = ()
    detail: str = ""


def _money(v) -> Decimal | None:
    if v is None or abs(v) > MAX_AMOUNT:
        return None  # out of range is reported by its own check, not added up
    return Decimal(str(v)).quantize(CENT)


def _usd(d: Decimal) -> str:
    return f"{d:,.2f}"


def _sums(f, aux, today):
    amount, fig = _money(f["amount"].value), aux.figures
    original, prior = fig.get("original_sum"), fig.get("prior_changes")
    before, after = fig.get("sum_before"), fig.get("sum_after")
    if original is not None and prior is not None and before is not None:
        yield Check("prior_sums_add_up", original + prior == before, ("amount",),
                    f"{_usd(original)} + {_usd(prior)} vs {_usd(before)} before this change order")
    if before is None and original is not None and prior is not None:
        before = original + prior
    # a form with no line for earlier change orders gives nothing to add up: not a failure
    if amount is not None and before is not None and after is not None:
        yield Check("contract_sums_add_up", before + amount == after, ("amount",),
                    f"{_usd(before)} + {_usd(amount)} vs new contract sum {_usd(after)}")


def _amount(f, aux, today):
    amount = f["amount"].value
    if amount is None:
        return
    yield Check("amount_in_range", abs(amount) <= MAX_AMOUNT and round(amount, 2) == amount, ("amount",), f"{amount}")
    said = aux.amount_direction
    if said in ("increase", "decrease", "unchanged"):
        ok = {"increase": amount >= 0, "decrease": amount <= 0, "unchanged": amount == 0}[said]
        yield Check("amount_sign_matches_wording", ok, ("amount",), f"read as {said}, amount is {amount}")
    original = aux.figures.get("original_sum")
    if original and _money(amount) is not None:
        yield Check("change_smaller_than_contract", abs(_money(amount)) <= abs(original), ("amount",),
                    f"change {amount} against an original contract sum of {_usd(original)}")


def _working_days_fit(span: int, days: int) -> bool:
    """could `days` working days cover `span` calendar days. weekends, plus a few holidays of slack."""
    if (span > 0) != (days > 0):
        return False
    span, days = abs(span), abs(days)
    return days <= span <= math.ceil(days * 7 / 5) + 4


def _days(f, aux, today):
    days = f["schedule_impact_days"].value
    if days is None:
        return
    yield Check("days_in_range", abs(days) <= MAX_DAYS, ("schedule_impact_days",), f"{days}")
    before, after = aux.completion.get("before"), aux.completion.get("after")
    span = nz.days_between(before, after)
    if span is None:
        return
    detail = f"{days} days against completion dates {before} -> {after} ({span} calendar days)"
    if aux.days_kind == "calendar":
        ok = span == days
    elif aux.days_kind == "working":
        ok = span == days == 0 or _working_days_fit(span, days)
    else:  # kind not stated: accept either reading
        ok = span == days or _working_days_fit(span, days)
    yield Check("days_match_completion_dates", ok, ("schedule_impact_days",), detail)


def _dates(f, aux, today):
    iso = f["date"].value
    if iso is None:
        return
    day = dt.date.fromisoformat(iso)
    ok = EARLIEST <= day <= today + dt.timedelta(days=FUTURE_SLACK)
    yield Check("date_in_range", ok, ("date",), iso)
    signed = sorted(s["date"] for s in aux.signatures if s["state"] == "signed" and s["date"])
    if signed:
        yield Check("signed_on_or_after_date", signed[0] >= iso, ("date",), f"dated {iso}, first signature {signed[0]}")


def _numbers(f, aux, today):
    co, contract = f["change_order_number"].value, f["contract_number"].value
    if co is not None:
        yield Check("change_order_number_shape", len(co) <= 20 and any(c.isalnum() for c in co),
                    ("change_order_number",), co)
    if contract is not None:
        yield Check("contract_number_shape", len(contract) <= 40 and any(c.isdigit() for c in contract),
                    ("contract_number",), contract)
    if co is not None and contract is not None:
        # the usual slip: the change order number copied into the contract slot
        same = nz.key("contract_number", co) == nz.key("contract_number", contract)
        yield Check("contract_and_change_order_numbers_differ", not same,
                    ("contract_number", "change_order_number"), f"both read as {co}" if same else f"{contract} and {co}")


def _status(f, aux, today):
    if aux.status_clash:
        yield Check("status_matches_signatures", False, ("approval_status",),
                    "the document states a status that its signature blocks do not support")
    if f["approval_status"].value == "approved" and aux.signatures and not aux.subcontract and not aux.status_stated:
        # the usual way to get a wrong "approved" out of signatures: the reading skipped the owner's empty line
        owner = any(s["party"] == "owner" and s["state"] == "signed" for s in aux.signatures)
        yield Check("owner_signed", owner, ("approval_status",),
                    "the owner signed" if owner else "approved without an owner signature")


def _document(f, aux, today):
    values = {k: v.value for k, v in f.items()}
    if all(v is None for v in values.values()):
        yield Check("something_was_read", False, (), "no field could be read")
        return
    # by definition a change order changes price, scope or schedule
    what = ("amount", "schedule_impact_days", "description")
    found = [k for k in what if values[k] is not None]
    yield Check("changes_something", bool(found), what, ", ".join(found) or "no price, scope or schedule change found")
    if aux.doc_type == "other":
        yield Check("is_a_change_order", False, (), "this does not look like a change order")
    elif aux.doc_type != "change_order":
        yield Check("is_an_issued_change_order", False, (), f"looks like a {aux.doc_type.replace('_', ' ')}")
    if aux.count > 1:
        yield Check("single_change_order", False, (), f"{aux.count} change orders in one file; only the first is reported")


RULES = (_sums, _amount, _days, _dates, _numbers, _status, _document)


def run(fields: dict[str, Field], aux: Aux, today: dt.date | None = None) -> list[Check]:
    today = today or dt.date.today()
    return [check for rule in RULES for check in rule(fields, aux, today)]


def apply(fields: dict[str, Field], checks: list[Check]) -> list[Check]:
    """pull down the fields a failure speaks about. -> the failures."""
    failed = [c for c in checks if not c.ok]
    for c in failed:
        for name in c.fields:
            f = fields[name]
            f.tier = "N2" if f.value is None else "D"
            f.notes.append(f"check failed: {c.name}")
    return failed
