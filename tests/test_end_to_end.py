"""every synthetic document, read by a perfect model, has to come out as its label.

whatever fails here is a bug in the code around the model: parsing, signs, sums, status,
the review decision. no network, no key.
"""

import pytest
from conftest import TODAY
from oracle import Oracle, synth

from co_extract import confidence, normalize as nz, pipeline, reader

# clean documents the pipeline sends to review even when the model reads perfectly, and why.
# these are the price of failing closed; they are counted as false flags in the evaluation.
FLAGGED_ANYWAY = {
    "C07": "the ocr layer and the picture give different totals and there are no printed sums to settle it",
}


@pytest.fixture(scope="session")
def corpus(tmp_path_factory):
    out = tmp_path_factory.mktemp("synthetic")
    return {c["id"]: (c, synth.write(c, out)) for c in synth.build(7)}


def run(c, path):
    doc = reader.load(str(path))
    client = Oracle(c, typed=doc.kind == "text")
    return pipeline.extract(doc, client, today=TODAY, tab=confidence.starting()), client


@pytest.mark.parametrize("cid", [case[0] for case in synth.CASES])
def test_perfect_reading_gives_the_label(cid, corpus):
    c, path = corpus[cid]
    result, _ = run(c, path)
    out = result.as_dict()
    unclear = set(c["unclear"]) | (set(c["truth"]) if c.get("not_a_co") else set())
    for name, want in c["truth"].items():
        if name not in unclear:
            assert nz.same(name, out[name]["value"], want), f"{name}: got {out[name]['value']!r}, label {want!r}"
    if c["review"]:
        assert out["needs_review"], "a document that needs a person was let through"
    elif cid in FLAGGED_ANYWAY:
        assert out["needs_review"], "listed as flagged anyway, but it was not: update the list"
    else:
        assert not out["needs_review"], result.reasons


def test_scans_get_a_second_visual_pass(corpus):
    _, client = run(*corpus["A03"])
    assert client.asked == ["image", "transcribe", "transcript"]
    _, client = run(*corpus["B08"])  # scan with a text layer
    assert client.asked == ["text", "image", "transcribe", "transcript"]


def test_typed_documents_only_pay_for_it_when_ink_matters(corpus):
    _, client = run(*corpus["A01"])  # signed in ink, which the text layer cannot show
    assert client.asked == ["text", "image", "transcribe", "transcript"]
    _, client = run(*corpus["C05"])  # no signature blocks: text and picture already agree
    assert client.asked == ["text", "image"]
    _, client = run(*corpus["E01"])  # pasted text: one call
    assert client.asked == ["text"]


def test_the_wrong_digit_in_the_ocr_layer_does_not_get_through(corpus):
    c, path = corpus["A04"]
    assert c["ocr_amount"] not in f"{c['amount']:,.2f}"
    result, _ = run(c, path)
    amount = result.fields["amount"]
    assert amount.value == float(c["amount"]) and "math" in amount.support and not result.reasons


def test_the_generator_is_seeded(tmp_path):
    again = {c["id"]: synth.label(c, synth.write(c, tmp_path))["expect"] for c in synth.build(7)[:6]}
    first = {c["id"]: c["truth"] for c in synth.build(7)[:6]}
    assert again == first
    assert synth.build(8)[0]["truth"] != first["A01"]
