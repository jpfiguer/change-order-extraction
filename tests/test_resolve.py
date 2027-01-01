"""the part that decides. each test is a way the output could be confidently wrong."""

import pytest
from conftest import TEXT, TODAY, fig, found, no_sums, reading, view

from co_extract import approval, candidates, validate
from co_extract.resolve import resolve
from co_extract.tiers import View, tier_for

# what a careful transcription of TEXT looks like: ink is said in marks, not in names
MARKED = TEXT.replace("/s/ Dana Whitfield", "[signed]").replace("/s/ Luis Ortega", "[signed]")


def settle(*views, exact=True, plain=False, rivals=None):
    return resolve(list(views), rivals or {}, exact, plain)


def sigs(*pairs):
    return [{"party": p, "state": s, "date": None} for p, s in pairs]


def test_tiers_count_readers_that_cannot_share_a_mistake():
    assert tier_for({"text"}, exact=True) == "B"
    assert tier_for({"text"}, exact=False) == "C"
    assert tier_for({"image"}, exact=True) == "C"
    assert tier_for({"image", "transcript"}, exact=False) == "B"
    assert tier_for({"text", "image"}, exact=True) == "A"
    assert tier_for({"text", "image"}, exact=False) == "A"
    assert tier_for({"text", "rules"}, exact=True) == "A"
    assert tier_for({"text", "rules"}, exact=False) == "C"  # ocr text read twice is still one reader
    assert tier_for({"math", "image"}, exact=False) == "A"


def test_two_readings_that_agree():
    f, aux = settle(view(), view("image"))
    for name in ("project_name", "contract_number", "change_order_number", "date", "requested_by", "description", "schedule_impact_days"):
        assert f[name].tier == "A", name
    assert f["change_order_number"].value == "003"
    assert f["date"].value == "2026-03-05"
    assert f["amount"].value == 12345.67 and "math" in f["amount"].support
    # signatures are the exception: the text reading cannot see ink, so its "signed" backs nothing
    assert f["approval_status"].value == "approved" and f["approval_status"].support == ["image"]
    assert aux.doc_type == "change_order" and aux.count == 1


def test_text_backs_the_status_only_in_words():
    src = TEXT + "\nStatus: Approved\n"
    said = {"value": "approved", "quote": "Status: Approved", "sure": 0.9}
    f, _ = settle(View("text", reading(approval=said), src), view("image", approval=said))
    assert f["approval_status"].support == ["image", "text"] and f["approval_status"].tier == "A"


@pytest.mark.parametrize("value, quote, expect, tier", [
    ("approved", "Status: Approved", "approved", "B"),
    ("approved", "Owner: /s/ Dana Whitfield", None, "N2"),      # a signature line is not a statement
    ("approved", "Approved by:", None, "N2"),                   # nor is the label over one
    ("approved", "Approved by Owner", None, "N2"),
    ("approved", "Approved by Owner 3/12/2026", "approved", "B"),
    ("approved", "This change order was approved by the Board on March 3, 2026.", "approved", "B"),
    ("rejected", "This change order is not approved.", "rejected", "B"),
    ("approved", "This change order is not approved.", "rejected", "D"),   # the page says the opposite of the model
    ("pending", "Not yet approved.", "pending", "B"),
    ("approved", "Not yet approved.", "pending", "D"),
    ("approved", "Not effective until approved by the Director of Public Works.", None, "N2"),  # from a real county form
    ("approved", "Not valid until the owner has approved it.", None, "N2"),                     # a condition, not a status
    ("rejected", "VOID", "rejected", "B"),
    ("unknown", "VOID", "rejected", "B"),                       # an answer outside the options, a quote that speaks for itself
    ("pending", "This change order is not signed.", "pending", "B"),       # the same as unsigned, not a refusal
    ("pending", "Pending - In Review", "pending", "B"),
])
def test_the_words_on_the_page_have_to_say_the_status(value, quote, expect, tier):
    src = TEXT + "\n" + quote + "\n"
    r = reading(approval={"value": value, "quote": quote, "sure": 0.9}, signatures=[])
    f, _ = settle(View("text", r, src), plain=True)
    # a claim we threw away is not a clean "no status": N2. one the page corrects goes to a person: D
    assert (f["approval_status"].value, f["approval_status"].tier) == (expect, tier)


@pytest.mark.parametrize("page, quote, expect", [
    ("This change order is not approved.", "approved", "rejected"),
    ("This change order has not been approved by the owner.", "approved by the owner", "pending"),
    ("Not valid until approved by the owner.", "approved by the owner", None),
])
def test_the_quote_cannot_leave_out_the_word_that_matters(page, quote, expect):
    r = reading(approval={"value": "approved", "quote": quote, "sure": 0.9})  # and both signature blocks read as signed
    f, _ = settle(View("text", r, TEXT + "\n" + page + "\n"), plain=True)
    if expect:
        assert f["approval_status"].value == expect and f["approval_status"].tier == "D"
    else:  # a condition says nothing, so the signatures decide
        assert f["approval_status"].value == "approved" and f["approval_status"].tier == "B"


def test_a_row_of_options_is_not_a_statement():
    src = TEXT.split("Owner:")[0] + "Status: [ ] Approved  [ ] Rejected  [ ] Pending\n"
    r = reading(approval={"value": "approved", "quote": "Approved", "sure": 0.9}, signatures=[])
    f, _ = settle(View("text", r, src), plain=True)
    assert f["approval_status"].value is None and f["approval_status"].tier == "N2"
    # which box is ticked shows in a picture, so there the model's call stands, as one visual reading
    ticked = {"value": "approved", "quote": "[x] Approved  [ ] Rejected", "sure": 0.9}
    f, _ = settle(view("image", approval=ticked, signatures=[]), exact=False)
    assert f["approval_status"].value == "approved" and f["approval_status"].tier == "C"


# ---- null, never a guess ---------------------------------------------------------


def test_a_value_whose_quote_is_not_in_the_document_is_dropped():
    f, _ = settle(view(contract_number=found("2024-999", "Contract No.: 2024-999")))
    assert f["contract_number"].value is None
    assert f["contract_number"].tier == "N2" and f["contract_number"].dropped


def test_a_value_that_is_not_inside_its_own_quote_is_dropped():
    f, _ = settle(view(contract_number=found("2024-117", "Change Order No.: 003")))
    assert f["contract_number"].value is None and f["contract_number"].tier == "N2"


def test_a_quote_that_stops_at_the_label_does_not_back_the_figure_behind_it():
    # seen with a hosted model: it quoted the label line and the figure stood on the next one.
    # following the page past the quote could take the next label's value, so the reading is dropped
    short = found("$12,345.67", "This change order increases the contract sum by:")
    f, _ = settle(view(amount=short, **no_sums()))
    assert f["amount"].value is None and f["amount"].tier == "N2" and f["amount"].dropped
    f, _ = settle(view(amount=short))
    assert (f["amount"].value, f["amount"].tier) == (12345.67, "C")   # worked out from the printed sums, and flagged


def test_a_field_the_document_does_not_have_is_a_clean_null():
    f, _ = settle(view(requested_by=found(None)))
    assert f["requested_by"].value is None and f["requested_by"].tier == "N1"


def test_the_picture_alone_cannot_vouch_for_a_null():
    f, _ = settle(view("image", requested_by=found(None)), exact=False)
    assert f["requested_by"].tier == "N2"
    f, _ = settle(view("image", requested_by=found(None)), view("transcript", requested_by=found(None)), exact=False)
    assert f["requested_by"].tier == "N1"


def test_a_regex_hit_does_not_overrule_a_model_that_passed():
    rules = View("rules", candidates.scan(TEXT)[0], TEXT)
    f, _ = settle(rules, view(contract_number=found(None)))
    assert f["contract_number"].value is None and f["contract_number"].tier == "N2"
    assert "did not take it" in f["contract_number"].notes[0]


def test_an_item_the_model_left_out_is_not_a_clean_null():
    silent = reading(requested_by=found(None))
    silent._skipped = {"requested_by"}
    f, _ = settle(View("text", silent, TEXT))
    assert f["requested_by"].tier == "N2"
    # and a regex hit is no longer overruled by a "no" that was never said
    silent = reading(contract_number=found(None))
    silent._skipped = {"contract_number"}
    rules = View("rules", candidates.scan(TEXT)[0], TEXT)
    f, _ = settle(rules, View("text", silent, TEXT))
    assert f["contract_number"].value == "2024-117" and f["contract_number"].tier == "C"


def test_placeholders_are_not_values():
    f, _ = settle(view(contract_number=found("N/A", "Contract No.: N/A"), requested_by=found("________")))
    assert f["contract_number"].value is None and f["requested_by"].value is None


def test_no_readings_at_all():
    f, aux = settle()
    assert all(x.value is None and x.tier == "N2" for x in f.values())
    assert aux.doc_type == "change_order" and aux.count == 1


# ---- disagreement ----------------------------------------------------------------


def test_readings_that_disagree_are_flagged_not_averaged():
    f, _ = settle(view(), view("image", change_order_number=found("008")))
    assert f["change_order_number"].tier == "D" and f["change_order_number"].value == "003"  # typed text outweighs
    f, _ = settle(view(), view("image", change_order_number=found("008")), exact=False)
    assert f["change_order_number"].tier == "D" and f["change_order_number"].value == "008"  # on a scan the picture does


def test_a_differing_regex_hit_caps_the_tier_without_overruling():
    odd = TEXT.replace("Contract No.: 2024-117", "Contract No.: 2024-117-B")
    rules = View("rules", candidates.scan(odd)[0], odd)
    f, _ = settle(rules, View("text", reading(), odd), view("image"))
    # the model cut the suffix off. on typed text the label next to the full value is a reader saying no
    assert f["contract_number"].value == "2024-117" and f["contract_number"].tier == "C"
    assert "a labelled value in the text differs" in f["contract_number"].notes
    short = found("Facilities Department", "Requested by: City Facilities Department")
    f, _ = settle(View("rules", candidates.scan(TEXT)[0], TEXT), view(requested_by=short), view("image", requested_by=short))
    # names get shortened all the time: that costs the top tier, and by itself does not ask for review
    assert f["requested_by"].value == "Facilities Department" and f["requested_by"].tier == "B"


def test_a_regex_hit_settles_a_tie_and_never_outweighs_a_reading():
    rules = View("rules", candidates.scan(TEXT)[0], TEXT)
    f, _ = settle(rules, view(), view("image", change_order_number=found("008")), exact=False)
    assert (f["change_order_number"].value, f["change_order_number"].support) == ("008", ["image"])   # they read the same ocr text
    # a typed page, and the text reading took the line above in both: two looks at the picture against it
    above = view(change_order_number=found("2024-117", "Contract No.: 2024-117"),
                 amount=found("$18,400.00", "Net change by previous change orders: $18,400.00"), **no_sums())
    f, _ = settle(above, view("image", **no_sums()), view("transcript", **no_sums()), rules)
    for name, value in (("change_order_number", "003"), ("amount", 12345.67)):
        assert (f[name].value, f[name].tier, f[name].support) == (value, "D", ["image", "rules", "transcript"])


def test_amount_and_days_list_the_evidence_of_the_value_they_print():
    # an ocr layer with a wrong digit in both, read twice: by the model and by the rules
    ocr = TEXT.replace("by: $12,345.67", "by: $12,845.67").replace("by 7 calendar", "by 1 calendar")
    wrong = reading(amount=found("$12,845.67", "This change order increases the contract sum by: $12,845.67"),
                    schedule_impact_days=found("1 calendar days", "The contract time is increased by 1 calendar days."), **no_sums())
    f, _ = settle(View("rules", candidates.scan(ocr)[0], ocr), View("text", wrong, ocr), view("image", **no_sums()), exact=False)
    for name, value in (("amount", 12345.67), ("schedule_impact_days", 7)):
        assert (f[name].value, f[name].tier, f[name].support) == (value, "D", ["image"])
        assert f[name].notes == ["a labelled value in the text differs", "readings disagree"]


def test_two_labelled_numbers_cap_the_tier():
    f, _ = settle(view(), view("image"), rivals={"change_order_number": 2})
    assert f["change_order_number"].tier == "B" and "2 different labelled values" in f["change_order_number"].notes[0]


# ---- amount ----------------------------------------------------------------------


@pytest.mark.parametrize("raw, wording, expect", [
    ("$5,000.00", "increase", 5000.0),
    ("$5,000.00", "decrease", -5000.0),
    ("($5,000.00)", "not_stated", -5000.0),
    ("($5,000.00)", "decrease", -5000.0),   # not a double negative
    ("-$5,000.00", "not_stated", -5000.0),
    ("5,000.00 CR", "not_stated", -5000.0),
    ("$5,000.00", "not_stated", 5000.0),
    ("$0.00", "unchanged", 0.0),
    ("$0.00", "unclear", 0.0),              # "(increased) (decreased) (unchanged) by $0.00": zero needs no direction
    ("No change", "unchanged", 0.0),
    ("None", "unchanged", 0.0),
])
def test_amount_sign_without_sums(raw, wording, expect):
    f, _ = settle(view("image", amount=found(raw), amount_direction=wording, **no_sums()))
    assert f["amount"].value == expect


CREDIT = "This change is a credit of $475,455.01 to the contract sum."


@pytest.mark.parametrize("quote, said, expect, noted", [
    (CREDIT, "increase", -475455.01, True),      # a small model did exactly this on two of three readings
    (CREDIT, "decrease", -475455.01, False),
    (CREDIT, "not_stated", -475455.01, False),
    ("Add $475,455.01 to the contract sum.", "decrease", 475455.01, True),
    ("Amount (add/deduct): $475,455.01", "decrease", -475455.01, False),            # both words: the model's call stands
    ("This is not a credit. Amount: $475,455.01", "increase", 475455.01, False),    # a negation: same
    ("Amount: $475,455.01", "decrease", -475455.01, False),                         # no words: same (a ticked box)
])
def test_the_words_beside_the_figure_settle_the_direction(quote, said, expect, noted):
    f, _ = settle(view("image", amount=found("$475,455.01", quote), amount_direction=said, **no_sums()))
    assert f["amount"].value == expect
    assert any("the wording says" in n for n in f["amount"].notes) is noted


def test_the_direction_is_read_off_the_source_when_the_model_quotes_nothing():
    src = TEXT.replace("This change order increases the contract sum by: $12,345.67", "This change order is a credit of $12,345.67.")
    wrong = dict(amount=found("$12,345.67", ""), amount_direction="increase", **no_sums())
    credit = found("$12,345.67", "This change order is a credit of $12,345.67.")
    f, _ = settle(View("text", reading(**wrong), src), View("transcript", reading(**wrong), src),
                  view("image", **{**wrong, "amount": credit}))
    # every reading called it an increase and the page says "a credit of": the wording wins, and a person looks
    assert f["amount"].value == -12345.67 and f["amount"].tier == "D"
    # one reading that saw the credit on its own settles it
    f, _ = settle(View("text", reading(**wrong), src), view("image", **{**wrong, "amount": credit, "amount_direction": "decrease"}))
    assert f["amount"].value == -12345.67 and f["amount"].tier == "A"
    # the same figure on two lines that pull opposite ways settles nothing: back to what the model said
    both = src + "\nPrevious change order added $12,345.67.\n"
    f, _ = settle(View("text", reading(**wrong), both))
    assert f["amount"].value == 12345.67


def test_the_sign_check_goes_by_the_wording_not_by_the_model_that_misread_it():
    f, aux = settle(view("image", amount=found("$475,455.01", CREDIT), amount_direction="increase", **no_sums()))
    assert aux.amount_direction == "decrease"
    assert all(c.ok for c in validate.run(f, aux, None) if c.name == "amount_sign_matches_wording")


def test_days_follow_their_wording_too():
    f, _ = settle(view("image", schedule_impact_days=found("5 calendar days", "The contract time is decreased by 5 calendar days."),
                       days_direction="increase"))
    assert f["schedule_impact_days"].value == -5 and f["schedule_impact_days"].tier == "D"


def test_amount_that_cannot_be_settled_is_not_guessed():
    f, _ = settle(view("image", amount=found("$5,000.00"), amount_direction="unclear", **no_sums()))
    assert f["amount"].value is None and f["amount"].tier == "N2"
    f, _ = settle(view("image", amount=found("$5,000.00"), amount_direction="unchanged", **no_sums()))
    assert f["amount"].value is None and f["amount"].tier == "N2"
    f, _ = settle(view("image", amount=found("approx. 5k"), amount_direction="increase", **no_sums()))
    assert f["amount"].value is None and f["amount"].tier == "N2"
    f, _ = settle(view("image", amount=found("($5,000.00)"), amount_direction="increase", **no_sums()))
    assert f["amount"].tier == "D"


def test_printed_sums_settle_the_sign():
    down = TEXT.replace("$1,280,745.67", "$1,256,054.33")
    v = View("text", reading(amount_direction="not_stated", sum_after=fig("$1,256,054.33", "New contract sum: $1,256,054.33")), down)
    f, _ = settle(v)
    assert f["amount"].value == -12345.67 and f["amount"].tier == "A" and "math" in f["amount"].support


def test_sums_close_to_the_cent_or_not_at_all():
    f, _ = settle(view("image"), exact=False)
    assert f["amount"].tier == "A"
    f, _ = settle(view("image", sum_after=fig("$1,280,745.68")), exact=False)
    assert "math" not in f["amount"].support and f["amount"].tier == "C"


def test_a_bad_ocr_layer_loses_to_a_picture_that_adds_up():
    ocr = TEXT.replace("by: $12,345.67", "by: $12,845.67")
    wrong = View("text", reading(amount=found("$12,845.67", "This change order increases the contract sum by: $12,845.67")), ocr)
    f, _ = settle(wrong, view("image"), exact=False)
    assert f["amount"].value == 12345.67 and f["amount"].tier == "A"


def test_amount_derived_from_sums_is_marked_as_such():
    f, _ = settle(view("image", amount=found(None)), exact=False)
    assert f["amount"].value == 12345.67 and f["amount"].tier == "C"
    assert "taken from the contract sums" in f["amount"].notes[0]


# ---- schedule --------------------------------------------------------------------


@pytest.mark.parametrize("raw, wording, expect, tier", [
    ("14 calendar days", "increase", 14, "B"),
    ("14 calendar days", "decrease", -14, "B"),
    ("( 0 ) days", "unchanged", 0, "B"),
    ("No change", "unchanged", 0, "B"),
    ("TBD", "not_stated", None, "N1"),      # said, but not a number: a clean null
    (None, "not_stated", None, "N1"),
])
def test_days(raw, wording, expect, tier):
    src = TEXT + f"\nTime: {raw}"
    f, _ = settle(View("text", reading(schedule_impact_days=found(raw, f"Time: {raw}" if raw else None), days_direction=wording), src),
                  plain=True)
    assert f["schedule_impact_days"].value == expect and f["schedule_impact_days"].tier == tier


def test_days_that_cannot_be_settled():
    f, _ = settle(view("image", schedule_impact_days=found("14 days"), days_direction="unclear"))
    assert f["schedule_impact_days"].value is None and f["schedule_impact_days"].tier == "N2"
    f, _ = settle(view("image", schedule_impact_days=found("14 days"), days_direction="unchanged"))
    assert f["schedule_impact_days"].value is None


def test_completion_dates_back_the_day_count():
    dates = {"completion_before": fig("June 1, 2026"), "completion_after": fig("June 8, 2026")}
    f, aux = settle(view("image", **dates), exact=False)
    assert f["schedule_impact_days"].tier == "A" and "math" in f["schedule_impact_days"].support
    assert aux.completion == {"before": "2026-06-01", "after": "2026-06-08"}
    f, _ = settle(view("image", schedule_impact_days=found(None), **dates), exact=False)
    assert f["schedule_impact_days"].value == 7 and f["schedule_impact_days"].tier == "C"  # worked out, not read
    # a form that prints both options, and no telling which was meant: the dates moved back, so it is a reduction
    either = found("7 calendar days", "Contract time (increase/decrease): 7 calendar days")
    back = {"completion_before": fig("June 8, 2026"), "completion_after": fig("June 1, 2026")}
    f, _ = settle(view("image", schedule_impact_days=either, days_direction="unclear", **back), exact=False)
    assert (f["schedule_impact_days"].value, f["schedule_impact_days"].tier) == (-7, "A")


# ---- date ------------------------------------------------------------------------


def test_a_signature_date_is_not_the_change_order_date():
    f, _ = settle(view(date=found("3/9/2026", "Owner: /s/ Dana Whitfield   Date: 3/9/2026"), date_kind="signature"))
    # null, and a clean one: we know why there is no date
    assert f["date"].value is None and f["date"].tier == "N1"
    assert f["date"].notes == ["only a signature date; not taken as the change order date"]


def test_a_date_that_does_not_parse_is_a_doubtful_null():
    f, _ = settle(view(date=found("March 45, 2026", "Date: March 45, 2026")))
    assert f["date"].value is None and f["date"].tier == "N2"


def test_an_ambiguous_numeric_date_is_read_month_first_and_says_so():
    src = TEXT.replace("March 5, 2026", "03/05/2026")
    f, _ = settle(View("text", reading(date=found("03/05/2026", "Date: 03/05/2026")), src))
    assert f["date"].value == "2026-03-05" and "numeric date read month first" in f["date"].notes


# ---- approval --------------------------------------------------------------------


@pytest.mark.parametrize("blocks, expect", [
    ([("owner", "signed"), ("contractor", "signed")], "approved"),
    ([("owner", "signed"), ("contractor", "signed"), ("architect", "signed")], "approved"),
    ([("owner", "blank"), ("contractor", "signed")], "pending"),
    ([("owner", "blank"), ("contractor", "blank")], "pending"),
    ([("contractor", "signed")], "pending"),   # one contractor signature is an offer
    ([("owner", "signed")], "approved"),
    ([], None),
])
def test_status_from_signature_blocks(blocks, expect):
    f, _ = settle(view(signatures=sigs(*blocks)), view("image", signatures=sigs(*blocks)))
    assert f["approval_status"].value == expect


def test_an_unreadable_signature_is_not_a_status():
    f, _ = settle(view("image", signatures=sigs(("owner", "unclear"), ("contractor", "signed"))), exact=False)
    assert f["approval_status"].value is None and f["approval_status"].tier == "N2"


def test_a_stamp_beats_signatures():
    void = {"value": "rejected", "quote": "VOID", "sure": 0.9}
    f, _ = settle(view("image", approval=void), exact=False)
    assert f["approval_status"].value == "rejected"


def test_a_form_label_is_not_a_statement():
    label = {"value": "approved", "quote": "Approved by:", "sure": 0.9}
    blank = sigs(("owner", "blank"), ("contractor", "blank"))
    f, aux = settle(view("image", approval=label, signatures=blank), exact=False)
    assert f["approval_status"].value == "pending" and not aux.status_clash


def test_stated_status_against_the_signature_blocks():
    said = {"value": "approved", "quote": "Status: Approved", "sure": 0.9}
    f, aux = settle(view("image", approval=said, signatures=sigs(("owner", "blank"), ("contractor", "signed"))), exact=False)
    assert f["approval_status"].value == "pending" and f["approval_status"].tier == "D" and aux.status_clash


def test_ink_only_shows_in_the_picture():
    blind = view(signatures=sigs(("owner", "blank"), ("contractor", "blank")))  # what a text layer looks like
    f, _ = settle(blind, view("image"))
    assert f["approval_status"].value == "approved" and f["approval_status"].support == ["image"]
    assert f["approval_status"].tier == "C"
    f, _ = settle(blind, view("image"), view("transcript", source=MARKED))
    assert f["approval_status"].value == "approved" and f["approval_status"].tier == "B"


def test_a_transcription_backs_signatures_only_through_its_own_marks():
    # seen with a small model: it transcribed the form without marking the lines, then read three signatures in it
    owner_blank = sigs(("owner", "blank"), ("contractor", "signed"))
    f, _ = settle(view("image", signatures=owner_blank), view("transcript"), exact=False)
    assert f["approval_status"].value == "pending" and f["approval_status"].support == ["image"]
    assert any("marks do not back the signatures" in n for n in f["approval_status"].notes)
    one_mark = TEXT.replace("/s/ Dana Whitfield", "[blank]").replace("/s/ Luis Ortega", "[signed]")
    f, _ = settle(view("image"), view("transcript", source=one_mark), exact=False)  # reads two signatures, the marks show one
    assert f["approval_status"].support == ["image"] and f["approval_status"].tier == "C"
    f, _ = settle(view("image"), view("transcript", source=one_mark, signatures=owner_blank), exact=False)
    assert f["approval_status"].value == "pending" and f["approval_status"].tier == "D"  # approved needs everyone to agree


def test_the_text_layer_decides_when_there_is_no_picture_and_says_so():
    f, _ = settle(view())
    assert f["approval_status"].tier == "C" and "text layer only" in f["approval_status"].notes[0]
    f, _ = settle(view(), plain=True)  # pasted text: what is typed is all there is
    assert f["approval_status"].value == "approved" and f["approval_status"].tier == "B"


def test_status_stated_in_words():
    src = TEXT + "\nStill pending owner sign-off."
    said = {"value": "pending", "quote": "Still pending owner sign-off.", "sure": 0.8}
    f, _ = settle(View("text", reading(approval=said, signatures=[]), src), plain=True)
    assert f["approval_status"].value == "pending" and f["approval_status"].tier == "B"
    made_up = {"value": "approved", "quote": "Approved by the board on 3/1/2026", "sure": 0.8}
    f, _ = settle(View("text", reading(approval=made_up, signatures=[]), src), plain=True)
    assert f["approval_status"].value is None


# ---- document level --------------------------------------------------------------


def test_document_type_and_count_come_from_the_model_readings():
    f, aux = settle(view(document_type="other", change_orders_in_file=1), view("image", document_type="other", change_orders_in_file=3))
    assert aux.doc_type == "other" and aux.count == 3
    _, aux = settle(view(document_type="change_order"), view("image", document_type="request_or_proposal"))
    assert aux.doc_type == "request_or_proposal"  # when in doubt, the less convenient answer
    _, aux = settle(view(document_type="directive"), view("image", document_type="other"))
    assert aux.doc_type == "other"                # and the same tie always falls the same way
    _, aux = settle(view(), view("image"), view("transcript", document_type="other"))
    assert aux.doc_type == "change_order"         # two against one


def test_a_count_the_model_left_out_falls_back_on_the_labels():
    two = TEXT + "\nChange Order No.: 004\n"
    silent = reading()
    silent._skipped = {"change_orders_in_file"}
    _, aux = settle(View("rules", candidates.scan(two)[0], two), View("text", silent, two))
    assert aux.count == 2


# ---- the page, not the model's copy of it ----------------------------------------


@pytest.mark.parametrize("name, raw, quote", [
    ("contract_number", "2024-171", "Contract No.: 2024-171"),    # two digits swapped
    ("contract_number", "2024-11", "Contract No.: 2024-11"),      # cut short
    ("change_order_number", "008", "Change Order No.: 008"),      # a 3 read as an 8
    ("date", "March 8, 2026", "Date: March 8, 2026"),
    ("schedule_impact_days", "17 calendar days", "The contract time is increased by 17 calendar days."),
])
def test_a_misread_value_quoted_with_its_own_misreading_is_dropped(name, raw, quote):
    f, _ = settle(view(**{name: found(raw, quote)}))
    assert f[name].value is None and f[name].tier == "N2" and f[name].dropped


def test_a_misread_amount_is_dropped_even_when_its_quote_is_nearly_right():
    off = found("$12,345.87", "This change order increases the contract sum by: $12,345.87")
    f, _ = settle(view(amount=off, **no_sums()))
    assert f["amount"].value is None and f["amount"].tier == "N2"


def test_the_page_has_the_last_word_on_brackets_and_minus_signs():
    def amount(shown, raw, said="not_stated"):
        src = TEXT.replace("This change order increases the contract sum by: $12,345.67", f"Change order amount: {shown}")
        r = reading(amount=found(raw, f"Change order amount: {raw}"), amount_direction=said, **no_sums())
        return settle(View("text", r, src))[0]["amount"]

    assert amount("($12,345.67)", "$12,345.67").value == -12345.67   # the model copied the figure without its brackets
    assert amount("12,345.67-", "12,345.67").value == -12345.67      # trailing minus
    assert amount("$12,345.67", "$12,345.67").value == 12345.67
    plus = amount("+$12,345.67", "+$12,345.67", "decrease")
    assert plus.tier == "D" and "plus sign" in plus.notes[0]


def test_sums_that_close_against_the_sign_on_the_figure_are_flagged():
    odd = TEXT.replace("by: $12,345.67", "by: ($12,345.67)")
    bracketed = found("($12,345.67)", "This change order increases the contract sum by: ($12,345.67)")
    f, _ = settle(View("text", reading(amount=bracketed), odd))
    assert f["amount"].value == 12345.67 and f["amount"].tier == "D" and "point opposite ways" in f["amount"].notes[0]


@pytest.mark.parametrize("shown", ["$1.2 million", "$12.500", "$45K"])
def test_a_figure_in_a_shape_we_do_not_read_is_not_guessed(shown):
    src = TEXT.replace("This change order increases the contract sum by: $12,345.67", f"Change order amount: {shown}")
    f, _ = settle(View("text", reading(amount=found(shown, f"Change order amount: {shown}"), **no_sums()), src))
    assert f["amount"].value is None and f["amount"].tier == "N2"


def test_a_form_with_no_line_for_earlier_change_orders():
    gap = dict(prior_changes=fig(None), sum_before=fig(None))
    # original + this = new only proves something when it holds
    src = TEXT.replace("$1,250,000.00", "$1,268,400.00")
    f, _ = settle(View("text", reading(original_sum=fig("$1,268,400.00", "Original contract sum: $1,268,400.00"), **gap), src))
    assert "math" in f["amount"].support and f["amount"].tier == "A"
    # when it does not, earlier change orders nobody printed are the likely reason: no proof, and no failure either
    f, aux = settle(view(**gap))
    assert f["amount"].value == 12345.67 and "math" not in f["amount"].support
    assert all(c.ok for c in validate.run(f, aux, TODAY))


@pytest.mark.parametrize("raw, said, expect, tier", [
    ("3 weeks", "increase", None, "N2"),             # something is there, and it is not a count of days
    ("five to ten days", "increase", None, "N2"),
    ("1.5 days", "increase", None, "N2"),
    ("-14 calendar days", "not_stated", -14, "B"),   # the minus is the wording
    ("-14 calendar days", "increase", None, "N2"),   # against "increase", nobody can tell
])
def test_days_that_are_not_a_plain_count(raw, said, expect, tier):
    src = TEXT + f"\nTime: {raw}"
    f, _ = settle(View("text", reading(schedule_impact_days=found(raw, f"Time: {raw}"), days_direction=said), src), plain=True)
    assert (f["schedule_impact_days"].value, f["schedule_impact_days"].tier) == (expect, tier)


AIA = ("CONTRACT INFORMATION: Contract For: General Construction CHANGE ORDER INFORMATION: Change Order Number: 012\n"
       "Date: July 6, 2020 Date: February 19, 2021\n")


def test_two_dates_under_one_label():
    # aia g701-2017 prints the contract date and the change order date side by side. a small model took the first
    first, second = found("July 6, 2020", "Date: July 6, 2020"), found("February 19, 2021", "Date: February 19, 2021")
    f, _ = settle(View("text", reading(date=first), AIA), view("image", date=first))
    assert f["date"].value == "2021-02-19" and f["date"].tier == "B"
    assert "took the one under change order information" in f["date"].notes[0]
    f, _ = settle(View("text", reading(date=second), AIA), view("image", date=second))
    assert f["date"].value == "2021-02-19" and f["date"].tier == "A"
    # without the column headings there is no telling which is which
    f, _ = settle(View("text", reading(date=first), "CHANGE ORDER 12\nDate: July 6, 2020 Date: February 19, 2021\n"))
    assert f["date"].value == "2020-07-06" and f["date"].tier == "C"


# ---- approved only when nothing on the page says otherwise -----------------------


def said(value, quote):
    return {"value": value, "quote": quote, "sure": 0.9}


def test_what_the_text_states_is_heard_while_the_picture_judges_the_ink():
    src = TEXT + "\nStatus: Rejected\n"
    f, aux = settle(View("text", reading(approval=said("rejected", "Status: Rejected")), src), view("image"))
    assert f["approval_status"].value == "rejected" and f["approval_status"].tier == "D" and aux.status_clash
    # the model missed the line, the rules did not
    f, _ = settle(View("rules", candidates.scan(src)[0], src), view(), view("image"))
    assert f["approval_status"].value == "rejected" and f["approval_status"].tier == "D"
    src = TEXT + "\nStatus: Pending\n"
    f, _ = settle(View("text", reading(approval=said("pending", "Status: Pending")), src), view("image"))
    assert f["approval_status"].value == "pending" and f["approval_status"].tier == "D"
    src = TEXT + "\nStatus: Approved\n"
    blank = sigs(("owner", "blank"), ("contractor", "signed"))
    f, _ = settle(View("text", reading(approval=said("approved", "Status: Approved")), src), view("image", signatures=blank))
    assert f["approval_status"].value == "pending" and f["approval_status"].tier == "D"


NO = ("Rejected", "Denied", "Declined", "Cancelled", "Canceled", "Withdrawn", "Disapproved", "Not approved", "Voided")
NOT_YET = ("Pending", "Awaiting approval", "Not yet approved", "Under review", "Draft", "Unsigned", "Not signed", "Approval requested")


@pytest.mark.parametrize("word, expect", [*((w, "rejected") for w in NO), *((w, "pending") for w in NOT_YET)])
def test_a_status_line_the_model_missed_stops_an_approval(word, expect):
    src = TEXT + f"\nStatus: {word}\n"
    rules, missed = View("rules", candidates.scan(src)[0], src), View("text", reading(), src)
    pdf = settle(rules, missed, view("image"), view("transcript", source=MARKED))[0]["approval_status"]
    pasted = settle(rules, missed, plain=True)[0]["approval_status"]
    assert (pdf.value, pdf.tier) == (pasted.value, pasted.tier) == (expect, "D")


def test_the_evidence_listed_for_a_status_is_whoever_said_it():
    # the picture shows two signatures and is overruled: it does not stand behind the "pending" that is printed
    src = TEXT + "\nStatus: Pending\n"
    f, _ = settle(View("rules", candidates.scan(src)[0], src), view(), view("image"))
    assert (f["approval_status"].value, f["approval_status"].support) == ("pending", ["rules"])
    blank = sigs(("owner", "blank"), ("contractor", "signed"))
    f, _ = settle(view("image"), view("transcript", source=MARKED, signatures=blank), exact=False)
    assert (f["approval_status"].value, f["approval_status"].support) == ("pending", ["transcript"])


def test_a_void_stamp_is_not_outvoted_by_a_typed_status():
    src = TEXT + "\nStatus: Approved\n"
    f, _ = settle(view("image", approval=said("rejected", "VOID")),
                  View("text", reading(approval=said("approved", "Status: Approved")), src))
    assert f["approval_status"].value == "rejected" and f["approval_status"].tier == "D"


def test_a_status_the_model_could_not_quote_still_stops_an_approval():
    f, aux = settle(view("image", approval=said("rejected", None)), exact=False)  # both blocks signed
    assert f["approval_status"].value == "pending" and f["approval_status"].tier == "D" and aux.status_clash
    f, aux = settle(view("image", approval=said("approved", None), signatures=sigs(("owner", "blank"), ("contractor", "signed"))),
                    exact=False)
    assert f["approval_status"].value == "pending" and not aux.status_clash  # claiming more than the blocks show changes nothing


def test_signature_lines_nobody_reported_make_the_null_doubtful():
    f, _ = settle(view(signatures=[]), plain=True)
    assert f["approval_status"].value is None and f["approval_status"].tier == "N2"
    f, _ = settle(View("text", reading(signatures=[]), TEXT.split("Owner:")[0]), plain=True)
    assert f["approval_status"].tier == "N1"


def test_a_name_under_an_email_is_not_a_signature():
    email = ("Renee,\nForwarding the details on change order #08.\nTotal add is $242,835.10.\n\n"
             "Thanks,\nSamuel Pruitt\nBrightline Builders, Inc.\n")
    f, _ = settle(View("text", reading(signatures=sigs(("other", "signed"))), email), plain=True)
    status = f["approval_status"]  # one signature would be an offer, so "pending". there is no signature here
    assert status.value is None and status.tier == "N2" and status.notes == [approval._NO_PLACE]
    f, _ = settle(View("text", reading(signatures=sigs(("other", "signed"))), email + "Brightline Builders: /s/ Samuel Pruitt\n"),
                  plain=True)
    assert f["approval_status"].value == "pending" and f["approval_status"].tier == "B"
    f, _ = settle(View("text", reading(approval=said("pending", "Still pending owner sign-off"), signatures=sigs(("other", "signed"))),
                       email + "Still pending owner sign-off.\n"), plain=True)
    assert f["approval_status"].value == "pending" and f["approval_status"].tier == "B"  # words on the page still count
    f, _ = settle(View("text", reading(approval=said("pending", "Still pending owner sign-off"), signatures=sigs(("owner", "blank"))),
                       email + "Still pending owner sign-off.\n"), plain=True)
    assert f["approval_status"].value == "pending" and f["approval_status"].tier == "B"  # and are not doubted for a line they explain
    # an empty line the reading lists is a doubt even when the typed text does not show it
    f, _ = settle(View("text", reading(signatures=sigs(("other", "signed"), ("owner", "blank"))), email), plain=True)
    assert f["approval_status"].value == "pending" and f["approval_status"].tier == "C"
    assert f["approval_status"].notes == [approval._EMPTY_TYPED]


def test_approved_without_the_owner_fails_a_check_unless_it_is_a_subcontract():
    blocks = sigs(("contractor", "signed"), ("other", "signed"))
    f, aux = settle(view(signatures=blocks), plain=True)  # a prime contract, and the owner's empty line was skipped
    assert f["approval_status"].value == "approved" and not aux.subcontract
    assert [c.name for c in validate.run(f, aux, TODAY) if not c.ok] == ["owner_signed"]
    sub = TEXT.replace("CHANGE ORDER", "SUBCONTRACT CHANGE ORDER", 1).replace("Owner:", "Subcontractor:")
    f, aux = settle(View("text", reading(signatures=blocks), sub), plain=True)
    assert aux.subcontract and all(c.ok for c in validate.run(f, aux, TODAY))


def test_no_change_in_words_is_zero_and_figures_we_cannot_read_are_not():
    src = TEXT.replace("This change order increases the contract sum by: $12,345.67", "Change order amount: No change")
    f, _ = settle(View("text", reading(amount=found("No change", "Change order amount: No change"), amount_direction="unchanged",
                                       **no_sums()), src))
    assert f["amount"].value == 0
    two = "Amount of this change order: $1,250.00 and $1,300.00 (see attached)"
    src = TEXT.replace("This change order increases the contract sum by: $12,345.67", two)
    f, _ = settle(View("text", reading(amount=found("$1,250.00 and $1,300.00", two), amount_direction="unchanged", **no_sums()), src))
    assert f["amount"].value is None and f["amount"].tier == "N2"


def test_readings_that_disagree_on_what_a_date_is():
    signed = found("3/9/2026", "Owner: /s/ Dana Whitfield   Date: 3/9/2026")
    # one reading took the date beside the owner's signature for the date of the change order
    f, _ = settle(view("image", date=signed, date_kind="issue"), view("transcript", source=MARKED, date=signed, date_kind="signature"),
                  exact=False)
    assert f["date"].value == "2026-03-09" and f["date"].tier == "C"
    assert f["date"].notes[0] == "another reading saw this date only beside a signature"
    # with the page to hold it against, the claim does not stand: the only 3/9/2026 is on the owner's line.
    # not a clean null either, because the date the document does carry was missed
    f, _ = settle(view(date=signed, date_kind="issue"), view("image", date=signed, date_kind="signature"))
    assert f["date"].value is None and f["date"].tier == "N2"
    assert f["date"].notes == ["a date was read as the document's, but the page shows it only beside a signature"]
    # a reading that only found the signature date says nothing against the date line another one read
    f, _ = settle(view(), view("image", date=signed, date_kind="signature"), plain=True)
    assert f["date"].value == "2026-03-05" and f["date"].tier == "B" and not f["date"].notes


def test_a_stated_status_counts_even_when_the_pictures_disagree():
    src = TEXT + "\nStatus: Rejected\n"
    blank = sigs(("owner", "blank"), ("contractor", "signed"))
    f, _ = settle(View("text", reading(approval=said("rejected", "Status: Rejected")), src),
                  view("image"), view("transcript", source=MARKED, signatures=blank))
    assert f["approval_status"].value == "rejected" and f["approval_status"].tier == "D"


def test_a_name_with_and_without_its_title_is_one_answer():
    src = TEXT.replace("Requested by: City Facilities Department", "Requested by: Tom Gallagher, Project Engineer")
    line = "Requested by: Tom Gallagher, Project Engineer"
    full, bare = found("Tom Gallagher, Project Engineer", line), found("Tom Gallagher", line)
    f, _ = settle(View("text", reading(requested_by=full), src), View("image", reading(requested_by=bare), src))
    assert (f["requested_by"].value, f["requested_by"].tier) == ("Tom Gallagher, Project Engineer", "A")
    assert "readings disagree" not in f["requested_by"].notes
    # the title alone is another answer: which one is right is for a person to say
    role = found("Project Engineer", line)
    f, _ = settle(View("text", reading(requested_by=full), src), View("image", reading(requested_by=role), src))
    assert f["requested_by"].tier == "D"


# ---- brackets that repeat an amount written out in words ---------------------------

IN_WORDS = TEXT.replace("This change order increases the contract sum by: $12,345.67",
                        "The price for this change is Twelve Thousand Five Hundred Dollars\n($12,500.00), to be added to the contract sum.")


@pytest.mark.parametrize("raw, quote", [
    ("$12,500.00", None),              # the words end the line above the figure
    ("$12,500.00", "($12,500.00)"),
    ("($12,500.00)", "($12,500.00), to be added to the contract sum."),
])
def test_brackets_after_the_amount_in_words_do_not_negate(raw, quote):
    r = lambda: reading(amount={"raw": raw, "quote": quote, "sure": 0.9}, **no_sums())
    f, _ = settle(View("text", r(), IN_WORDS), View("image", r(), IN_WORDS))
    assert (f["amount"].value, f["amount"].tier, f["amount"].notes) == (12500.0, "A", [])


def test_a_picture_reading_borrows_the_typed_page_for_what_stands_before_the_brackets():
    r = lambda: reading(amount={"raw": "$12,500.00", "quote": "($12,500.00)", "sure": 0.9}, **no_sums())
    f, _ = settle(View("text", r(), IN_WORDS),
                  view("image", amount={"raw": "$12,500.00", "quote": "($12,500.00)", "sure": 0.9}, **no_sums()))
    assert (f["amount"].value, f["amount"].tier, f["amount"].notes) == (12500.0, "A", [])
    # on a scan there is no typed page to ask: the brackets in the quote stand, against the wording, and a person looks
    f, _ = settle(view("image", amount={"raw": "$12,500.00", "quote": "($12,500.00)", "sure": 0.9}, **no_sums()), exact=False)
    assert f["amount"].tier == "D" and "figure is in parentheses but the wording says increase" in f["amount"].notes


def test_brackets_under_a_heading_still_negate():
    src = IN_WORDS.replace("Twelve Thousand Five Hundred Dollars\n($12,500.00), to be added to the contract sum.",
                           "as follows.\nChange in Dollars: ($12,500.00)")
    r = lambda: reading(amount=found("$12,500.00", "Change in Dollars: ($12,500.00)"), amount_direction="not_stated", **no_sums())
    f, _ = settle(View("text", r(), src), View("image", r(), src))
    assert f["amount"].value == -12500.0


def test_a_time_change_said_to_be_open_is_a_clean_null():
    src = TEXT.replace("The contract time is increased by 7 calendar days.", "Schedule: time extension TBD pending material lead times.")
    line = "Schedule: time extension TBD pending material lead times."
    r = lambda: reading(schedule_impact_days=found("TBD pending material lead times.", line), days_direction="unclear",
                        days_kind="not_stated")
    f, _ = settle(View("text", r(), src), View("image", r(), None))
    assert (f["schedule_impact_days"].value, f["schedule_impact_days"].tier, f["schedule_impact_days"].notes) == (None, "N1", [])
    # a time change that is there and is not a count of days is another matter: a person looks
    weeks = lambda: reading(schedule_impact_days=found("3 weeks", "Schedule: 3 weeks"), days_direction="increase", days_kind="not_stated")
    f, _ = settle(View("text", weeks(), src.replace("time extension TBD pending material lead times", "3 weeks")))
    assert f["schedule_impact_days"].value is None and f["schedule_impact_days"].tier == "N2"


def test_the_sentence_with_the_figure_decides_when_the_line_argues_both_ways():
    two = "This change is a credit of $12,345.67 to the contract sum. It extends the\ncontract time by 7 calendar days."
    src = TEXT.replace("This change order increases the contract sum by: $12,345.67", two)
    r = lambda: reading(amount={"raw": "$12,345.67", "quote": None, "sure": 0.9}, amount_direction="increase", **no_sums())
    f, _ = settle(View("text", r(), src), View("transcript", r(), src))
    assert f["amount"].value == -12345.67
    assert f["amount"].tier == "D"   # no reading saw the credit on its own: the wording decided, and a person looks


@pytest.mark.parametrize("raw, amount, days, line", [
    ("$12,345.67", -12345.67, 7, "This change decreases the contract sum by $12,345.67. 7 calendar days are added to the contract time."),
    ("$12,345", -12345, 14, "This change is a credit of $12,345, 14 calendar days added."),
    ("$12,345.67", 12345.67, -7, "The contract time is reduced by 7 calendar days. $12,345.67 is added to the contract sum."),
    # ocr spacing ends nothing
    ("$ 12, 345. 67", -12345.67, 7, "This change is a credit of $ 12, 345. 67. 7 calendar days are added to the contract time."),
])
def test_a_figure_goes_by_its_own_words_when_the_next_sentence_begins_with_a_number(raw, amount, days, line):
    src = TEXT.replace("This change order increases the contract sum by: $12,345.67", line)
    for said in ("increase", "decrease"):  # right about one of the two and wrong about the other
        r = reading(amount=found(raw, line), amount_direction=said, schedule_impact_days=found(f"{abs(days)} calendar days", line),
                    days_direction=said, **no_sums())
        f, _ = settle(View("text", r, src), plain=True)
        assert (f["amount"].value, f["schedule_impact_days"].value) == (amount, days)
        assert {f["amount"].tier, f["schedule_impact_days"].tier} == {"B", "D"}


def test_a_row_of_signature_dates_is_not_two_dates_under_one_label():
    # signed the day it was issued: the change order's date is also the first date in the signature row
    src = TEXT.replace("Owner: /s/ Dana Whitfield   Date: 3/9/2026\nContractor: /s/ Luis Ortega   Date: 3/6/2026",
                       "Recommended by: Engineer  Accepted by: Contractor\nDate: 03/05/2026 Date: 03/09/2026")
    signed = [{"party": "engineer", "state": "signed", "date": "03/05/2026"},
              {"party": "contractor", "state": "signed", "date": "03/09/2026"}]
    f, _ = settle(View("text", reading(signatures=signed), src), view("image", signatures=signed))
    assert (f["date"].value, f["date"].tier, f["date"].notes) == ("2026-03-05", "A", [])
    # nobody reported those dates as signature dates: the row could be a contract date beside the change order's
    f, _ = settle(View("text", reading(signatures=[]), src), view("image", signatures=[]))
    assert f["date"].tier == "C" and "another date shares the label on that line" in f["date"].notes


def test_a_picture_reading_without_a_quote_gets_its_wording_from_the_typed_page():
    credit = TEXT.replace("This change order increases the contract sum by: $12,345.67",
                          "This change is a credit of $12,345.67 to the contract sum.")
    bare = {"raw": "$12,345.67", "quote": None, "sure": 0.9}
    saw = lambda said: reading(amount=bare, amount_direction=said, **no_sums())
    f, _ = settle(View("text", saw("decrease"), credit), View("image", saw("increase"), None))
    assert (f["amount"].value, f["amount"].tier) == (-12345.67, "A")
    assert f["amount"].notes == ["the wording says decrease; the model read it as increasing"]
    # ocr text is not a page to borrow from: the two readings disagree and a person looks
    f, _ = settle(View("text", saw("decrease"), credit), View("image", saw("increase"), None), exact=False)
    assert f["amount"].tier == "D"


def test_one_signature_is_nothing_against_a_stated_approval():
    # seen with a small model: it reported the sign-off of an email as a signature block
    line = "Victor approved it on the phone this morning, so consider it approved."
    src = TEXT.split("Owner:")[0] + line + "\n\nRegards,\nElena Sokolova\n"
    signed_off = sigs(("other", "signed"))
    f, aux = settle(View("text", reading(approval=said("approved", line), signatures=signed_off), src), plain=True)
    assert f["approval_status"].value == "approved" and not aux.status_clash and aux.status_stated
    assert all(c.ok for c in validate.run(f, aux, TODAY))  # nobody signed for the owner, but the page says approved
    # a signature that is there to see is no objection either: an offer, on a page that says it was taken
    offer = TEXT.split("Owner:")[0] + "Contractor: /s/ Luis Ortega   Date: 3/6/2026\nStatus: Approved\n"
    taken = reading(approval=said("approved", "Status: Approved"), signatures=sigs(("contractor", "signed")))
    f, aux = settle(View("text", taken, offer), plain=True)
    assert (f["approval_status"].value, f["approval_status"].tier, aux.status_clash) == ("approved", "B", False)
    # an empty line is another matter
    owner_blank = signed_off + sigs(("owner", "blank"))
    f, aux = settle(View("text", reading(approval=said("approved", line), signatures=owner_blank), src), plain=True)
    assert f["approval_status"].value == "pending" and aux.status_clash
    # without the sentence there is nothing: a name under a letter is not a signature, so not an offer either
    f, aux = settle(View("text", reading(signatures=signed_off), src), plain=True)
    assert f["approval_status"].value is None and f["approval_status"].tier == "N2" and not aux.status_stated


def test_two_looks_at_the_page_outweigh_a_text_layer_that_does_not_cover_it():
    # a scanned form with a typed attachment: the text reading only ever saw the attachment
    chart = "Reason codes: design error or omission; differing site conditions; county convenience"
    blind = View("text", reading(description=found(chart, chart)), "--- page 2 ---\n" + chart)
    f, _ = settle(blind, view("image", source=None), view("transcript", source=MARKED), exact=False)
    assert f["description"].value.startswith("Replace corroded steel lintels")
    assert f["description"].tier == "D" and "readings disagree" in f["description"].notes


def test_a_date_the_page_only_shows_on_signature_lines_is_not_the_document_date():
    # seen on a county form with no date of its own: both looks called the contractor's signing date the issue date
    form = "CHANGE ORDER NUMBER: 1\nProject Name: County Road Seal Coat\nTHE CONTRACTOR Date 4/1/2025\nBy Luis Ortega\n"
    blocks = [{"party": "contractor", "state": "signed", "date": "4/1/2025"}]
    took = dict(date=found("4/1/2025", None), date_kind="issue", signatures=blocks)
    f, _ = settle(view("image", source=None, **took), View("transcript", reading(**took), form), exact=False)
    assert f["date"].value == "2025-04-01" and f["date"].tier == "C" and f["date"].support == ["image"]
    assert "a date was read as the document's, but the page shows it only beside a signature" in f["date"].notes
    # the same date on a line of its own is the document's, whoever signed that day
    dated = form.replace("Project Name", "Date: 4/1/2025\nProject Name")
    f, _ = settle(view("image", source=None, **took), View("transcript", reading(**took), dated), exact=False)
    assert f["date"].value == "2025-04-01" and f["date"].tier == "B"
    assert f["date"].notes == ["numeric date read month first"]
    # and a date nobody reported a signature for is left alone
    f, _ = settle(View("transcript", reading(date=found("4/1/2025", None), signatures=[]), form), exact=False)
    assert f["date"].value == "2025-04-01"


def test_a_date_in_a_row_under_the_signers_needs_no_signature_reported_for_it():
    # an agency form with no date of its own: the readings listed two of the three signers and took the third one's date
    page = TEXT.replace("Date: March 5, 2026\n", "").split("Owner:")[0]
    agency = page + ("Recommended by: Resident EngineerAccepted by: Contractor Approved by: Director of Public Works\n"
                     "Elena Sokolova Samuel Pruitt Priya Raman\nDate: 06/02/2025 Date: 06/05/2025 Date: 06/08/2025\n")
    took = reading(date=found("06/02/2025", "Date: 06/02/2025"), signatures=[
        {"party": "contractor", "state": "signed", "date": "06/05/2025"}, {"party": "owner", "state": "signed", "date": "06/08/2025"}])
    f, _ = settle(View("text", took, agency), View("image", took))  # the picture's claim is held against the typed page
    assert (f["date"].value, f["date"].tier) == (None, "N2")
    assert f["date"].notes == ["a date was read as the document's, but the page shows it only beside a signature"]
    for blocks in ("Contractor Subcontractor\nSamuel Pruitt Renee Castillo\nDate: 06/02/2025 Date: __________\n",
                   "Owner          Contractor\nDate: 06/02/2025          Date: [blank]\n"):
        assert settle(View("text", took, page + blocks))[0]["date"].value is None
    # a line of its own is the document's date, whoever signed that day
    f, _ = settle(View("text", took, agency.replace("Project:", "Date: 06/02/2025\nProject:")))
    assert f["date"].value == "2025-06-02"
    # two dates in a heading have the names under them, not over them: still two dates that share a label
    heading = "CHANGE ORDER 12\nDate: 06/02/2025 Date: 06/05/2025\nOWNER: City of Fresno CONTRACTOR: Apex Builders\n"
    f, _ = settle(View("text", took, heading))
    assert (f["date"].value, f["date"].tier, f["date"].notes[0]) == ("2025-06-02", "C", "another date shares the label on that line")


def test_a_typed_date_is_not_counted_against_the_ink_a_picture_shows():
    # a date of its own in the heading, and the owner signed by hand that same day. the text layer shows the date once
    # and the picture reports one signature with it: nothing is left over only if the two are taken for the same place
    page = ("CHANGE ORDER NO. 4\nOwner: City of Dunmore\nContractor: Hale Construction\nDate: 03/04/2025\n"
            "OWNER                 CONTRACTOR\nBy: ____________      By: ____________\nDate: ________        Date: ________\n")
    ink = [{"party": "owner", "state": "signed", "date": "3/4/2025"}, {"party": "contractor", "state": "signed", "date": "3/3/2025"}]
    heading = found("03/04/2025", "Date: 03/04/2025")
    f, _ = settle(View("text", reading(date=heading, signatures=sigs(("owner", "blank"), ("contractor", "blank"))), page),
                  view("image", date=heading, signatures=ink))
    assert (f["date"].value, f["date"].tier, f["date"].support) == ("2025-03-04", "A", ["image", "text"])


def test_a_public_owner_signs_through_an_office():
    # seen on a county form: the date stands on the contractor's line and under the commissioner's, and nowhere else
    form = ("CHANGE ORDER NUMBER: 1\nAmount added by this change order: $539,623.96\nTHE CONTRACTOR Date 8/31/2023\nBy\n"
            "RECOMMENDED FOR EXECUTION:\nCounty Commissioner Precinct 1 Date\n8/31/2023 APPROVED REQUEST APPROVAL\n")
    blocks = [{"party": "contractor", "state": "signed", "date": "8/31/2023"}, {"party": "owner", "state": "signed", "date": "8/31/2023"}]
    took = reading(date=found("8/31/2023", None), signatures=blocks)
    f, _ = settle(View("text", took, form))
    assert (f["date"].value, f["date"].tier) == (None, "N2")
    assert f["date"].notes == ["a date was read as the document's, but the page shows it only beside a signature"]
    # the same date on a line that names nobody who signs is left alone
    f, _ = settle(View("text", took, form.replace("County Commissioner Precinct 1 Date", "Work completed on")))
    assert f["date"].value == "2023-08-31"


def test_an_approval_line_left_open_is_not_outvoted_by_the_signatures_that_are_there():
    # seen on a county form with a small model: both looks listed the lines that were signed and skipped the empty ones
    form = ("CHANGE ORDER NUMBER: 1\nTHE CONTRACTOR Date 11/26/2025\nBy [signed]\n"
            "RECOMMENDED FOR EXECUTION: County Construction Staff Date 11/26/25 [signed]\n"
            "3rd Party Signature Date\n"
            "APPROVED: Presiding Officer of the Commissioners Court Date\n")
    seen = dict(signatures=sigs(("contractor", "signed"), ("owner", "signed")), **no_sums())
    two = sigs(("contractor", "signed"), ("other", "signed"))
    listed = reading(signatures=two, **no_sums())
    status = settle(view("image", **seen), View("transcript", listed, form), exact=False)[0]["approval_status"]
    assert (status.value, status.tier) == ("pending", "D")
    assert "the line that heads the approval shows no signature and no date" in status.notes
    # signed and dated it is an approval, and the mark may sit on the line below
    for line in ("Court Date 12/2/25 [signed]\n", "Court Date\n[signed] 12/2/25\n"):
        whole = View("transcript", listed, form.replace("Court Date\n", line))
        status = settle(view("image", **seen), whole, exact=False)[0]["approval_status"]
        assert (status.value, status.tier, status.notes) == ("approved", "B", [])
    # a sentence that ends in "date" is not an empty slot
    prose = View("transcript", listed, form.replace("Court Date\n", "Court Date 12/2/25 [signed]\nApproved: a new completion date\n"))
    assert settle(view("image", **seen), prose, exact=False)[0]["approval_status"].value == "approved"
    # a transcription with no marks at all still shows that nobody dated the line
    bare = View("transcript", listed, form.replace(" [signed]", ""))
    status = settle(view("image", **seen), bare, exact=False)[0]["approval_status"]
    assert (status.value, status.tier) == ("pending", "D") and not any("they were not counted" in n for n in status.notes)
    # a page that says approved in words against that open line: pending, and the check on the two fails
    stated = {"value": "approved", "quote": "Status: Approved", "sure": 0.9}
    worded = View("transcript", reading(approval=stated, signatures=two, **no_sums()), form + "Status: Approved\n")
    f, aux = settle(view("image", **seen), worded, exact=False)
    assert (f["approval_status"].value, f["approval_status"].tier, aux.status_clash) == ("pending", "D", True)


def test_boxes_a_form_prints_beside_each_signer_are_not_a_status():
    # seen on a county form: "[ ] APPROVED [ ] REQUEST APPROVAL" under five empty signature lines, read as approved
    boxes = TEXT + "County Judge Date\nAPPROVED REQUEST APPROVAL\n"
    said = {"value": "approved", "quote": "APPROVED", "sure": 0.9}
    status = settle(View("text", reading(approval=said), boxes), view("image"))[0]["approval_status"]
    assert (status.value, status.tier, status.support) == ("approved", "C", ["image"])  # the picture alone: a person checks


def test_an_empty_line_read_from_a_transcription_without_marks_still_stops_an_approval():
    # seen with a small model: the first look skipped the empty lines, the second listed one but had left no marks
    listed = sigs(("contractor", "signed"), ("owner", "blank"))
    status = settle(view("image"), view("transcript", signatures=listed), exact=False)[0]["approval_status"]
    assert (status.value, status.tier) == ("pending", "D")
    assert any("the empty line read from it still counts" in n for n in status.notes)
    assert not any("they were not counted" in n for n in status.notes)

