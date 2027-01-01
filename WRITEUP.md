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

The committed table and report come from `qwen3.5:4b`, a 4B open-weights model served
locally: a much weaker reader than the hosted models this is meant for. No hosted model has
been run. Right answers out of fields seen, per tier:

| tier | dev (fitted here) | prints | held-out synthetic | public, labels not checked |
|---|---|---|---|---|
| A | 93 of 93 | 0.997 | 153 of 153 | 47 of 48 |
| B | 73 of 73 | 0.988 | 60 of 60 | 16 of 16 |
| C | none | 0.70 | 1 of 1 | 1 of 5 |
| D | 1 of 2 | 0.375 | 8 of 10 | 20 of 26 |
| N1 | 8 of 8 | 0.961 | 14 of 14 | 18 of 20 |
| N2 | 1 of 1 | 0.545 | 1 of 1 | 0 of 5 |

- **Held-out synthetic, 27 documents.** 237 of 239 fields right. The two wrong ones are an
  approval status at tier D, in flagged documents. 11 documents pass without review and none
  carries a wrong field; with 11 documents that only puts the silent-error rate under 24% (95%
  bound). 10 of the 23 documents that need no review are flagged with every field right: four
  emails the model calls a request, two where its readings of the approval disagree, one where
  the stated status and the signature blocks do not match, three single misreadings.
- **Public, 16 documents, two pages read per file.** 102 of 120 scored fields right. 15 are
  flagged; the one that passes has every field right. A and B hold, 63 of 64. C and N2 do not:
  the fit had no field and one field to go on, the table prints 0.70 and 0.545, and here they
  hold 1 of 5 and 0 of 5. Both numbers are under the review threshold, so every one of those
  fields was flagged.
- **Against the model's own `sure`,** on the fields where it gave one: AUROC 0.974 against 0.906
  on held-out synthetic, where only 2 fields are wrong, and 0.743 against 0.649 on the public
  set, where 12 are.
- **Regex rules alone, no model:** 38.5% of the held-out fields, every document flagged.

What this does not prove:

- None of these documents is blind. All of them were looked at while the rules were written,
  the held-out ones too. The split keeps the fit of the table honest and nothing more.
- The synthetic documents come from the same hands as the pipeline. The 16 public ones are the
  fairer test, a small one, and their labels are a first pass (`"checked": false`).
- The table belongs to one small model. Any other model gets the starting values and a note
  until `make fit` has run with it.
- The local endpoint settled on plain-text replies. The strict-schema and JSON-mode requests
  have only run against the fake server in the tests.

## Failure modes

[`NOTES.md`](NOTES.md) lists every one seen so far, on real change orders and on runs with the
small model, each with what was done about it. The ones that shaped the design:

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
