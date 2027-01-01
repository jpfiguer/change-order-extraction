# Change order extraction

Reads a construction change order (PDF or pasted text) and prints validated JSON: nine fields,
each with a confidence, plus `needs_review`.

```
cp .env.example .env          # set LLM_API_KEY and LLM_BASE_URL
make extract FILE=samples/synthetic/C02_table.pdf
```

That file is a deduct with its total in parentheses, a time extension that is still "TBD" and
two empty signature lines. Printed for it by the model behind `outputs/` (one field per line
here):

```json
{
  "project_name": {"value": "Riverside Library Renovation", "confidence": 0.997},
  "contract_number": {"value": "PW-2024-055", "confidence": 0.997},
  "change_order_number": {"value": "CO-14", "confidence": 0.997},
  "date": {"value": "2025-11-25", "confidence": 0.997},
  "requested_by": {"value": "Samuel Pruitt, Owner's Representative", "confidence": 0.997},
  "description": {"value": "Omit the landscape irrigation controller upgrade; the existing controller is to remain.", "confidence": 0.997},
  "amount": {"value": -390579.91, "confidence": 0.997},
  "schedule_impact_days": {"value": null, "confidence": 0.961},
  "approval_status": {"value": "pending", "confidence": 0.988},
  "needs_review": false
}
```

The confidences are the ones measured for that model. Another model prints the starting values
instead (0.97, 0.93 and 0.90 in place of 0.997, 0.961 and 0.988) until `make fit` has run with
it.

The JSON goes to stdout and nothing else does. Notes and the reasons for a review go to stderr.

## Setup

- Python 3.11 or newer. The first `make` call builds `.venv` (with `uv` if it is installed,
  otherwise `python3 -m venv`; use `make PYTHON=python3.12 ...` if `python3` is older).
- Any OpenAI-compatible endpoint. `LLM_API_KEY` and `LLM_BASE_URL` come from the environment
  or from `.env`. The model is `LLM_MODEL`, default `gpt-6-luna`.
- The endpoint does not have to support structured outputs, a `temperature` setting or images.
  The client asks for strict JSON Schema output first, then JSON mode, then plain text. It drops
  `temperature` and `reasoning_effort` when the endpoint rejects them and falls back from
  `max_completion_tokens` to `max_tokens`. `LLM_VISION=off` skips page images.
- Optional: `LLM_TIMEOUT` (seconds per call, default 60), `LLM_MAX_PAGES` (fewer than the
  default six pages per file, for models with a small context window), `LLM_CACHE` (a folder
  where answers are kept between runs).

Other ways to run it:

```
cat pasted.txt | make extract FILE=-            # pasted text from stdin (a PDF works too)
make extract FILE=co.pdf DETAIL=1               # adds _meta: evidence, checks, model usage
make test                                       # offline, no key needed
make lint                                       # ruff
```

A PDF is recognised by its content, so the file name does not matter. A file that cannot be
read is an error on stderr and exit code 2, with nothing on stdout.

Without a key it still answers, from regex rules only, and asks for review.

## Output

The schema is in [`schema/change_order.schema.json`](schema/change_order.schema.json).

| field | value |
|---|---|
| `project_name`, `contract_number`, `change_order_number`, `requested_by`, `description` | text as written |
| `date` | date of the change order itself, `YYYY-MM-DD`. A date that only appears beside a signature is not used |
| `amount` | net change in dollars. Increase positive, decrease negative, `0` when the document says the price does not change |
| `schedule_impact_days` | days added (positive) or removed (negative). `0` when it says no change. `null` for "TBD" |
| `approval_status` | `approved`, `pending` or `rejected` (see below) |
| `needs_review` | `true` when a check failed, a field is below the review threshold (0.85), the readings of a field disagree, or the document could not be read cleanly |

A field the document does not state is `null`. A `null` has a confidence too: how sure the
pipeline is that the field is really not there.

`approval_status` is derived, because most change orders do not print a status:

- `approved`: every signature block is signed, or the document says so (a status line, an APPROVED stamp),
  and nothing else on the page says otherwise. One contractor signature alone is an offer, not an approval.
- `pending`: unsigned or partly signed, or stated as pending.
- `rejected`: stated as rejected, void, denied, cancelled or withdrawn.
- `null`: no signature blocks and no stated status. A name typed under an email is not a
  signature block.

## How it works

```
file ─▶ reader      text layer, form fields, page images
     ─▶ readings    regex rules │ model on the text │ model on the page images │ model on its own transcription
     ─▶ resolve     parse, check each quote against the document, compare the readings, grade the evidence
     ─▶ validate    sums to the cent, ranges, cross-field rules
     ─▶ confidence  evidence tier ─▶ confidence per field ─▶ needs_review
```

- The model copies and quotes. It returns each value as written plus the line it came from.
  Code parses dates and money, applies the sign, adds up the sums and decides the status.
- The quote only says where to look. A value that is not on the page at that place is
  dropped: the field becomes `null` and the document is flagged.
- Each document is read more than once, by readers that do not share mistakes: the text layer,
  the page image, and for scans or signatures a transcription that is read again. Pasted text
  costs one model call, a typed PDF with no signature blocks two, a scan or a signed form
  three to five.
- When the form prints `before + this change = after` and it closes to the cent, that settles
  the amount and its sign. This also catches a wrong digit in an OCR layer.
- Confidence is not the model's opinion. Each field gets an evidence tier (two independent
  readings agree, one reading only, readings disagree, ...). The number that goes with a tier
  is measured on labelled documents by `make fit` and kept in `src/co_extract/calibration.json`
  with the name of the model it was measured with. The committed table belongs to the local
  model behind `outputs/`. A run with any other model prints the starting values, says so on
  stderr and reads `provisional` in `_meta.calibration`, until `make fit` has run with that
  model. See [`WRITEUP.md`](WRITEUP.md).

## Evaluation

```
make eval-plan      # what a full run would call and roughly cost, without calling anything
make eval           # score the labelled documents, rewrite eval/REPORT.md
make fit            # same, but refit the confidence table on the dev split first
make samples        # fetch the public change orders listed in samples/public/manifest.json
make outputs        # run every sample and store what the pipeline prints
```

- `make eval` writes `eval/REPORT.md` from the runs kept in `eval/results/`: accuracy per field
  and per confidence tier, silent errors, false and missed flags. The report is written by the
  script, never by hand. The committed one holds two runs: the local model named below, and
  the regex rules with no model.
- Text fields are compared loosely where the wording varies (case, punctuation, a name with or
  without its title) and strictly where a difference changes the meaning (a digit, "Phase 2"
  against "Phase 3").
- `samples/synthetic/` has 48 generated documents (`eval/synth.py`, seeded): six layouts,
  typed PDFs, scans with and without a text layer, pasted text. They include deducts in
  parentheses, sums that do not add up, unsigned and voided forms, two change orders in one
  file and documents that are not change orders. 27 of the 48 are kept out of the fit of the
  confidence table.
- `samples/public/manifest.json` lists 16 real documents published by public bodies: counties,
  a city, school districts, a college, and one file of federal contract modifications that are
  not construction change orders. They are not redistributed here; `make samples` fetches them.
- `outputs/<model>/` has the output for every sample, the 48 synthetic ones and the 16 public
  ones, and `outputs/<model>/detail/` the same runs with `_meta`. The committed set comes from
  `qwen3.5:4b`, a 4B open-weights model served locally through Ollama's OpenAI-compatible
  endpoint with a 16k context, so the public files were read with `LLM_MAX_PAGES=2`. It is a
  far weaker reader than a hosted model, and those outputs show the review flag at work more
  than the best case. They were regenerated from cached answers after the last code change,
  which is why `_meta.model` counts cached requests and no tokens. That endpoint settled on
  plain-text replies: the strict-schema and JSON-mode requests have only run against the fake
  server in the tests, and no hosted model has been run.

## Layout

```
src/co_extract/   reader, candidates (regex), llm, prompts, models, normalize, evidence,
                  resolve, tiers, approval, validate, confidence, pipeline, cli
schema/           JSON Schema of the output
eval/             synthetic generator, labels, scoring and fetch scripts, results, the report
samples/          synthetic documents, manifest of the public ones
outputs/          committed outputs
tests/            offline tests, including a fake OpenAI-compatible server
```

## Limits

[`WRITEUP.md`](WRITEUP.md) is the short version: the approach, what the confidence numbers
rest on, and what the review flag does and does not protect against. [`NOTES.md`](NOTES.md)
lists every failure mode seen so far with what was done about it.
