from decimal import Decimal

import pytest

from co_extract import normalize as nz


@pytest.mark.parametrize("raw, value, mark", [
    ("$12,345.67", "12345.67", 0),
    ("($4,210.00)", "4210.00", -1),        # accounting negative
    ("<1,200.50>", "1200.50", -1),
    ("-$500", "500", -1),
    ("$ -500.00", "500.00", -1),
    ("1,200 CR", "1200", -1),
    ("+ $300.00", "300.00", 1),
    ("$ -", "0", 0),                        # how spreadsheets print zero
    ("Increase $ 148,310.57", "148310.57", 0),
    ("Twelve Thousand Five Hundred Dollars ($12,500.00)", "12500.00", 0),  # repeats, does not negate
    ("Twelve Thousand Five Hundred and 00/100 Dollars ($12,500.00)", "12500.00", 0),
    ("Change in Dollars: ($12,500.00)", "12500.00", -1),                    # a column heading is not an amount in words
    ("$448,931.51.", "448931.51", 0),
    ("$ 3, 180. 00", "3180.00", 0),        # ocr puts a space after a separator
    ("$ (6,724.50)", "6724.50", -1),
    ("$5,000.00, 14 days", "5000.00", 0),  # the comma after the cents starts something else
    ("$5,000.00, 14 copies", "5000.00", 0),
    ("$5,000. 7 copies", "5000", 0),       # and so does a lone digit: no group of a figure is that short
    ("$5,000. 14 Calendar Days", "5000", 0),                               # and a count of days
    ("$850, 120-day extension", "850", 0),
])
def test_money(raw, value, mark):
    assert nz.money(raw) == (Decimal(value), mark)


@pytest.mark.parametrize("raw", [
    None, "", "TBD", "N/A", "$1,250.00 and $1,300.00", "RFI3", "15%", "$12.5k", "see attached",
    "14.802.01", "$ 234,282, 00", "1.234,56", "$ 9.,823.,244.20", "$.50",   # a figure that is not well formed is not read at all
    "$1.2 million", "$2.3 MM", "12 thousand", "$45K",                        # scaled: the digits are not the amount
    "$12.500", "$3.180",                                                     # cents come in twos; this is some other convention
    "$5,000.00-$6,000.00", "9" * 26,
])
def test_money_refuses_to_guess(raw):
    assert nz.money(raw) == (None, 0)


def test_still_open_is_an_answer():
    assert nz.undetermined("TBD pending material lead times.") and nz.undetermined("Price to be determined")
    assert not nz.undetermined("TBD (est. 10 days)")       # a figure is there: that one is for a person
    assert not nz.undetermined("14 calendar days") and not nz.undetermined(None)


@pytest.mark.parametrize("raw, days", [
    ("14 calendar days", 14),
    ("( 47) Days", 47),                     # parentheses on a form are a box, not a minus
    ("Eight (8) calendar days", 8),
    ("twenty-one days", 21),
    ("10 working days added", 10),
    ("No change", 0),
    ("None", 0),
    ("0", 0),
    ("TBD", None),
    ("5 to 10 days", None),
    ("between 5 and 10 days", None),
    ("five to ten days", None),
    ("to be determined", None),
    ("3 weeks", None), ("2-3 weeks", None), ("six months", None),   # a count of something else
    ("1.5 days", None), ("approx. 10 days", None), ("~10 days", None),
    ("twenty one days", 21),
    ("one hundred and five days", 105),
    ("-14 calendar days", 14),              # the size; day_sign has the minus
    (None, None),
])
def test_day_count(raw, days):
    assert nz.day_count(raw) == days


@pytest.mark.parametrize("raw, iso, assumed", [
    ("March 5, 2026", "2026-03-05", False),
    ("5 March 2026", "2026-03-05", False),
    ("Sept. 12, 2026", "2026-09-12", False),
    ("2026-03-05", "2026-03-05", False),
    ("03/05/2026", "2026-03-05", True),     # could be 5 march or 3 may: we pick, and we say so
    ("3/5/26", "2026-03-05", True),
    ("25/03/2026", "2026-03-25", False),    # only one way to read it
    ("03/25/2026", "2026-03-25", False),
    ("Date: 01/11/2025", "2025-01-11", True),
])
def test_date(raw, iso, assumed):
    assert nz.date(raw) == (iso, assumed)


@pytest.mark.parametrize("raw", [None, "", "Feb 30, 2026", "13/13/2026", "1/2/2026 and 1/3/2026", "next week", "2026"])
def test_date_refuses_to_guess(raw):
    assert nz.date(raw) == (None, False)


def test_a_minus_glued_to_the_count_is_a_sign():
    assert nz.day_sign("-14 calendar days") == -1
    assert nz.day_sign("14 calendar days") == nz.day_sign("( 14 ) days") == nz.day_sign("Time - 14 days") == 0


@pytest.mark.parametrize("raw, mark", [
    ("5,000.00-", -1),                        # trailing minus, as accounting systems print it
    ("5,000.00 - see attached", 0),           # a dash that starts a remark
    ("Change order amount - $5,000.00", 0),   # a dash after a label
    ("Total -$5,000.00", -1),
    ("$500.00 CR", -1),
    ("CR 258 Extension $539,623.96", 0),      # county road 258, not a credit
    ("+$5,000.00", 1),
])
def test_the_sign_a_figure_carries(raw, mark):
    assert nz.money(raw)[1] == mark


def test_marks_are_read_off_every_copy_of_the_figure():
    assert nz.marks("Change order amount: ($5,000.00)", Decimal("5000")) == {-1}
    assert nz.marks("Amount $5,000.00, credit ($5,000.00)", Decimal("5000")) == {0, -1}
    assert nz.marks("Amount $4,000.00", Decimal("5000")) == set()


@pytest.mark.parametrize("raw", ["TBD (est. 10 days)", "To be determined (force account)", "N/A - see contract", "None."])
def test_a_blank_with_a_remark_is_still_a_blank(raw):
    assert nz.clean(raw) is None and nz.clean("None of the above") == "None of the above"


@pytest.mark.parametrize("text", ["Section 15.1.5. Issued 03/05/2026", "Job No. 24-06-118, dated 03/05/2026", "Spec section 26.05.19"])
def test_a_stray_number_does_not_make_the_document_day_first(text):
    assert nz.date_order(text) == ("mdy", False)


def test_ambiguous_date_follows_the_document():
    assert nz.date("03/05/2026", "dmy") == ("2026-05-03", True)
    assert nz.date_order("issued 25/03/2026, signed 03/04/2026") == ("dmy", True)
    assert nz.date_order("issued 03/25/2026") == ("mdy", True)
    assert nz.date_order("issued 03/05/2026") == ("mdy", False)


@pytest.mark.parametrize("raw, out", [
    ("No. 003", "003"), ("#12", "12"), ("Eight (8)", "8"), ("CO-07", "CO-07"), ("2024-117", "2024-117"),
    ("1 (One)", "1"), ("21 (twenty-one)", "21"), ("3 (rev)", "3 (rev)"), ("W.O. 15-10", "W.O. 15-10"),
    ("N/A", None), ("________", None), ("", None), ("  ", None),
])
def test_ident(raw, out):
    assert nz.ident(raw) == out


def test_same_is_loose_where_formatting_varies_and_strict_where_it_matters():
    assert nz.same("change_order_number", "CO-003", "3")
    assert nz.same("change_order_number", "Change Order 12", "12")
    assert nz.same("change_order_number", "SCO # 18", "18")           # subcontract change order: still the label
    assert not nz.same("change_order_number", "12", "21")
    assert nz.same("contract_number", "PW-2025-031", "pw 2025 031")
    assert not nz.same("contract_number", "2024-117", "2024-171")
    assert nz.same("project_name", "Riverside Library Renovation", "Riverside Library Renovation - Phase 2")
    assert not nz.same("project_name", "Riverside Library Renovation", "Lakeshore Community Center")
    assert nz.same("amount", 12345.67, 12345.670)
    assert not nz.same("amount", 12345.67, 12345.68)
    assert not nz.same("amount", 500.0, -500.0)
    assert nz.same("date", None, None) and not nz.same("date", None, "2026-03-05")


def test_same_does_not_forgive_what_changes_the_meaning():
    assert not nz.same("contract_number", "20241-17", "2024-117")   # same digits, other grouping
    assert not nz.same("contract_number", "1-2", "12")
    assert nz.same("contract_number", "W.O. 15-10", "WO 15-10")
    assert not nz.same("change_order_number", "GC-13", "13")         # the prefix says which series
    assert not nz.same("project_name", "Riverside Library - Phase 2", "Riverside Library - Phase 3")
    assert not nz.same("project_name", "North Wing", "South Wing")
    assert not nz.same("description", "Install 1600A switchgear", "Install 2000A switchgear")
    assert not nz.same("requested_by", "Owner's Representative", "Dana Whitfield, Owner's Representative")
    assert nz.same("requested_by", "COUNTY", "County")
    # a name with or without its title is one person. a title alone, or a firm that starts with the name, is not
    assert nz.same("requested_by", "Tom Gallagher", "Tom Gallagher, Project Engineer")
    assert nz.same("requested_by", "Elena Sokolova (Owner's Representative)", "elena  sokolova")
    assert not nz.same("requested_by", "Dana Whitfield", "Dana Whitfield Construction LLC")
    assert not nz.same("requested_by", "County", "County, Engineering Division")
    # a name with its address after it is still that name
    assert nz.same("project_name", "Haddam Killingworth High School Gymnasium",
                   "Haddam Killingworth High School Gymnasium, 95 Little City Road")


def test_a_shorter_answer_has_to_be_one_stretch_of_the_longer_one():
    said = "Miscellaneous Changes In Site Conditions"
    # seen on a county form: the reason code chart on the next page holds every one of those words, apart
    chart = ("Change order reason codes. 2E. Miscellaneous difference in site conditions (unforeseeable). "
             "2F. Site conditions altered by an act of nature. 3F. Changes desired by the County in the work")
    assert not nz.same("description", said, chart)
    # a sentence and the page it sits on are not the same answer either
    page = "Describe the work being revised: " + said + ". " + "Work to be performed in accordance with the attached sheets. " * 6
    assert not nz.same("description", said, page)
    assert nz.same("description", said, said + ". Work to be performed in accordance with Items: ALL")
    lintels = "Replace corroded steel lintels at the north elevation"
    assert nz.same("description", lintels, lintels + " and repoint adjacent brick.")
    assert nz.same("description", lintels, lintels.replace("lintels", "lintcls"))    # an ocr slip in a plain word
    assert not nz.same("description", lintels, lintels.replace("north", "south"))
    assert not nz.same("description", lintels, "At the north elevation replace the steel angles; lintels are corroded")

