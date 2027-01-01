"""replies from endpoints that do not enforce a schema. forgive the shape, never invent an answer."""

import pytest
from conftest import reading

from co_extract.models import lenient_reading

GOOD = reading().model_dump()


def test_a_full_reply_comes_through_untouched():
    r = lenient_reading(GOOD)
    assert r.model_dump() == GOOD and r._skipped == set()


def test_extra_keys_are_dropped():
    # seen from a local model: "sure" added to the contract sums, which do not have one
    data = {**GOOD, "sum_after": {**GOOD["sum_after"], "sure": 1.0}, "comment": "all good"}
    assert lenient_reading(data).sum_after.raw == "$1,280,745.67"


def test_loose_shapes():
    data = {**GOOD, "amount": "$5.00", "schedule_impact_days": {"raw": 7}, "contract_number": ["a", "b"],
            "change_orders_in_file": "two", "approval": "Approved", "date": {"raw": "3/5/26", "sure": 95}}
    r = lenient_reading(data)
    assert r.amount.raw == "$5.00" and r.schedule_impact_days.raw == "7"
    assert r.contract_number.raw is None and r.change_orders_in_file == 1
    assert r.approval.value == "approved" and r.date.sure is None
    # what came back in a shape we cannot use says nothing either way. it is not a "no"
    assert r._skipped == {"contract_number", "change_orders_in_file"}


def test_capitals_and_spaces_in_options():
    data = {**GOOD, "document_type": "Change Order", "amount_direction": "Increase", "days_kind": "CALENDAR"}
    r = lenient_reading(data)
    assert (r.document_type, r.amount_direction, r.days_kind) == ("change_order", "increase", "calendar")


@pytest.mark.parametrize("key, said, becomes", [
    ("document_type", "invoice", "other"),
    ("amount_direction", "up", "unclear"),
    ("days_direction", "+", "unclear"),
    ("days_kind", "business", "not_stated"),
    ("date_kind", "meeting", "other"),
])
def test_an_answer_outside_the_options_is_could_not_tell(key, said, becomes):
    assert getattr(lenient_reading({**GOOD, key: said}), key) == becomes


def test_signature_entries_never_get_better_than_they_were_written():
    blocks = [{"party": "Owner", "state": "SIGNED"}, {"party": "lender", "state": "initialled"}, "contractor: signed", {}]
    got = [(s.party, s.state) for s in lenient_reading({**GOOD, "signatures": blocks}).signatures]
    assert got == [("owner", "signed"), ("other", "unclear"), ("other", "unclear"), ("other", "unclear")]
    unreadable = lenient_reading({**GOOD, "signatures": "none"})
    assert unreadable.signatures == [] and unreadable._skipped == {"signatures"}


def test_nothing_usable_is_an_error_not_an_empty_reading():
    # an all-null reading would be taken as "the model looked and found nothing"
    for junk in ({}, {"result": GOOD}, {"properties": {}}, [], "text"):
        with pytest.raises(ValueError):
            lenient_reading(junk)


@pytest.mark.parametrize("said, becomes", [
    ("Void", "rejected"), ("Rejected.", "rejected"), ("declined", "rejected"),
    ("executed", "approved"), ("In Review", "pending"), ("draft", "pending"), ("maybe", "unknown"), (None, "unknown"),
    ("Withdrawn", "rejected"), ("not signed", "pending"), ("awaiting approval", "pending"), ("not_yet_approved", "pending"),
    ("approve", "approved"), ("open", "pending"), ("approved with conditions", "unknown"),   # more than the one word
])
def test_a_status_outside_the_three_keeps_its_meaning(said, becomes):
    assert lenient_reading({**GOOD, "approval": {"value": said}}).approval.value == becomes


def test_other_ways_to_write_the_same_answer():
    data = {**GOOD, "requested_by": {"value": "Owner"}, "amount": {"amount": "$5.00"}, "change_orders_in_file": "2",
            "signatures": {"owner": "blank", "contractor": {"party": "contractor", "state": "signed"}}}
    r = lenient_reading(data)
    assert r.requested_by.raw == "Owner" and r.change_orders_in_file == 2
    assert [(s.party, s.state) for s in r.signatures] == [("owner", "blank"), ("contractor", "signed")]
    assert r.amount.raw is None and r._skipped == {"amount"}  # an object with no answer in it
