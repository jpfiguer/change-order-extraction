# make extract FILE=<pdf, txt or - for stdin>   prints one json object to stdout
PYTHON ?= python3
PY := .venv/bin/python
UV := $(shell command -v uv 2>/dev/null)
export PYTHONPATH := src

.PHONY: extract test lint synth outputs samples eval eval-plan fit schema clean

extract: .venv/.ok
	@$(PY) -m co_extract "$(FILE)"

test: .venv/.ok
	@$(PY) -m pytest -q

lint: .venv/.ok
	@$(PY) -m ruff check src eval tests

# regenerate the synthetic documents and their labels (seeded, so this is a no-op unless synth.py changed)
synth: .venv/.ok
	@$(PY) eval/synth.py

# run every sample through the pipeline and keep what it printed
outputs: .venv/.ok
	@$(PY) eval/run_outputs.py

# fetch the public change orders listed in samples/public/manifest.json (not committed: not ours to redistribute)
samples: .venv/.ok
	@$(PY) eval/fetch.py

# what a full evaluation would call and roughly cost, without calling anything
eval-plan: .venv/.ok
	@$(PY) eval/evaluate.py --plan

# score the pipeline on the labelled documents and rewrite eval/REPORT.md
eval: .venv/.ok
	@$(PY) eval/evaluate.py

# fit this model's table in calibration.json on the dev split, then score the test split with it frozen
fit: .venv/.ok
	@$(PY) eval/evaluate.py --fit

schema: .venv/.ok
	@$(PY) -c "import json; from co_extract.models import output_schema; print(json.dumps(output_schema(), indent=2))" > schema/change_order.schema.json

clean:
	rm -rf .venv .cache .pytest_cache .ruff_cache

# the venv is built on first use. its chatter goes to stderr so stdout stays json only
.venv/.ok: requirements.txt
ifdef UV
	@uv venv -q --python ">=3.11" .venv 1>&2
	@uv pip install -q --python .venv -r requirements.txt 1>&2
else
	@$(PYTHON) -c 'import sys; sys.exit("python 3.11+ is needed; try: make PYTHON=python3.12 ...") if sys.version_info < (3, 11) else None' 1>&2
	@$(PYTHON) -m venv .venv 1>&2
	@.venv/bin/pip install -q --disable-pip-version-check -r requirements.txt 1>&2
endif
	@touch $@
