"""one document in, one validated result out."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

from . import candidates, confidence, normalize as nz, validate
from .approval import sees_ink
from .llm import Client, LLMError, Rejected
from .models import FIELDS, ChangeOrder, Signature
from .reader import Doc
from .resolve import Aux, resolve
from .tiers import Field, View


@dataclass
class Result:
    output: ChangeOrder
    fields: dict[str, Field]
    reasons: list[str]                      # why a person should look. empty: nobody has to
    notes: list[str] = field(default_factory=list)

    def as_dict(self, detail: bool = False) -> dict:
        return self.output.model_dump(by_alias=True, exclude=None if detail else {"meta"})


def extract(doc: Doc, client: Client | None = None, *, today: dt.date | None = None, tab: dict | None = None) -> Result:
    problems: list[str] = [doc.problem] if doc.problem else []   # these force a review
    notes: list[str] = []                                        # these are just worth knowing
    text = doc.text
    views: list[View] = []
    rivals: dict[str, int] = {}
    images: list = []
    spent = dict(getattr(client, "usage", None) or {})           # one client may serve many documents

    if text.strip():
        rules, rivals = candidates.scan(text)
        views.append(View("rules", rules, text))
    if client is None:
        problems.append("no LLM_API_KEY set: regex rules only")
    else:
        if text.strip():
            try:
                views.append(View("text", client.read(text=text), text))
            except LLMError as e:
                problems.append(f"text reading failed: {e}")
        if doc.kind == "pdf" and doc.pages and client.vision:
            try:
                images = doc.images()
            except Exception as e:  # pdfium on a broken file
                problems.append(f"pages could not be rendered: {type(e).__name__}")
        if images:
            try:
                views.append(View("image", client.read(images=images)))
            except Rejected as e:
                client.vision = False
                notes.append(f"the endpoint did not take the page images ({e}); read from the text layer only")
            except LLMError as e:
                problems.append(f"image reading failed: {e}")

    order, order_known = nz.date_order(text)
    settle = lambda: resolve(views, rivals, doc.text_is_exact, doc.kind == "text", order, order_known)
    fields, aux = settle()

    # a scan, or a value that rests on the picture alone, gets a second visual pass:
    # transcribe the pages, then read the transcription like any other text
    seen = any(v.kind == "image" for v in views)
    if seen and (doc.scanned or any(f.support == ["image"] for f in fields.values())):
        try:
            transcript = client.transcribe(images)
            second = View("transcript", client.read(transcript=transcript), transcript)
            if any(v.reading.signatures for v in views if v.kind == "image") and not sees_ink(second):
                _ask_about_ink(client, images, second)
            views.append(second)
            fields, aux = settle()
        except LLMError as e:
            notes.append(f"second visual pass failed: {e}")

    checks = validate.run(fields, aux, today)
    failed = validate.apply(fields, checks)
    tab, other = confidence.table_for(getattr(client, "model", None), tab)
    if other:
        notes.append(other)
    reasons = confidence.review(fields, failed, problems, tab)
    output = ChangeOrder(
        **{name: {"value": f.value, "confidence": confidence.score(f.tier, tab)} for name, f in fields.items()},
        needs_review=bool(reasons),
        meta=_meta(doc, views, fields, aux, checks, reasons, notes, client, tab, spent),
    )
    return Result(output, fields, reasons, notes)


_PLACES = 8  # a form has a handful of places to sign. a longer list is the model marking every label on the page


def _ask_about_ink(client: Client, images: list, view: View) -> None:
    """some models transcribe the names and leave the [signed]/[blank] marks out, and then the
    second look says nothing about ink. ask about the signature lines alone and read the marks here."""
    try:
        answer = client.signature_lines(images)
    except LLMError:
        return
    blocks = candidates.marked_lines(answer)
    if not blocks or len(blocks) > _PLACES:
        return
    for b in blocks:  # the marks say who signed. the date beside each line is in what was read before
        dates = [s.date for s in view.reading.signatures if s.party == b["party"]]
        if len(dates) == 1 and sum(x["party"] == b["party"] for x in blocks) == 1:
            b["date"] = dates[0]
    view.reading.signatures = [Signature(**b) for b in blocks]
    view.reading._skipped.discard("signatures")
    view.source = f"{view.source}\n--- signature lines, asked again ---\n{answer}"


def unreadable(why: str, tab: dict | None = None, model: str | None = None) -> Result:
    """the answer when nothing could be read: nine nulls, a reason, and a request to look."""
    tab = tab or confidence.table_for(model)[0]
    fields = {name: Field(None, "N2") for name in FIELDS}
    output = ChangeOrder(**{name: {"value": None, "confidence": confidence.score("N2", tab)} for name in FIELDS},
                         needs_review=True, meta={"review_reasons": [why], "notes": []})
    return Result(output, fields, [why])


def _meta(doc: Doc, views, fields, aux: Aux, checks, reasons, notes, client, tab, spent) -> dict:
    picked = doc.picked()
    model = client.describe() if client else None
    if model:
        model.update({k: client.usage[k] - n for k, n in spent.items()})  # this document's share
    return {
        "review_reasons": reasons,
        "notes": notes,
        "fields": {
            name: {"tier": f.tier, "support": f.support, "notes": f.notes, "model_sure": f.sure}
            for name, f in fields.items()
        },
        "checks": [{"name": c.name, "ok": c.ok, "detail": c.detail} for c in checks],
        "document": {
            "kind": doc.kind,
            "type": aux.doc_type,
            "pages": len(doc.pages),
            "pages_read": [p.number for p in picked],
            "page_kinds": [p.kind for p in picked],
        },
        "readings": [v.kind for v in views],
        "model": model,
        "calibration": "provisional" if tab.get("provisional") else tab.get("fitted_on", "fitted"),
    }
