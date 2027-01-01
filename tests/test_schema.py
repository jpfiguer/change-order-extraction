import copy
import json
from pathlib import Path

import jsonschema
import pytest

from co_extract.models import FIELDS, output_schema

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = json.loads((ROOT / "schema" / "change_order.schema.json").read_text())
GOOD = {name: {"value": None, "confidence": 0.93} for name in FIELDS} | {"needs_review": False}


def test_the_published_schema_is_the_one_the_code_uses():
    # regenerate with `make schema` after touching models.py
    assert SCHEMA == output_schema()
    jsonschema.Draft202012Validator.check_schema(SCHEMA)


def test_a_minimal_result_is_valid():
    jsonschema.validate(GOOD, SCHEMA)
    full = copy.deepcopy(GOOD)
    full["amount"]["value"] = -4210.0
    full["schedule_impact_days"]["value"] = 0
    full["date"]["value"] = "2026-03-05"
    full["approval_status"]["value"] = "pending"
    jsonschema.validate(full, SCHEMA)


@pytest.mark.parametrize("path, value", [
    (("amount", "confidence"), 1.2),
    (("amount", "confidence"), None),
    (("amount", "value"), "12,345.67"),
    (("schedule_impact_days", "value"), 7.5),
    (("date", "value"), "03/05/2026"),
    (("date", "value"), "2025-13-45"),
    (("approval_status", "value"), "signed"),
    (("needs_review",), "yes"),
    (("project_name", "note"), "extra keys are not allowed"),
    (("surprise",), 1),
])
def test_what_the_schema_refuses(path, value):
    bad = copy.deepcopy(GOOD)
    node = bad
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(bad, SCHEMA, format_checker=jsonschema.FormatChecker())


def test_every_field_is_required():
    for name in (*FIELDS, "needs_review"):
        bad = {k: v for k, v in GOOD.items() if k != name}
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(bad, SCHEMA)


def test_committed_outputs_fit_the_schema():
    outputs = sorted((ROOT / "outputs").glob("**/*.json"))
    assert outputs
    for path in outputs:
        jsonschema.validate(json.loads(path.read_text()), SCHEMA, format_checker=jsonschema.FormatChecker())
