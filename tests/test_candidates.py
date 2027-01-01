import re

import pytest
from conftest import TEXT

from co_extract import candidates, normalize as nz


def raw(text, name):
    return getattr(candidates.scan(text)[0], name).raw


def test_labelled_values_are_picked_up():
    r, rivals = candidates.scan(TEXT)
    assert r.project_name.raw == "Riverside Library Renovation"
    assert r.contract_number.raw == "2024-117"
    assert r.change_order_number.raw == "003"
    assert r.date.raw == "March 5, 2026"
    assert r.requested_by.raw == "City Facilities Department"
    assert r.amount.raw == "$12,345.67" and r.amount_direction == "increase"
    assert r.sum_after.raw == "$1,280,745.67"
    assert r.schedule_impact_days.raw == "7 calendar days"
    assert rivals["change_order_number"] == 1


def test_the_rules_keep_quiet_when_a_label_shows_two_values():
    text = TEXT + "\nThis supersedes Change Order No.: 002 issued in February.\n"
    r, rivals = candidates.scan(text)
    assert r.change_order_number.raw is None and rivals["change_order_number"] == 2


def test_a_row_of_signature_dates_is_not_the_document_date():
    assert raw("CHANGE ORDER\nDate: 01/13/2025   Date: 01/16/2025   Date: 01/19/2025\n", "date") is None
    assert raw("CHANGE ORDER\nDate: 01/13/2025\n", "date") == "01/13/2025"


@pytest.mark.parametrize("written", ["5 March 2026", "5th March 2026", "05 Mar. 2026", "5th of March, 2026"])
def test_a_date_written_day_first_is_read_like_any_other(written):
    assert nz.date(written) == ("2026-03-05", False)
    assert raw(f"CHANGE ORDER\nDate: {written}\n", "date") == written
    # the checks in resolve look for dates on the page with the same pattern
    assert [m.group() for m in re.finditer(candidates.DATE, f"Owner: [signed] Date: {written} Time: 9:30")] == [written]


def test_project_number_is_not_a_contract_number():
    assert raw("Project No.: 23-041\nChange Order No.: 4\n", "contract_number") is None
    assert raw("Subcontract No.: SC-2217-014\n", "contract_number") == "SC-2217-014"


def test_a_contract_number_keeps_its_prefix_and_needs_a_digit():
    assert raw("OWNER's Contract No. W.O. 15-10\n", "contract_number") == "W.O. 15-10"
    assert raw("Contract No: N/A\n", "contract_number") is None
    # the owner's and the engineer's number on one line: two values, so no answer
    r, rivals = candidates.scan("OWNER's Contract No. W.O. 15-10 ENGINEER's Contract No. 242210\n")
    assert r.contract_number.raw is None and rivals["contract_number"] == 2


def test_a_number_spelled_out_is_the_same_number():
    assert raw("CHANGE ORDER NUMBER FIVE (5)\n", "change_order_number") == "FIVE (5)"
    r, rivals = candidates.scan("CHANGE ORDER NO: 1 (One)\nThis is Change Order #1 to the contract.\n")
    assert r.change_order_number.raw == "1 (One)" and rivals["change_order_number"] == 1


def test_the_figure_keeps_its_brackets_and_is_never_cut_short():
    assert raw("TOTAL THIS CHANGE ORDER ($6,724.50)\n", "amount") == "($6,724.50)"
    assert raw("by this Change Order in the amount of $ (6,724.50)\n", "amount") == "$ (6,724.50)"
    assert raw("by this Change Order in the amount of $ 3, 180. 00\n", "amount") == "$ 3, 180. 00"
    assert raw("Amount of this C.C.O. $ 1,159,867.50 CCO % of Initial. 17.44%\n", "amount") == "$ 1,159,867.50"
    # an ocr slip: the whole thing is handed on, and normalize refuses it rather than read 14.80
    assert raw("The Contract Sum will be increased by this Chaoge Order in the amount of ) 14.802.01\n", "amount") == "14.802.01"
    assert raw("Net change by previous Change Orders -$1,250.00\n", "prior_changes") == "-$1,250.00"
    assert raw("Original Contract Sum -------- $ 100,000.00\n", "original_sum") == "$ 100,000.00"
    assert raw("The original contract sum (as awarded) was $ 50,000.00\n", "original_sum") == "$ 50,000.00"


def test_the_figure_stops_before_the_number_that_follows_it():
    line = "This change order increases the contract sum by $12,345.67. 7 calendar days are added to the contract time.\n"
    assert raw(line, "amount") == "$12,345.67"
    assert raw("Total this change order: an increase of $1,200.00, 14 calendar days\n", "amount") == "$1,200.00"
    assert raw("Total this change order: $5,000. 14 calendar days are added.\n", "amount") == "$5,000"  # not $5,000.14
    assert raw("Total this change order: $850, 120 days\n", "amount") == "$850"                          # and not $850,120


def test_direction_words():
    assert candidates.scan("Amount of this change order (deduct): $500.00")[0].amount_direction == "decrease"
    assert candidates.scan("Change order amount: $500.00")[0].amount_direction == "not_stated"
    assert candidates.scan("Change order amount (add/deduct): $500.00")[0].amount_direction == "unclear"


def test_status_line():
    assert candidates.scan("Status: Approved")[0].approval.value == "approved"
    assert candidates.scan("Approval status: VOID")[0].approval.value == "rejected"
    waiting = candidates.scan("Status: Not yet approved")[0].approval
    assert (waiting.value, waiting.quote) == ("pending", "Status: Not yet approved")
    assert candidates.scan("Approved by: ____________")[0].approval.value == "unknown"


@pytest.mark.parametrize("line, said", [
    ("Reducer fitting, 4 inch: $4,500.00", "not_stated"),
    ("Reduced pressure backflow preventer: $4,500.00", "not_stated"),
    ("LEED credit EQc4.1 documentation: $1,200.00", "not_stated"),
    ("Addendum 3 revisions: $8,000.00", "not_stated"),
    ("Additional framing at grid C: $2,100.00", "not_stated"),
    ("This change is a credit of $475,455.01 to the contract sum.", "decrease"),
    ("The contract sum will be decreased by $1,200.00", "decrease"),
    ("$1,200.00 credit", "decrease"),
    ("Net deduct: ($2,100.00)", "decrease"),
    ("Add $2,100.00 for framing", "increase"),
    ("The contract time is extended by seven calendar days.", "increase"),
    ("Amount added by this change order: ($92,418.55)", "increase"),    # from a real county form; the brackets say otherwise
    ("Time extension of 5 calendar days for reduced site access.", "unclear"),
    ("The Contract Sum will be (increased) (decreased) (unchanged) by $0.00", "unclear"),
])
def test_a_direction_word_only_counts_where_it_governs_the_figure(line, said):
    assert candidates.direction(line) == said


def test_places_to_sign_and_subcontracts_are_spotted():
    assert candidates.places_to_sign(TEXT) == 2
    assert candidates.places_to_sign("Owner: ____________  Date: ____\nBy:\nA plain line\n") == 2
    assert candidates.subcontract("SUBCONTRACT CHANGE ORDER No. 4") and candidates.subcontract("Subcontractor: Apex Mechanical")
    assert not candidates.subcontract("The contractor shall notify each subcontractor affected.")


def test_the_helper_text_of_a_form_is_not_a_project_name():
    # aia g701: the text layer puts the hint and the next label on the project line
    assert raw("PROJECT: (Name and address) CONTRACT INFORMATION: Contract For: General Construction\n", "project_name") is None


def test_a_minus_on_the_day_count_is_kept():
    assert raw("Contract time change: -14 calendar days\n", "schedule_impact_days") == "-14 calendar days"
    assert raw("Contract time: ( 14 ) calendar days\n", "schedule_impact_days") == "( 14 ) calendar days"


def test_marks_are_read_into_signature_blocks():
    answer = ("Recommended by: Resident Engineer Priya Raman Date: 05/27/2025: [signed]\n"
              "Accepted by: Contractor Dana Whitfield Date: : [blank]\n"
              "Approved by: Director of Public Works: [BLANK]\n"
              "Subcontractor: [signed]   Accepted by Owner: [blank]\n")
    assert [(b["party"], b["state"]) for b in candidates.marked_lines(answer)] == [
        ("engineer", "signed"), ("contractor", "blank"), ("other", "blank"), ("other", "signed"), ("owner", "blank")]
    assert candidates.marked_lines("none") == [] and candidates.marked_lines(None) == []
