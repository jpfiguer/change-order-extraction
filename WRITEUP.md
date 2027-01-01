# Write-up

## Approach

The model reads and quotes; code decides. For each field the model returns the value and the
line it copied it from. Code checks that the value is on the page at that place, parses dates
and amounts, and works out the sign and the approval status. What is not on the page, or does
not parse, becomes `null`.

Each document is read in several ways: regex rules, the model on the text, the model on the
page images, and a transcription for scans and signatures. Disagreement between them is the
main warning. Cross-field checks follow: contract sums to the cent, the sign against the
wording, days against the completion dates, the status against the signatures.

## Confidence

The model's own opinion is stored and not used. A confidence says how often that kind of
evidence was right on 21 labelled documents, held back towards a cautious starting value when
there are few cases. With the default model:

| evidence behind the field | confidence |
|---|---|
| two readers that fail in different ways agree, or the printed sums close | 0.997 |
| one solid reader | 0.988 |
| one weak reader | 0.70 |
| readings disagree, or a check failed | 0.409 |
| `null`, and a reader that sees the whole page found nothing | 0.963 |
| `null`, but something was read and thrown away | 0.50 |

The 0.70 and the 0.50 are still starting values, because the fit had no such case, and the 0.409
rests on one. `needs_review` is set when a check fails or a field is under 0.85.

## Do the numbers mean something?

Measured on 27 synthetic documents kept out of the fit and 16 real public ones:

| | `gpt-6-luna` (default) | `claude-haiku-5-5` | `qwen3.5:4b` (local) |
|---|---|---|---|
| synthetic, fields right | 239/239 | 239/239 | 237/239 |
| public, fields right | 119/120 | 120/120 | 102/120 |
| wrong fields in documents not flagged | 0 | 0 | 0 |
| documents that pass without review (37 of the 43 need none) | 28 | 26 | 12 |

- **High means right.** Over the three runs, 903 of the 904 fields at 0.988 or more were right.
- **Low is where the mistakes are.** Of 21 wrong fields, 18 were under 0.85. The other three, one
  value and two `null`s, were in documents flagged for another field. The weak local model made
  20 of the 21, which is why it is here.
- **It is a small test.** With 23 synthetic documents passing, zero silent errors only puts the
  rate under 13% (95% bound). All the documents were looked at while the rules were written, and
  the labels of the public ones are a first pass that still needs a second check.

## Failure modes

- **Too careful on real files.** The default model flags 8 of the 14 public documents that need
  no review.
- **Every reading makes the same mistake.** Then the confidence is high and wrong. Seen once: a
  description taken from the memo behind the form.
- **An empty signature line nobody reports.** The form can come out as `approved`. Only the
  owner's line has a check of its own.
- **Label and figure disagree.** "Amount added by this change order: ($92,418.55)" is
  read as negative, and flagged.
- **Long files.** Six pages are read. A signed copy on page 20 is missed.
- **Several change orders in one file** are flagged, not split.
- **Handwriting and scans** depend on the vision model. There is no OCR engine.
- **US formats only.** Numeric dates are read month first unless the page shows otherwise.

[`NOTES.md`](NOTES.md) has the full list, what was done about each one, and the results per
kind of evidence.
