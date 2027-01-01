"""the failure modes around the model: no key, dead endpoint, no vision, unreadable file."""

import json
from pathlib import Path

import jsonschema
import pytest
from conftest import TEXT, TODAY, FakeClient, fig, reading

from co_extract import confidence, pipeline, reader
from co_extract.llm import LLMError, Rejected
from co_extract.models import FIELDS

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = json.loads((ROOT / "schema" / "change_order.schema.json").read_text())
PDF = str(ROOT / "samples" / "synthetic" / "A01_form.pdf")
SCAN = str(ROOT / "samples" / "synthetic" / "A03_form.pdf")


def pasted():
    return reader._text_doc(TEXT)


def run(doc, client=None):
    return pipeline.extract(doc, client, today=TODAY)


def test_clean_pasted_text():
    client = FakeClient(text=reading())
    result = run(pasted(), client)
    out = result.as_dict()
    jsonschema.validate(out, SCHEMA)
    assert list(out) == [*FIELDS, "needs_review"]
    assert out["needs_review"] is False and result.reasons == []
    assert out["amount"] == {"value": 12345.67, "confidence": result.output.amount.confidence}
    assert client.asked == ["text"]


def test_detail_adds_meta_and_still_validates():
    out = run(pasted(), FakeClient(text=reading())).as_dict(detail=True)
    jsonschema.validate(out, SCHEMA)
    meta = out["_meta"]
    assert set(meta) == {"review_reasons", "notes", "fields", "checks", "document", "readings", "model", "calibration"}
    assert meta["fields"]["amount"]["support"] == ["math", "rules", "text"]
    assert meta["readings"] == ["rules", "text"] and meta["document"]["kind"] == "text"


def test_without_a_key_it_still_answers_and_asks_for_review():
    result = run(pasted())
    out = result.as_dict()
    jsonschema.validate(out, SCHEMA)
    assert out["needs_review"] is True and result.reasons[0].startswith("no LLM_API_KEY")
    assert out["change_order_number"]["value"] == "003"
    assert out["description"]["value"] is None  # the rules do not attempt free text


def test_a_failing_model_fails_closed():
    result = run(pasted(), FakeClient(fail={"text": LLMError("the model timed out")}))
    assert result.as_dict()["needs_review"] is True
    assert result.reasons[0] == "text reading failed: the model timed out"


def test_an_endpoint_without_vision_is_noted_and_remembered():
    client = FakeClient(text=reading(), fail={"image": Rejected("400: image input is not supported")})
    result = run(reader.load(PDF), client)
    assert client.vision is False and client.asked == ["text", "image"]
    assert "the endpoint did not take the page images (400: image input is not supported); read from the text layer only" in result.notes
    assert not any("image" in r for r in result.reasons)  # a note, not by itself a reason for review
    client.asked.clear()
    run(reader.load(PDF), client)
    assert client.asked == ["text"]


def test_a_failed_image_reading_is_a_reason_for_review():
    client = FakeClient(text=reading(), fail={"image": LLMError("the model timed out")})
    result = run(reader.load(PDF), client)
    assert "image reading failed: the model timed out" in result.reasons


def test_pages_that_cannot_be_drawn_are_a_reason_for_review_and_a_bug_is_not_taken_for_it():
    doc = reader.load(PDF)
    doc.data = b"%PDF-1.7 pdfplumber got through it and pdfium does not"
    client = FakeClient(text=reading())
    result = run(doc, client)
    assert client.asked == ["text"] and "pages could not be rendered: PdfiumError" in result.reasons
    with pytest.raises(KeyError):
        run(reader.load(PDF), FakeClient(text=reading(), fail={"image": KeyError("a bug in reading the answer")}))


def test_a_failed_second_pass_does_not_lose_the_first():
    client = FakeClient(image=reading(), fail={"transcribe": LLMError("the answer was cut off")})
    result = run(reader.load(SCAN), client)
    assert client.asked == ["image", "transcribe"]
    assert result.as_dict()["project_name"]["value"] == "Riverside Library Renovation"
    assert result.as_dict()["needs_review"] is True  # one visual reading alone is not enough
    assert any("second visual pass failed" in n for n in result.notes)


def test_a_scan_without_a_key_comes_back_empty_and_flagged():
    out = run(reader.load(SCAN)).as_dict()
    jsonschema.validate(out, SCHEMA)
    assert all(out[name]["value"] is None for name in FIELDS) and out["needs_review"] is True


def test_an_unreadable_file_comes_back_empty_and_flagged(tmp_path):
    (tmp_path / "bad.pdf").write_bytes(b"%PDF-1.7 nope")
    result = run(reader.load(str(tmp_path / "bad.pdf")), FakeClient(text=reading()))
    out = result.as_dict()
    assert all(out[name]["value"] is None for name in FIELDS) and out["needs_review"] is True
    assert "could not open pdf" in result.reasons[0]


def test_a_check_that_fails_sends_the_document_to_review():
    off = TEXT.replace("$1,280,745.67", "$1,281,745.67")
    r = reading(sum_after=fig("$1,281,745.67", "New contract sum: $1,281,745.67"))
    result = pipeline.extract(reader._text_doc(off), FakeClient(text=r), today=TODAY)
    assert result.as_dict()["needs_review"] is True
    assert any(reason.startswith("contract_sums_add_up") for reason in result.reasons)
    assert result.fields["amount"].tier == "D"


def test_any_failed_check_asks_for_review():
    # a request that reads perfectly is still not an issued change order
    result = run(pasted(), FakeClient(text=reading(document_type="request_or_proposal")))
    assert result.reasons == ["is_an_issued_change_order: looks like a request or proposal"]
    assert result.as_dict()["needs_review"] is True


def test_the_answer_when_nothing_could_be_read():
    result = pipeline.unreadable("internal error: KeyError")
    out = result.as_dict(detail=True)
    jsonschema.validate(out, SCHEMA)
    assert all(out[name] == {"value": None, "confidence": 0.5} for name in FIELDS)
    assert out["needs_review"] is True and out["_meta"]["review_reasons"] == ["internal error: KeyError"]


def test_a_table_fitted_with_another_model_says_so():
    tab = {"threshold": 0.85, "model": "some-other-model", "fitted_on": "21 labelled documents",
           "tiers": {t: {"confidence": 0.6} for t in confidence.TIERS}}
    client = FakeClient(text=reading())
    client.model = "gpt-6-luna"
    result = pipeline.extract(pasted(), client, today=TODAY, tab=tab)
    assert result.notes == ["the confidence table was fitted with some-other-model; this run uses gpt-6-luna "
                            "and prints the starting values. `make fit` refits it"]
    out = result.as_dict(detail=True)
    assert out["project_name"]["confidence"] == confidence.PRIOR[result.fields["project_name"].tier]
    assert out["_meta"]["calibration"] == "provisional"
    client.model = "some-other-model"   # the reader the table was measured on: its numbers are printed
    result = pipeline.extract(pasted(), client, today=TODAY, tab=tab)
    assert result.notes == [] and result.as_dict()["project_name"]["confidence"] == 0.6 and result.reasons


def test_model_usage_is_counted_per_document():
    from fake_api import FakeAPI, reply

    from co_extract.llm import Client, Settings

    server = FakeAPI([reply(reading().model_dump_json())])
    try:
        client = Client(Settings(api_key="test-key", base_url=server.url, timeout=5))
        first = pipeline.extract(pasted(), client, today=TODAY).as_dict(detail=True)["_meta"]["model"]
        second = pipeline.extract(pasted(), client, today=TODAY).as_dict(detail=True)["_meta"]["model"]
    finally:
        server.close()
    assert first["calls"] == second["calls"] == 1 and second["prompt_tokens"] == 100 and client.usage["calls"] == 2


# ---- a second look that forgot the ink --------------------------------------------

BOTH = "Owner: [signed]\nContractor: [signed]"


def looks(**kw):
    """image and transcript readings of a signed form. the transcription has the names and no marks."""
    return FakeClient(text=reading(), image=reading(), transcript=reading(), **kw)


def test_a_transcription_without_marks_gets_one_more_question():
    client = looks(ink=BOTH)
    status = run(reader.load(PDF), client).fields["approval_status"]
    assert client.asked == ["text", "image", "transcribe", "transcript", "ink"]
    assert (status.value, status.tier, status.support) == ("approved", "B", ["image", "transcript"])


def test_the_two_looks_can_disagree_about_the_ink():
    status = run(reader.load(PDF), looks(ink="Owner: [blank]\nContractor: [signed]")).fields["approval_status"]
    assert (status.value, status.tier) == ("pending", "D")


def test_marks_in_the_transcription_are_enough():
    marked = TEXT.replace("/s/ Dana Whitfield", "[signed]").replace("/s/ Luis Ortega", "[signed]")
    client = looks(transcription=marked)
    status = run(reader.load(PDF), client).fields["approval_status"]
    assert "ink" not in client.asked and (status.value, status.tier) == ("approved", "B")


def test_the_marks_keep_the_dates_read_beside_each_line(monkeypatch):
    seen = {}
    settle = pipeline.resolve
    monkeypatch.setattr(pipeline, "resolve", lambda views, *a, **k: seen.update(views=views) or settle(views, *a, **k))
    run(reader.load(PDF), looks(ink=BOTH))
    second = next(v for v in seen["views"] if v.kind == "transcript")
    assert [(s.party, s.state, s.date) for s in second.reading.signatures] == [
        ("owner", "signed", "3/9/2026"), ("contractor", "signed", "3/6/2026")]


def test_an_answer_about_ink_we_cannot_use_changes_nothing():
    # seen with a small model: asked about signature lines, it marked every label on the form
    every_label = "\n".join(f"{label}: [blank]" for label in ("Project", "Contract No", "Date", "Requested by", "Description",
                                                                "Original contract sum", "New contract sum", "Owner", "Contractor"))
    for client in (looks(ink="none"), looks(ink="I cannot see any signatures."), looks(ink=every_label),
                   looks(fail={"ink": LLMError("timed out")})):
        result = run(reader.load(PDF), client)
        status = result.fields["approval_status"]
        assert (status.value, status.tier, status.support) == ("approved", "C", ["image"])   # one look at the ink: a person checks
        assert any("marks do not back the signatures" in n for n in status.notes)
        assert not any("second visual pass failed" in n for n in result.notes)
