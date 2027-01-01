from co_extract import confidence
from co_extract.tiers import Field
from co_extract.validate import Check


def fields(**tiers):
    base = {"project_name": "A", "amount": "A", "requested_by": "N1"}
    return {k: Field(None if t.startswith("N") else "x", t) for k, t in {**base, **tiers}.items()}


def test_fitted_stays_near_the_starting_point_until_there_is_data():
    assert confidence.fitted(0, 0, 0.70) == 0.70                          # a tier nobody has seen keeps its prior
    assert confidence.fitted(3, 3, 0.70) < confidence.REVIEW_THRESHOLD    # three lucky fields do not clear a weak tier
    assert confidence.fitted(30, 30, 0.70) > confidence.REVIEW_THRESHOLD  # thirty do
    assert confidence.fitted(20, 20, 0.97) < 1.0
    assert confidence.fitted(0, 20, 0.97) > 0.0


def test_priors_when_nothing_has_been_fitted():
    tab, note = confidence.table_for("any-model")
    assert tab["provisional"] is True and note is None
    assert [confidence.score(t, tab) for t in confidence.TIERS] == [0.97, 0.90, 0.70, 0.35, 0.93, 0.50]


def test_a_table_measured_on_one_model_is_not_used_for_another():
    fitted = {"threshold": 0.85, "model": "small-model", "fitted_on": "21 labelled documents",
              "tiers": {t: {"confidence": 0.5} for t in confidence.TIERS}}
    assert confidence.table_for("small-model", fitted) == (fitted, None)
    tab, note = confidence.table_for("other-model", fitted)
    assert tab["provisional"] is True and "small-model" in note and "other-model" in note
    tab, note = confidence.table_for(None, fitted)  # no key: regex rules on their own
    assert tab["provisional"] is True and "no model" in note
    assert confidence.table_for("any-model", confidence.starting())[1] is None


def test_each_model_keeps_its_own_table():
    small = {"threshold": 0.85, "model": "small-model", "tiers": {t: {"confidence": 0.5} for t in confidence.TIERS}}
    big, rules = {**small, "model": "big-model"}, {**small, "model": None}
    for tab in (small, big, rules):
        confidence.keep(tab)
    assert list(confidence.tables()) == ["big-model", "no model", "small-model"]
    assert confidence.table_for("small-model") == (small, None) and confidence.table_for("big-model") == (big, None)
    assert confidence.table_for(None) == (rules, None)  # the regex rules on their own were fitted too
    tab, note = confidence.table_for("new-model")
    assert tab["provisional"] is True and "new-model" in note and "big-model, no model, small-model" in note
    confidence.keep({**small, "tiers": {t: {"confidence": 0.6} for t in confidence.TIERS}})  # a refit replaces its own table only
    assert confidence.score("A", confidence.table_for("small-model")[0]) == 0.6 and confidence.table_for("big-model")[0] == big


def test_nothing_to_review_when_every_field_is_backed():
    tab = confidence.starting()
    assert confidence.review(fields(), [], [], tab) == []
    assert confidence.review(fields(project_name="B"), [], [], tab) == []


def test_reasons_name_the_field_and_the_cause():
    tab = confidence.starting()
    f = fields(amount="C", requested_by="N2")
    f["amount"].notes.append("readings disagree")
    reasons = confidence.review(f, [], [], tab)
    assert reasons == ["amount: low confidence, 0.70 (readings disagree)", "requested_by: null is doubtful, 0.50"]


def test_failed_checks_and_problems_are_reasons_too():
    tab = confidence.starting()
    failed = [Check("contract_sums_add_up", False, ("amount",), "1 + 2 vs 4")]
    reasons = confidence.review(fields(), failed, ["image reading failed: timeout"], tab)
    assert reasons == ["image reading failed: timeout", "contract_sums_add_up: 1 + 2 vs 4"]


def test_a_disagreement_goes_to_a_person_whatever_the_table_says():
    lucky = {"threshold": 0.85, "tiers": {t: {"confidence": 0.9} for t in confidence.TIERS}}  # fitted on a kind sample
    reasons = confidence.review(fields(amount="D", requested_by="N2", project_name="C"), [], [], lucky)
    assert reasons == ["amount: low confidence, 0.90", "requested_by: null is doubtful, 0.90"]


def test_the_threshold_comes_from_the_table():
    tab = {"threshold": 0.95, "tiers": {t: {"confidence": p} for t, p in confidence.PRIOR.items()}}
    assert len(confidence.review(fields(project_name="B"), [], [], tab)) == 2  # B at 0.90 and N1 at 0.93 now fall short
