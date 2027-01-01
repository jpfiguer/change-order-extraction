"""the contract of `make extract`: json on stdout, nothing else there, exit codes that mean something."""

import json
import os
import subprocess
import sys
from pathlib import Path

import jsonschema
import pytest
from conftest import TEXT, reading
from fake_api import FakeAPI, reply

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = json.loads((ROOT / "schema" / "change_order.schema.json").read_text())


def cli(args, cwd, stdin=b"", **env):
    run = subprocess.run([sys.executable, "-m", "co_extract", *args], cwd=cwd, env={**os.environ, "PYTHONPATH": str(ROOT / "src"), **env},
                         input=stdin, capture_output=True, timeout=60)
    run.stdout, run.stderr = run.stdout.decode(), run.stderr.decode()
    return run


@pytest.fixture
def doc(tmp_path):
    (tmp_path / "co.txt").write_text(TEXT)
    return tmp_path


def test_stdout_is_one_json_object_that_fits_the_schema(doc):
    run = cli(["co.txt"], doc)
    assert run.returncode == 0
    out = json.loads(run.stdout)
    jsonschema.validate(out, SCHEMA)
    assert "_meta" not in out and out["needs_review"] is True  # no key in this environment
    assert "review: no LLM_API_KEY set" in run.stderr


def test_pasted_text_on_stdin(doc):
    run = cli(["-"], doc, stdin=TEXT.encode())
    assert run.returncode == 0 and json.loads(run.stdout)["change_order_number"]["value"] == "003"


def test_detail_by_flag_or_by_env(doc):
    assert "_meta" in json.loads(cli(["co.txt", "--detail"], doc).stdout)
    assert "_meta" in json.loads(cli(["co.txt"], doc, DETAIL="1").stdout)
    assert "_meta" not in json.loads(cli(["co.txt"], doc, DETAIL="0").stdout)


def test_nothing_to_run_on_is_exit_2_and_an_empty_stdout(doc):
    for args in (["missing.pdf"], [str(ROOT / "pyproject.toml")], [], [""]):
        run = cli(args, doc)
        assert run.returncode == 2 and run.stdout == "" and run.stderr.strip()
    assert "FILE=" in cli([""], doc).stderr  # `make extract` with no FILE says how to call it


def test_a_file_that_is_there_and_cannot_be_read_is_exit_2_too(doc):
    (doc / "co.txt").chmod(0)
    if os.access(doc / "co.txt", os.R_OK):
        pytest.skip("this user reads everything")
    for name, why in (("co.txt", "Permission denied"), (".", "Is a directory")):
        run = cli([name], doc)
        assert (run.returncode, run.stdout, run.stderr) == (2, "", f"cannot read {name}: {why}\n")


def test_a_pdf_sample_runs(doc):
    sample = ROOT / "samples" / "synthetic" / "C05_table.pdf"
    run = cli([str(sample)], doc)
    assert run.returncode == 0
    jsonschema.validate(json.loads(run.stdout), SCHEMA)
    assert cli(["-"], doc, stdin=sample.read_bytes()).stdout == run.stdout  # the same file, piped in


def test_dotenv_is_read_and_the_model_is_called_through_the_real_sdk(doc):
    server = FakeAPI([reply(reading().model_dump_json())])
    try:
        (doc / ".env").write_text(f"# local settings\nLLM_API_KEY='test-key'\nexport LLM_BASE_URL={server.url}\n")
        run = cli(["co.txt", "--detail"], doc)
    finally:
        server.close()
    out = json.loads(run.stdout)
    # a table fitted with another model is said once on stderr; nothing else is
    assert run.returncode == 0 and out["needs_review"] is False
    assert [ln for ln in run.stderr.splitlines() if "confidence table was fitted with" not in ln] == []
    assert out["_meta"]["model"]["model"] == "gpt-6-luna" and out["_meta"]["model"]["calls"] == 1
    assert server.requests[0]["messages"][1]["content"].count("Riverside Library Renovation") == 1


def test_the_environment_wins_over_dotenv(doc):
    (doc / ".env").write_text("LLM_API_KEY=from-dotenv\nLLM_BASE_URL=http://127.0.0.1:9/v1\n")
    server = FakeAPI([reply(reading().model_dump_json())])
    try:
        run = cli(["co.txt"], doc, LLM_API_KEY="from-env", LLM_BASE_URL=server.url)
    finally:
        server.close()
    assert json.loads(run.stdout)["needs_review"] is False and len(server.requests) == 1


def test_dotenv_values_lose_their_quotes_and_trailing_comments(doc, monkeypatch):
    from co_extract import cli as module

    env = {"A_SET": "already"}
    monkeypatch.setattr(module.os, "environ", env)
    (doc / ".env").write_text("A_KEY=abc123   # the test key\nA_URL='http://x/v1' # quoted\nA_MODEL=\nA_HASH=a#b\nA_SET=from-file\n")
    module._dotenv(str(doc / ".env"))
    assert env == {"A_KEY": "abc123", "A_URL": "http://x/v1", "A_MODEL": "", "A_HASH": "a#b", "A_SET": "already"}


def test_a_crash_inside_still_prints_valid_json_and_asks_for_review(doc, monkeypatch, capsys):
    from co_extract import cli as module

    def boom(*a, **k):
        raise ZeroDivisionError("a bug")

    monkeypatch.setattr(module.pipeline, "extract", boom)
    monkeypatch.chdir(doc)
    assert module.main(["co.txt"]) == 0
    printed = capsys.readouterr()
    out = json.loads(printed.out)
    jsonschema.validate(out, SCHEMA)
    assert out["needs_review"] is True and out["amount"]["value"] is None
    assert "error: ZeroDivisionError: a bug" in printed.err and "review: internal error: ZeroDivisionError" in printed.err


def test_stdin_that_is_not_utf8_is_read_anyway(doc):
    run = cli(["-"], doc, stdin=TEXT.encode() + b"\nPrepared by Ren\xe9 Dub\xe9\n")  # latin-1 from an old export
    assert run.returncode == 0 and json.loads(run.stdout)["change_order_number"]["value"] == "003"
