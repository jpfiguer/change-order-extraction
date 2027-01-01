"""the two scripts in eval/ that run the pipeline, start to end and with no network."""

import json
from pathlib import Path

import common
import evaluate
import pytest
import run_outputs
from conftest import TEXT, reading
from fake_api import FakeAPI, reply

from co_extract.models import FIELDS

TWO_PAGES = Path(__file__).resolve().parent.parent / "samples" / "synthetic" / "C04_table.pdf"


@pytest.fixture
def root(tmp_path, monkeypatch):
    """a repository with nothing in it but one change order."""
    for script in (common, evaluate, run_outputs):
        monkeypatch.setattr(script, "ROOT", tmp_path)
    (tmp_path / "co.txt").write_text(TEXT)
    return tmp_path


def test_scoring_goes_from_the_labels_to_the_report(root, monkeypatch, capsys):
    for name, path in (("LABELS", "labels"), ("RESULTS", "results"), ("REPORT", "REPORT.md")):
        monkeypatch.setattr(evaluate, name, root / path)
    label = {"file": "co.txt", "source": "synthetic", "split": "test", "checked": True, "review": True,
             "expect": {**dict.fromkeys(FIELDS), "amount": 12345.67}}
    (root / "labels").mkdir()
    (root / "labels" / "synthetic.json").write_text(json.dumps({"one": label, "gone": {**label, "file": "gone.pdf"}}))
    assert evaluate.main(["--plan"]) == 0 and "1 documents, about 1 requests" in capsys.readouterr().out
    assert evaluate.main([]) == 0  # no key: the regex rules on their own
    record, = json.loads((root / "results" / "rules-only.json").read_text())["records"]
    assert record["id"] == "one" and record["fields"]["amount"]["grade"] == "right"
    assert "## no model (regex rules only)" in (root / "REPORT.md").read_text()
    assert "1 labelled documents are not on disk" in capsys.readouterr().err


def test_the_plan_counts_the_pages_the_settings_let_a_run_read(root, monkeypatch, capsys):
    monkeypatch.setattr(evaluate, "load_labels", lambda: ([{"file": TWO_PAGES}], 0))
    evaluate.main(["--plan"])
    whole = capsys.readouterr().out
    (root / ".env").write_text("LLM_MAX_PAGES=1\n")
    evaluate.main(["--plan"])
    assert capsys.readouterr().out != whole


def test_outputs_are_stored_by_model_and_a_rerun_asks_nothing(root):
    assert run_outputs.main([]) == 2  # no key, nothing worth keeping
    server = FakeAPI([reply(reading().model_dump_json())])
    try:
        (root / ".env").write_text(f"LLM_API_KEY=test-key\nLLM_BASE_URL={server.url}\nLLM_MODEL=Some/Model:4b\n")
        for _ in range(2):
            assert run_outputs.main([str(root / "co.txt")]) == 0
    finally:
        server.close()
    assert len(server.requests) == 1
    folder = root / "outputs" / "some-model-4b"
    short, full = (json.loads(p.read_text()) for p in (folder / "co.json", folder / "detail" / "co.json"))
    assert short["amount"]["value"] == 12345.67 and "_meta" not in short and "_meta" in full
