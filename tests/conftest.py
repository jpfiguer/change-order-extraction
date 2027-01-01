"""shared builders. nothing in the test suite touches the network."""

import datetime as dt
import os

import pytest

from co_extract import confidence
from co_extract.models import lenient_reading
from co_extract.tiers import View

TODAY = dt.date(2026, 12, 31)
_table = confidence.table


@pytest.fixture(autouse=True)
def starting_values(monkeypatch, tmp_path):
    """the suite checks the starting values. a calibration.json fitted for some model stays out of it."""
    monkeypatch.setattr(confidence, "table", lambda path=tmp_path / "no-table.json": _table(path))


@pytest.fixture(autouse=True)
def no_settings_from_outside(monkeypatch):
    """whoever runs the suite may have LLM_* exported for a real run. that is not what is tested here."""
    for name in [k for k in os.environ if k.startswith("LLM_")] + ["DETAIL"]:
        monkeypatch.delenv(name, raising=False)


TEXT = """CHANGE ORDER
Project: Riverside Library Renovation
Contract No.: 2024-117
Change Order No.: 003
Date: March 5, 2026
Requested by: City Facilities Department

Description: Replace corroded steel lintels at the north elevation and repoint adjacent brick.

Original contract sum: $1,250,000.00
Net change by previous change orders: $18,400.00
Contract sum before this change order: $1,268,400.00
This change order increases the contract sum by: $12,345.67
New contract sum: $1,280,745.67

The contract time is increased by 7 calendar days.

Owner: /s/ Dana Whitfield   Date: 3/9/2026
Contractor: /s/ Luis Ortega   Date: 3/6/2026
"""


def found(raw, quote=None, sure=0.9):
    return {"raw": raw, "quote": quote if quote is not None else raw, "sure": sure}


def fig(raw, quote=None):
    return {"raw": raw, "quote": quote if quote is not None else raw}


def reading(**over):
    """what a careful model would return for TEXT. override any key."""
    data = {
        "document_type": "change_order",
        "change_orders_in_file": 1,
        "project_name": found("Riverside Library Renovation", "Project: Riverside Library Renovation"),
        "contract_number": found("2024-117", "Contract No.: 2024-117"),
        "change_order_number": found("003", "Change Order No.: 003"),
        "date": found("March 5, 2026", "Date: March 5, 2026"),
        "date_kind": "issue",
        "requested_by": found("City Facilities Department", "Requested by: City Facilities Department"),
        "description": found("Replace corroded steel lintels at the north elevation and repoint adjacent brick."),
        "amount": found("$12,345.67", "This change order increases the contract sum by: $12,345.67"),
        "amount_direction": "increase",
        "original_sum": fig("$1,250,000.00", "Original contract sum: $1,250,000.00"),
        "prior_changes": fig("$18,400.00", "Net change by previous change orders: $18,400.00"),
        "sum_before": fig("$1,268,400.00", "Contract sum before this change order: $1,268,400.00"),
        "sum_after": fig("$1,280,745.67", "New contract sum: $1,280,745.67"),
        "schedule_impact_days": found("7 calendar days", "The contract time is increased by 7 calendar days."),
        "days_direction": "increase",
        "days_kind": "calendar",
        "completion_before": fig(None),
        "completion_after": fig(None),
        "approval": {"value": "unknown", "quote": None, "sure": None},
        "signatures": [
            {"party": "owner", "state": "signed", "date": "3/9/2026"},
            {"party": "contractor", "state": "signed", "date": "3/6/2026"},
        ],
    }
    data.update(over)
    return lenient_reading(data)


def no_sums():
    return {k: fig(None) for k in ("original_sum", "prior_changes", "sum_before", "sum_after")}


def view(kind="text", source=TEXT, **over):
    return View(kind, reading(**over), None if kind == "image" else source)


class FakeClient:
    """stands in for llm.Client: hands back canned readings and records what it was asked."""

    vision = True

    def __init__(self, text=None, image=None, transcript=None, fail=None, transcription=TEXT, ink="none"):
        self.answers = {"text": text, "image": image, "transcript": transcript}
        self.transcription, self.ink = transcription, ink
        self.fail = fail or {}
        self.asked = []

    def read(self, text=None, images=None, transcript=None):
        kind = "image" if images else ("transcript" if transcript is not None else "text")
        self.asked.append(kind)
        if kind in self.fail:
            raise self.fail[kind]
        return self.answers[kind]

    def transcribe(self, images):
        self.asked.append("transcribe")
        if "transcribe" in self.fail:
            raise self.fail["transcribe"]
        return self.transcription

    def signature_lines(self, images):
        self.asked.append("ink")
        if "ink" in self.fail:
            raise self.fail["ink"]
        return self.ink

    def describe(self):
        return {"model": "fake"}


@pytest.fixture
def today():
    return TODAY
