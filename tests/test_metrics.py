"""the arithmetic behind the report, on made-up records. nothing here runs the pipeline."""

import json
from pathlib import Path

import evaluate as ev
import pytest

from co_extract import confidence


def field(grade="right", tier="A", conf=0.97, sure=0.9, scored=True, value="x", label="x"):
    return {"value": value, "label": label, "scored": scored, "grade": grade, "tier": tier, "support": [],
            "confidence": conf, "model_sure": sure}


def record(doc_id, fields, needs_review=False, review_label=False, split="test", **extra):
    return {"id": doc_id, "source": "synthetic", "split": split, "checked": True, "traits": [], "review_label": review_label,
            "needs_review": needs_review, "reasons": ["amount: low confidence, 0.70"] if needs_review else [], "notes": [],
            "fields": fields, **extra}


def test_grading():
    assert ev.grade("amount", 100.0, 100.0) == "right"
    assert ev.grade("amount", None, None) == "right"            # a correct null
    assert ev.grade("amount", 100.0, -100.0) == "wrong"
    assert ev.grade("contract_number", "C-1", None) == "made_up"
    assert ev.grade("contract_number", None, "C-1") == "missed"
    assert ev.grade("change_order_number", "CO-007", "7") == "right"  # same normalisation as the pipeline


def test_wilson_interval():
    lo, hi = ev.wilson(9, 10)
    assert lo == pytest.approx(0.596, abs=0.002) and hi == pytest.approx(0.982, abs=0.002)
    assert ev.wilson(0, 0) == (0.0, 1.0)
    lo, hi = ev.wilson(50, 50)
    assert lo == pytest.approx(0.929, abs=0.002) and hi == 1.0


def test_auroc():
    assert ev.auroc([(0.9, True), (0.8, True), (0.3, False)]) == 1.0
    assert ev.auroc([(0.2, True), (0.9, False)]) == 0.0
    assert ev.auroc([(0.5, True), (0.5, False)]) == 0.5          # a tie is a coin
    assert ev.auroc([(0.9, True), (0.5, True), (0.5, False), (0.1, False)]) == pytest.approx(0.875)
    assert ev.auroc([(0.9, True)]) is None                       # nothing wrong to tell apart


def test_upper_bound_on_the_error_rate():
    assert ev.upper_bound(0, 59) == pytest.approx(0.0495, abs=0.001)  # 59 clean ones to claim "under 5%"
    assert ev.upper_bound(0, 10) == pytest.approx(0.259, abs=0.001)
    assert ev.upper_bound(1, 10) == pytest.approx(0.394, abs=0.001)  # exact binomial, same formula for any count
    assert ev.upper_bound(10, 10) == 1.0
    assert ev.upper_bound(0, 0) is None


def test_fit_counts_each_tier():
    recs = [record("a", {"x": field(tier="A"), "y": field(tier="A"), "z": field("wrong", tier="C"),
                         "n": field(tier="N1", value=None, label=None)})]
    tab = ev.fit(recs, "some-model")
    assert tab["tiers"]["A"] == {"confidence": confidence.fitted(2, 2, 0.97), "right": 2, "seen": 2}
    assert tab["tiers"]["C"]["confidence"] == confidence.fitted(0, 1, 0.70)
    assert tab["tiers"]["B"] == {"confidence": 0.9, "right": 0, "seen": 0}   # never seen: keeps its starting value
    assert tab["tiers"]["D"]["confidence"] < tab["tiers"]["C"]["confidence"] < confidence.REVIEW_THRESHOLD
    assert tab["model"] == "some-model" and tab["threshold"] == confidence.REVIEW_THRESHOLD
    assert set(tab["tiers"]) == set(confidence.TIERS)


def test_fit_never_lets_a_weaker_tier_claim_more():
    # by luck of a small sample, C looks better than B here
    fields = {f"b{i}": field("right" if i < 6 else "wrong", tier="B") for i in range(10)}
    fields |= {f"c{i}": field(tier="C") for i in range(4)}
    fields |= {f"a{i}": field(tier="A") for i in range(30)}
    tiers = ev.fit([record("a", fields)], None)["tiers"]
    assert tiers["B"]["confidence"] == tiers["C"]["confidence"] == confidence.fitted(10, 14, 0.80)  # pooled, prior halfway
    assert tiers["B"]["pooled_with"] == ["C"] and tiers["B"]["seen"] == 10
    order = [tiers[t]["confidence"] for t in ("A", "B", "C", "D")]
    assert order == sorted(order, reverse=True)


def test_unclear_fields_do_not_count():
    recs = [record("a", {"x": field(), "y": field("wrong", scored=False)})]
    assert ev.accuracy(recs) == 1.0
    assert list(ev.observations(recs)) == [("A", True)]


def test_summary_separates_the_two_ways_of_being_wrong():
    recs = [
        record("ok", {"x": field(), "y": field()}),
        record("silent", {"x": field(), "y": field("wrong", value="1", label="2")}),            # wrong and not flagged
        record("caught", {"x": field("wrong", tier="D", conf=0.35)}, needs_review=True),        # wrong, flagged: fine
        record("fussy", {"x": field(tier="C", conf=0.7)}, needs_review=True),                   # right, flagged anyway
        record("trap", {"x": field()}, needs_review=False, review_label=True),                  # needed a person, got none
    ]
    s = ev.summarise(recs)
    assert s["documents"] == 5 and s["fields"] == 7 and s["accuracy"] == pytest.approx(5 / 7)
    assert [(d, n) for d, n, _ in s["silent"]] == [("silent", "y")]
    # the limit is on documents: one of the three accepted ones carried a silent error
    assert s["silent_docs"] == ["silent"] and s["accepted"] == 3
    assert s["silent_bound"] == pytest.approx(ev.upper_bound(1, 3))
    assert [r["id"] for r in s["caught"]] == ["caught"]
    assert [r["id"] for r in s["false_flags"]] == ["fussy"] and s["clean"] == 4
    assert [r["id"] for r in s["missed_flags"]] == ["trap"] and s["needs"] == 1
    assert s["by_tier"]["A"]["n"] == 5 and s["by_tier"]["A"]["right"] == 4
    assert s["risk_coverage"][0] == {"at_least": 0.97, "kept": 5, "share": pytest.approx(5 / 7), "errors": 1}


def test_bootstrap_resamples_documents():
    recs = [record(str(i), {"x": field("right" if i % 4 else "wrong")}) for i in range(40)]
    lo, hi = ev.bootstrap(recs, ev.accuracy, rounds=400)
    assert lo < 0.75 < hi and 0.5 < lo and hi <= 1.0
    assert ev.bootstrap(recs[:1], ev.accuracy) is None


def test_a_crashed_document_counts_as_nine_nulls_and_a_flag():
    class Boom:
        usage = {}

        def read(self, **_):
            raise RuntimeError("anything")

    doc = {"id": "boom", "file": "samples/synthetic/E01_email.txt", "review": False, "unclear": [],
           "expect": {name: "x" for name in ev.FIELDS}}
    rec = ev.run_one(doc, Boom(), confidence.table(Path("no-such-table.json")))
    assert rec["crashed"] == "RuntimeError: anything" and rec["needs_review"] is True
    assert {f["grade"] for f in rec["fields"].values()} == {"missed"} and {f["tier"] for f in rec["fields"].values()} == {"N2"}
    s = ev.summarise([record("ok", {"x": field()}), rec])
    assert s["crashed"] == ["boom"] and s["documents"] == 2 and s["accepted"] == 1 and s["fields"] == 10
    assert "Crashed on: boom." in "\n".join(ev.section("t", [rec]))


def test_the_two_rankings_are_compared_on_the_same_fields():
    # the model gave its own number on two fields only; ours is scored on those two, and on all four
    recs = [record("a", {"w": field(conf=0.97, sure=0.9), "x": field("wrong", conf=0.35, sure=0.95),
                         "y": field(conf=0.97, sure=None), "z": field("wrong", conf=0.97, sure=None)})]
    s = ev.summarise(recs)
    assert s["said"] == 2 and s["auroc_confidence_same"] == 1.0 and s["auroc_model_sure"] == 0.0
    assert s["auroc_confidence"] == pytest.approx(0.75)


def test_report_section_reads_like_the_numbers():
    recs = [record("silent", {"amount": field("wrong", value=5.0, label=-5.0)}),
            record("fussy", {"amount": field(tier="C", conf=0.7)}, needs_review=True)]
    text = "\n".join(ev.section("Held-out", recs))
    assert "2 documents, 2 scored fields. Field accuracy 50.0%" in text
    assert "| amount | 1/2 | 1 | 0 | 0 |" in text
    assert "Silent errors (a wrong field in a document that was not flagged): 1 fields, in 1 of 1 accepted documents." in text
    assert "silent amount: got `5.0`, label `-5.0` (tier A, wrong)" in text
    assert "False flags (every field right, flagged anyway): 1 of 2 clean documents." in text
    assert "fussy: amount: low confidence, 0.70" in text


def test_a_run_served_from_the_cache_reports_no_tokens_or_timing():
    cached = {"calls": 0, "cached": 3, "prompt_tokens": 0, "completion_tokens": 0}
    assert ev.spent([{"usage": cached, "seconds": 0.1}]) == ("3 model requests, all answered from the response cache of an earlier run: "
                                                              "no token count or timing for this one.")
    mixed = {"calls": 1, "cached": 3, "prompt_tokens": 1200, "completion_tokens": 80}
    assert ev.spent([{"usage": mixed, "seconds": 9.0}]) == ("4 model requests (3 answered from the response cache), "
                                                            "1,200 tokens in, 80 out, 9 s per document on average.")
    assert ev.spent([{"seconds": 0.0}]) == "No model requests."
    assert [ev.conf(x) for x in (0.97, 0.997, 0.9, 0.375, 0.5)] == ["0.97", "0.997", "0.90", "0.375", "0.50"]


def test_the_report_is_put_together_from_saved_runs(tmp_path, monkeypatch):
    monkeypatch.setattr(ev, "RESULTS", tmp_path / "results")
    monkeypatch.setattr(ev, "REPORT", tmp_path / "REPORT.md")
    assert "No results yet" in ev.write_report()
    (tmp_path / "results").mkdir()
    recs = [
        {**record("t1", {"amount": field(tier="A", conf=0.97), "date": field("wrong", tier="C", conf=0.7)}, needs_review=True),
         "checked": True},
        {**record("d1", {"amount": field(tier="B", conf=0.9)}), "checked": True, "split": "dev"},
        {**record("p1", {"amount": field("missed", value=None, tier="N1", conf=0.93)}), "checked": False, "source": "public"},
    ]
    for r in recs:
        r.setdefault("split", "test")
        r.setdefault("source", "synthetic")
        r.update(seconds=1.0, usage={"calls": 2, "cached": 0, "prompt_tokens": 100, "completion_tokens": 20})
    run = {"model": "some-model", "output_mode": "json_schema", "date": "2026-12-31", "max_pages": 2,
           "calibration": {"threshold": 0.85, "fitted_on": "1 labelled documents (dev split), 2026-12-31", "model": "some-model"},
           "records": recs}
    (tmp_path / "results" / "some-model.json").write_text(json.dumps(run))
    text = ev.write_report()
    assert text == (tmp_path / "REPORT.md").read_text() and text.startswith("# Evaluation")
    assert "## some-model" in text and "6 model requests, 300 tokens in, 60 out" in text and "fitted with some-model." in text
    assert "At most 2 pages read per file." in text
    assert "Documents: 1 public, 2 synthetic." in text and "not yet checked: 1." in text
    assert text.count("### Held-out documents") == 1 and "### Development documents" in text
    assert "Held-out, synthetic only" not in text      # one source: the same section twice says nothing
    assert "### Documents whose labels nobody has checked yet" in text
