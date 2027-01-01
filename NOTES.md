# Notes

The long version of [`WRITEUP.md`](WRITEUP.md): the checks, and every failure mode seen so far
with what was done about it.

## Validation

Beyond types: contract sums add up to the cent (only when the form prints the sum before the
change), the sign matches the wording, the change is smaller than the contract, day counts
match the completion dates, dates are in range and not after the first signature, the status
matches the signature blocks, an approval read off signatures carries the owner's (subcontracts
aside), contract and change order numbers differ, and the file is one issued change order, not a
proposal, a directive or two change orders.

Any failed check sets `needs_review`. The fields a check names drop to tier D, or to N2 when
they are `null`. The check on the file as a whole (is this one issued change order) flags the
document and leaves the fields as they were read.

## Failure modes

Seen on real change orders (`samples/public/manifest.json`), on runs with a small local model,
or while reviewing the code:

1. **Wrong OCR layer.** One scan carries `14.802.01` for $14,802.03. The text reading is
   refused; the image reading closes with the printed sums.
2. **Typewritten forms.** OCR splits numbers (`$ 3, 180. 00`). A space after a separator is
   repaired; anything else malformed is refused. The repair stops where another number begins:
   after cents, before a single digit, before a count of days (`$5,000. 14 calendar days` is two
   numbers). `$850, 120 LF` (a price, then 120 linear feet) is still taken for one figure.
3. **Two dates under one label.** AIA G701 prints the contract date and the change order date
   side by side. A small model took the first one. The column headings now decide; without
   them the date is capped at tier C.
4. **No document date.** Some county forms only carry dates beside signatures. When a reading
   says so, `date` is `null` with a note. A small model called the contractor's signing date
   the issue date in both looks. The transcription shows that date on the contractor's line
   and nowhere else, so that reading is dropped and what is left is tier C, flagged.
   A row of `Date:` entries under the line that names the signers is recognised from the
   page itself, whatever the reading reported: `null`, flagged. A public owner signs through
   an official, so a title such as `County Commissioner Precinct 1` names a signer too.
5. **Brackets.** "Amount added by this change order: ($92,418.55)": label and figure pull
   opposite ways, so negative, tier D, flagged. "Twelve Thousand Five Hundred Dollars
   ($12,500.00)" is not a deduction: brackets right after an amount in words only repeat it.
6. **Direction misread.** A 4B local model read "a credit of $475,705.88" as an increase in
   two of three readings. The wording on the page decides, and when no reading saw it on its
   own the field is flagged.
7. **Cover memo against the form.** The memo says approved; the owner's line is empty.
   Result: `pending`, flagged.
8. **Stamps and ink.** A transcription dropped a VOID stamp the direct image reading saw: they
   disagree, so the document is flagged. A small model also transcribed signature blocks as
   plain names and then "read" three signatures in its own text. Signatures from the second
   look count only when `[signed]` marks back them; when the marks are missing, one more
   question asks about the signature lines alone. Asked that, the same model once marked
   every label on the form, so an answer with more than eight lines is ignored.
9. **A status with no words behind it.** The same model answered `pending` on letters that
   carry both signatures and quoted "Please sign below to confirm acceptance". The sentence
   states nothing, but a reading that saw something against approval is not overruled:
   `pending`, tier D, flagged. The value is wrong and the flag catches it, which is the cheap
   side to be wrong on.
10. **Empty lines both looks skipped.** On a county form a small model listed the lines that
    were signed and left out the empty ones, in both looks, and took the form's
    `[ ] APPROVED` boxes for a status: `approved`, tier B. Three rules came of it. An option
    the form prints is not a statement. An empty line read from a transcription counts even
    when the transcription has no marks. A line that heads the approval with no mark and no
    date stops an approval. Those forms now give `pending`, tier D, flagged.
11. **A name under an email.** The first full evaluation run showed it. A small model listed
    the sender's typed name as a signature, one signature alone is an offer, and the output
    was `pending` at tier B for an email that states no status. Pasted text now counts a
    signature only where it shows a place to sign (a line, `/s/`, a label). That email gives
    `null`, flagged.
12. **Typed pages behind a scanned form.** Page one was a scan with no text layer and the
    code chart behind it was typed. The text reading only ever saw the chart and returned it
    as the description, and it passed for the right answer because it held the same words.
    The text layer now counts as typed only when every page read is typed, and two answers
    are the same only when the shorter one is one stretch of the longer one. A typed memo
    that restates the change in its own words still gets through: see the write-up.
13. **Long files.** Six pages are read: page one and the five that read most like a change
    order. A signed copy on page 20 is missed.
14. **A status line nobody quoted.** `Status: Declined` under two signatures: when the readings
    report the signatures and miss the line, the form came out `approved`. The regex reading
    of a status line cannot approve anything, but it now stops an approval: `rejected`,
    tier D, flagged. One list of status words serves the regex, the resolver and the parsing
    of the model's answer.
