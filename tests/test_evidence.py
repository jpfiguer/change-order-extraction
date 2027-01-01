import pytest

from co_extract import evidence

DOC = "Change Order No.: 003\nThis change order increases the contract\nsum by: $12,345.67\nOwner’s Representative: Dana Whitfield"


def test_quote_is_found_despite_layout_noise():
    assert evidence.find("Change Order No.: 003", DOC) == 1.0
    assert evidence.find("increases the contract sum by: $12,345.67", DOC) == 1.0       # line break
    assert evidence.find("Owner's Representative: Dana Whitfield", DOC) == 1.0          # curly quote
    assert evidence.find("CHANGE ORDER NO.: 003", DOC) == 1.0                           # case
    assert evidence.find("Owner's Representative: Dana Whitfeld", DOC) >= evidence.GROUNDED  # one ocr slip
    assert evidence.find("Change Order No.: 003", "C H A N G E  O R D E R  No.: 003") >= evidence.GROUNDED  # a spaced-out heading


def test_invented_quote_is_not_found():
    assert evidence.find("Contract No.: 2024-117", DOC) < evidence.GROUNDED
    assert evidence.find("", DOC) == 0.0
    assert evidence.find("anything", "") == 0.0


def test_value_must_sit_in_its_quote():
    assert evidence.holds("003", "Change Order No.: 003")
    assert evidence.holds("12,345.67", "sum by: $12,345.67")
    assert evidence.holds("$12345.67", "sum by: $12,345.67")           # same digits, other formatting
    assert not evidence.holds("12,845.67", "sum by: $12,345.67")       # no fuzzy matching on figures
    assert not evidence.holds("2024-117", "Change Order No.: 003")
    assert evidence.holds("Dana Whitfield", "Representative: Dana Whitfield")
    assert not evidence.holds("Luis Ortega", "Representative: Dana Whitfield")


def test_the_value_is_looked_for_on_the_page_not_in_the_quote():
    # a model that misreads a digit quotes its own misreading. the quote is close enough to be
    # found, and the stretch of the page it points at does not hold the value
    score, there = evidence.locate("Change Order No.: 008", DOC)
    assert score >= evidence.GROUNDED and not evidence.holds("008", there)
    score, there = evidence.locate("sum by: $12,845.67", DOC)
    assert score >= evidence.GROUNDED and not evidence.holds("$12,845.67", there)
    assert evidence.holds("$12,345.67", evidence.locate("sum by: $12,345.67", DOC)[1])


def test_the_stretch_is_made_of_whole_words():
    assert evidence.locate("sum by: $12,345.6", DOC) == (1.0, "sum by: $12,345.67")  # the quote stopped one digit short
    assert evidence.places("$12,345.67", "amount: ( $12,345.67 ) net", wide=2)[1] == ["( $12,345.67 )"]


def test_figures_are_compared_number_by_number():
    assert not evidence.holds("45", "sum by: $12,345.67")
    assert not evidence.holds("$2,345.67", "sum by: $12,345.67")
    assert evidence.holds("$5,000", "amount: $5,000.00")
    assert evidence.holds("3/5/2026", "date: 03/05/2026")
    assert evidence.holds("$3,180.00", "amount of $ 3, 180. 00")   # ocr spacing
    assert not evidence.holds("7", "seven calendar days")
    assert evidence.holds("7", "seven (7) calendar days")


@pytest.mark.parametrize("page, figures", [
    ("This change order increases the contract sum by $12,345.67. 7 calendar days are added.", ("$12,345.67", "7 calendar days")),
    ("an increase of $1,200.00, 14 calendar days", ("$1,200.00", "14 calendar days")),
    ("The contract sum is increased by $5,000. 7 copies are attached.", ("$5,000", "7 copies")),
    ("The contract sum is increased by $5,000. 14 Calendar Days are added.", ("$5,000", "14 calendar days")),
    ("Price and time for CO 12: $850, 120 days", ("$850", "120 days")),
])
def test_a_figure_ends_where_the_next_sentence_or_list_item_begins(page, figures):
    assert all(evidence.holds(raw, page) for raw in figures)
    assert not evidence.holds("45", page) and not evidence.holds("$12,845.67", page)


def test_a_code_has_to_stand_there_whole():
    assert evidence.holds("3", "change order no. 003", whole=True)
    assert evidence.holds("W.O. 15-10", "contract no. w.o.15-10", whole=True)
    assert not evidence.holds("17", "contract no. 2024-117", whole=True)
    assert not evidence.holds("CO-07", "number co-07a", whole=True)
    assert not evidence.holds("2024-117", "contract no.: 2024-1170", whole=True)


def test_context_shows_what_the_quote_left_out():
    page = "This change order has not been approved by the owner. Next steps follow."
    score, lead, there, tail = evidence.context("approved by the owner", page, 20)
    assert (score, there) == (1.0, "approved by the owner")
    assert lead.endswith("has not been ") and tail.startswith(". next")


def test_a_short_quote_is_checked_wherever_it_matches():
    page = "Contract No.: PW-2023-055\nChange Order No.: 20\n"
    assert evidence.places("20", page) == (1.0, ["pw-2023-055", "20"])
    assert evidence.locate("20", page) == (1.0, "pw-2023-055")
    assert evidence.places("not on the page at all", page) == (0.0, [])
