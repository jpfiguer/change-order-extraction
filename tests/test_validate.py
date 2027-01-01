"""one test per rule. the base case passes everything, each test breaks one thing."""

from decimal import Decimal as D

from conftest import TODAY

from co_extract import validate
from co_extract.resolve import Aux
from co_extract.tiers import Field

BASE = dict(
    project_name="Riverside Library Renovation", contract_number="2024-117", change_order_number="003",
    date="2026-03-05", requested_by=None, description="Replace corroded steel lintels.",
    amount=12345.67, schedule_impact_days=7, approval_status="approved",
)
FIGURES = dict(original_sum=D("1250000.00"), prior_changes=D("18400.00"), sum_before=D("1268400.00"), sum_after=D("1280745.67"))


def fields(**over):
    return {k: Field(v, "A") for k, v in {**BASE, **over}.items()}


def aux(**over):
    return Aux(**{"figures": dict(FIGURES), "amount_direction": "increase", "days_kind": "calendar", **over})


def failed(f, a):
    return {c.name for c in validate.run(f, a, TODAY) if not c.ok}


def test_a_consistent_document_passes_everything():
    checks = validate.run(fields(), aux(), TODAY)
    assert checks and all(c.ok for c in checks)


def test_contract_sums_must_add_up_to_the_cent():
    assert failed(fields(amount=12345.66), aux()) == {"contract_sums_add_up"}
    assert failed(fields(), aux(figures={**FIGURES, "sum_before": D("1268400.01")})) == {"prior_sums_add_up", "contract_sums_add_up"}
    # no "before" line: original + previous stands in for it
    assert failed(fields(), aux(figures={**FIGURES, "sum_before": None})) == set()
    assert failed(fields(amount=-12345.67),
                  aux(figures={**FIGURES, "sum_before": None}, amount_direction="decrease")) == {"contract_sums_add_up"}


def test_a_form_with_no_line_for_earlier_change_orders_gives_nothing_to_add_up():
    # original 1,250,000 and new 1,280,745.67 with 18,400 of earlier change orders nobody printed
    gap = {**FIGURES, "prior_changes": None, "sum_before": None}
    assert failed(fields(), aux(figures=gap)) == set()


def test_amount_sign_must_match_the_wording():
    assert "amount_sign_matches_wording" in failed(fields(), aux(amount_direction="decrease"))
    assert "amount_sign_matches_wording" in failed(fields(amount=5.0), aux(figures={}, amount_direction="unchanged"))
    assert failed(fields(amount=0.0), aux(figures={}, amount_direction="unchanged")) == set()
    assert failed(fields(), aux(figures={}, amount_direction="not_stated")) == set()


def test_amount_range():
    assert "amount_in_range" in failed(fields(amount=2_500_000_000.0), aux(figures={}))
    assert "amount_in_range" in failed(fields(amount=12.345), aux(figures={}))
    assert failed(fields(amount=2_000_000.0), aux(figures={"original_sum": D("1250000")})) == {"change_smaller_than_contract"}
    # a figure far out of range is reported once, and does not break the sums that would use it
    assert failed(fields(amount=1e26), aux()) == {"amount_in_range"}


def test_days_range():
    assert failed(fields(schedule_impact_days=4000), aux()) == {"days_in_range"}
    assert failed(fields(schedule_impact_days=-30), aux()) == set()


def test_days_against_completion_dates():
    week = {"before": "2026-06-01", "after": "2026-06-08"}
    assert failed(fields(), aux(completion=week)) == set()
    assert failed(fields(schedule_impact_days=10), aux(completion=week)) == {"days_match_completion_dates"}
    # 5 working days span a week on the calendar
    assert failed(fields(schedule_impact_days=5), aux(completion=week, days_kind="working")) == set()
    assert failed(fields(schedule_impact_days=5), aux(completion=week, days_kind="not_stated")) == set()
    assert failed(fields(schedule_impact_days=5), aux(completion=week, days_kind="calendar")) == {"days_match_completion_dates"}
    month = {"before": "2026-06-01", "after": "2026-07-01"}
    assert failed(fields(schedule_impact_days=5), aux(completion=month, days_kind="working")) == {"days_match_completion_dates"}
    assert failed(fields(schedule_impact_days=-7), aux(completion=week)) == {"days_match_completion_dates"}
    assert failed(fields(schedule_impact_days=-7), aux(completion=week, days_kind="not_stated")) == {"days_match_completion_dates"}


def test_date_range():
    assert failed(fields(date="1985-03-05"), aux()) == {"date_in_range"}
    assert failed(fields(date="2027-06-01"), aux()) == {"date_in_range"}
    assert failed(fields(date="2027-01-15"), aux()) == set()  # a little post-dating is normal


def test_nobody_signs_before_the_document_is_dated():
    signed = [{"party": "owner", "state": "signed", "date": "2026-03-01"}]
    assert failed(fields(), aux(signatures=signed)) == {"signed_on_or_after_date"}
    # a close-out change order is dated after the completion date it revises. that is not an error
    assert failed(fields(), aux(completion={"before": "2026-02-01", "after": "2026-02-08"})) == set()


def test_numbers():
    assert failed(fields(contract_number="003"), aux()) == {"contract_and_change_order_numbers_differ"}
    assert failed(fields(contract_number="CO-3", change_order_number="3"), aux()) == set()
    long = "see the attached proposal for details"
    assert failed(fields(change_order_number=long), aux()) == {"change_order_number_shape"}
    assert failed(fields(contract_number="Prime Contract"), aux()) == {"contract_number_shape"}


def test_status():
    assert failed(fields(), aux(status_clash=True)) == {"status_matches_signatures"}
    signed = lambda *parties: [{"party": p, "state": "signed", "date": None} for p in parties]
    assert failed(fields(), aux(signatures=signed("owner", "contractor"))) == set()
    # the usual wrong "approved": the owner's empty line was left out of the reading
    assert failed(fields(), aux(signatures=signed("contractor", "architect"))) == {"owner_signed"}
    # a signer nobody could place does not stand in for the owner
    assert failed(fields(), aux(signatures=signed("engineer", "contractor", "other"))) == {"owner_signed"}
    # contractor and subcontractor are all the signatures a subcontract change order has
    assert failed(fields(), aux(signatures=signed("contractor", "other"), subcontract=True)) == set()
    assert failed(fields(approval_status="pending"), aux(signatures=signed("contractor"))) == set()
    # the check is about approvals read off ink. a page that says "approved" in words is not one
    assert failed(fields(), aux(signatures=signed("other"), status_stated=True)) == set()


def test_document_level():
    nothing = {k: None for k in BASE}
    assert failed(fields(**nothing), Aux()) == {"something_was_read"}
    assert failed(fields(amount=None, schedule_impact_days=None, description=None), Aux()) == {"changes_something"}
    assert failed(fields(amount=None, schedule_impact_days=3, description=None), Aux()) == set()  # a time-only change
    assert failed(fields(), aux(doc_type="other")) == {"is_a_change_order"}
    assert failed(fields(), aux(doc_type="request_or_proposal")) == {"is_an_issued_change_order"}
    assert failed(fields(), aux(count=2)) == {"single_change_order"}


def test_a_failed_check_pulls_its_fields_down():
    f = fields(contract_number="003", requested_by=None)
    failed = validate.apply(f, validate.run(f, aux(), TODAY))
    assert [c.name for c in failed] == ["contract_and_change_order_numbers_differ"]
    assert f["contract_number"].tier == "D" and f["change_order_number"].tier == "D"
    assert f["project_name"].tier == "A"
    f = fields(amount=None, schedule_impact_days=None, description=None)
    validate.apply(f, validate.run(f, Aux(), TODAY))
    assert f["amount"].tier == "N2"  # a null that a check disputes is a doubtful null
