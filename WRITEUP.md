# Write-up

## Approach

The model reads and quotes; code decides. For each field the model returns the value as
written and the line it copied it from. Everything that can go wrong quietly is done in code:

- **Parsing.** Dates, money and day counts are parsed in code. What does not parse becomes
  `null`: `$1.2 million` and `3 weeks` are refused, not repaired.
- **Grounding.** The quote only says where to look. The value has to be on the page at that
  place: figures number by number, codes whole (`17` is not in `2024-117`).
- **Sign of the amount.** The printed sums when `before + change = after` closes to the cent,
  then the marks on the figure (parentheses, a minus, CR), then the wording that governs it,
  and only then the model's call.
- **Approval status.** Derived from the signature blocks and from what the page states, and
  `approved` only when nothing on the page says otherwise.

Each document is read several times by readers that fail in different ways: regex rules and
the model on the text layer, the model on the page images, and for scans and signatures a
transcription that is read again. Disagreement between them is the main signal. Cross-field
checks then look at the result as a whole: sums to the cent, the sign against the wording,
days against the completion dates, the status against the signature blocks, one issued change
order per file.

## Confidence

The model's own `sure` is stored and not used. Confidence comes from the evidence behind a value:

| tier | evidence | starts at |
|---|---|---|
| A | two readers that cannot share a mistake agree (typed text and the page image), or the printed sums close to the cent | 0.97 |
| B | one solid reader: the model on typed text, or two visual passes that agree | 0.90 |
| C | one weak reader: OCR text alone, one look at the image, regex alone, or a value worked out from other figures | 0.70 |
| D | readings disagree, a check failed, or the page contradicts the model | 0.35 |
| N1 | `null`, and a reader able to see the whole page found nothing | 0.93 |
| N2 | `null`, but something was read and thrown away | 0.50 |

`make fit` replaces the starting values with what was measured on the dev documents,
`(right + 10 × start) / (seen + 10)`: three lucky fields cannot lift a weak tier over the
review threshold. The table is kept with the name of the model it was fitted with and is used
for that model only. `needs_review` is set when a check fails, when a field is below 0.85,
and for every D or N2 field whatever the table says.

## How to know the numbers mean something

`make eval` scores the documents kept out of the fit and writes `eval/REPORT.md`: accuracy
per tier next to the number that tier prints, the AUROC of this confidence next to that of the
model's own `sure` on the same fields, silent errors (a wrong field in a document that was not
flagged) with an exact upper bound, and false and missed flags.

Three readers have been measured, each with a table of its own: `gpt-6-luna`, the default;
`claude-haiku-5-5`, another small hosted model; and `qwen3.5:4b`, a 4B open-weights model served
locally under the alias `qwen3.5:4b-ctx16k`. The last one is a much weaker reader, and the useful
one for testing a confidence score: it makes mistakes.

| | `gpt-6-luna` | `claude-haiku-5-5` | `qwen3.5:4b` |
|---|---|---|---|
| replies, pages read per file | strict JSON Schema, 6 | strict JSON Schema, 6 | plain text, 2 |
| held-out synthetic, 27 documents: fields right | 239 of 239 | 239 of 239 | 237 of 239 |
| public, 16 documents, labels not checked: fields right | 119 of 120 | 120 of 120 | 102 of 120 |
| wrong fields in documents that were not flagged | 0 | 0 | 0 |
| held-out documents that pass without review (23 need none) | 23 | 19 | 11 |
| public documents that pass without review (14 need none) | 5 | 7 | 1 |

What each tier prints, and the fields it got right outside the fit (held-out synthetic, public):

| tier | `gpt-6-luna` | `claude-haiku-5-5` | `qwen3.5:4b` |
|---|---|---|---|
| A | 0.997: 158/158, 60/60 | 0.997: 159/159, 65/65 | 0.997: 153/153, 47/48 |
| B | 0.988: 65/65, 27/27 | 0.988: 64/64, 29/29 | 0.988: 60/60, 16/16 |
| C | 0.70: none, 3/3 | 0.769: none, 3/3 | 0.70: 1/1, 1/5 |
| D | 0.409: 1/1, 9/10 | 0.409: 1/1, 3/3 | 0.375: 8/10, 20/26 |
| N1 | 0.963: 15/15, 20/20 | 0.963: 15/15, 20/20 | 0.961: 14/14, 18/20 |
| N2 | 0.50: none, none | 0.50: none, none | 0.545: 1/1, 0/5 |

- **High numbers hold.** Outside the fit, tiers A and B are right in 903 of 904 fields, adding
  the three runs over the same 43 documents.
- **Low numbers are where the mistakes are.** 21 fields are wrong outside the fit, 20 of them
  from the local model. 18 print a number under the review threshold. The other three, one at A
  and two at N1, sit in documents that were flagged for another field.
- **What no silent error is worth.** With 23, 19 and 11 held-out documents passing, it only puts
  the rate under 13%, 15% and 24% (95% bound).
- **What caution costs.** On clean held-out documents `gpt-6-luna` raises no false flag and
  `claude-haiku-5-5` four, all on forwarded emails it does not call a change order. On real
  files both flag about half of what they read right: 8 and 7 of the 14 documents that need no
  review.
- **Where the numbers are only a guess.** C and N2 had at most three fields in any fit, so they
  print close to the starting value. For the local model they hold 1 of 5 and 0 of 5 on the
  public files. Both stay under the review threshold.
- **Against the model's own `sure`,** on the fields where the local model gave one: AUROC 0.974
  against 0.906 on held-out synthetic, where only 2 are wrong, and 0.743 against 0.649 on the
  public set, where 12 are. The hosted runs have one wrong field between them, too few to rank.
- **Run to run.** Each model has one run here. `gpt-6-luna` takes `temperature` 0; the
  `claude-haiku-5-5` endpoint does not. Its 26 dev documents had been run once before with the
  same code, in a pass that is not kept here: 233 of 234 fields came back with the same value, 5
  changed tier, and 2 documents were flagged in one pass and not in the other.
- **Regex rules alone, no model:** 38.5% of the held-out fields, every document flagged.

What this does not prove:

- None of these documents is blind. All of them were looked at while the rules were written,
  the held-out ones too. The split keeps the fit of the table honest and nothing more.
- The synthetic documents come from the same hands as the pipeline. The 16 public ones are the
  fairer test, a small one, and their labels are a first pass (`"checked": false`).
- A table says nothing about another model. One that has not been fitted gets the starting
  values and a note until `make fit` has run with it.
- JSON mode has only run against the fake server in the tests: both hosted endpoints took the
  strict schema and the local one settled on plain text.

## Failure modes

[`NOTES.md`](NOTES.md) lists every one seen so far, on real change orders and on runs with
the three models, each with what was done about it. The ones that shaped the design:

- **Signs.** "Amount added by this change order: ($92,418.55)": label and figure pull
  opposite ways, so negative, tier D, flagged. Brackets right after an amount written out in
  words only repeat it.
- **Ink.** A transcription dropped a VOID stamp, and a small model "read" signatures in names
  it had typed itself. Signatures from a transcription count only when its `[signed]` marks
  back them, and a name typed under an email is not one.
- **Dates beside signatures.** Some forms carry no date of their own. A signing date is not
  the date of the change order, and the page decides which is which, not the reading.
- **Typed pages behind a scanned form.** The text reading saw only the attachment and
  answered from it. The text layer counts as typed only when every page read is typed.
- **Long files.** Six pages are read: page one and the five that read most like a change
  order. A signed copy on page 20 is missed.

What the flag does not protect against:

- Readings that agree on the same wrong value, or on the wrong place. On one public file
  every reading took the description from the typed memo behind the form, which words it
  differently from the form's own box: tier A, and scored wrong.
- A form read as `approved` because every look skipped the same empty signature line. The
  owner check only catches the owner's line.
- A consistent wrong choice, such as a project number taken as the contract number.
- A long text value copied with a small spelling slip. Grounding is strict for figures and
  codes and fuzzy for prose.
- Numeric dates are read month first unless the document itself shows a day-first date.
- Wrong labels in the evaluation set.

## Not done

- Handwriting-heavy forms. Scans depend on the vision model; there is no OCR engine here.
- Several change orders in one file are flagged, not split.
- Formats outside US conventions are refused or flagged rather than read.
