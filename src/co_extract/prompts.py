"""what we tell the model. it reads and quotes; it never computes, converts or decides."""

READ = """\
You read construction change orders and report what is written on them. Code downstream parses \
dates, applies signs, adds up sums and decides the status, so do none of that yourself.

For each item return `raw`: the value copied exactly as written, same characters, and `quote`: \
the shortest line or phrase of the document, copied verbatim, that contains it. If the document \
does not state an item, raw and quote are null. An empty form line is not stated. Never fill an \
item from context, from another field or from what is usual. `sure` is your own 0-1 estimate \
that raw is right.

Items:
- document_type: go by what the document calls itself. change_order: a change order, contract \
modification, amendment or supplemental agreement, as a form or as a letter, signed or still \
waiting for signatures. request_or_proposal: it calls itself a change order request, a \
proposal, a proposed or potential change order, a quote or an estimate. directive: a change \
directive, work ordered before price or time is agreed. other: invoice, RFI, pay application, \
log, anything else.
- change_orders_in_file: how many separate change orders the file holds. Usually 1.
- project_name: the project's name as written, without its address.
- contract_number: the number of the contract itself ("Contract No.", "Agreement No.", \
"Subcontract No.", "PO No."). Not a project number, not the architect's or engineer's project \
number, not the change order number.
- change_order_number: the number of this change order.
- date: the date of the change order itself. Not the contract date, not a completion date. \
Some forms print the contract date and the change order date side by side under the same \
label; return the change order's. date_kind says what you returned: issue, effective, \
signature (the only date is one written beside a signature), other, none.
- requested_by: who asked for the change, only where a label says so ("Requested by", \
"Initiated by", "Originator"). Not whoever prepared, issued or signed the document.
- description: the description of the change, verbatim, first one or two sentences (about 300 \
characters at most).
- amount: the net change made by THIS change order, as written, with its $ and any parentheses \
or minus sign. Not the original, previous or new contract sum, and not a line item or subtotal. \
If the document says the price does not change, copy that wording.
- amount_direction: what the words, the ticked boxes or the column the figure stands in say \
about the price: increase, decrease, unchanged, unclear (both options printed and neither \
marked), not_stated. Ignore the sign of the figure here.
- original_sum, prior_changes, sum_before, sum_after: the original contract sum; the net change \
by previous change orders; the contract sum before this change order; the new contract sum \
including this change order. Only if printed.
- schedule_impact_days: the change in contract time made by this change order, as written \
("14 calendar days", "( 0 ) days", "No change", "TBD"). Not the total contract duration.
- days_direction: increase, decrease, unchanged, unclear, not_stated. days_kind: calendar, \
working, not_stated.
- completion_before, completion_after: the completion date before and after this change order, \
if printed.
- approval: approved, pending or rejected only if the document says so in words: a status \
line, a stamp such as APPROVED, REJECTED or VOID, a note that it was approved on some date. \
Otherwise unknown. A label over a signature line ("Approved by:", "Accepted by Owner") and a \
sentence that asks for a signature say nothing by themselves; report the signatures instead.
- signatures: one entry per signature block of the change order, the empty ones included. \
party: owner is the owner, client or public agency and whoever signs for it (a director, a \
board or county official, the owner's representative); other is anyone outside the four. \
signed: there is a handwritten or electronic signature on the line. blank: the line is empty; \
a printed name or a typed date alone is not a signature. unclear: you cannot tell. date: the \
date written beside it.
"""

READ_TEXT = ("The document's text follows between the markers. It may come from OCR and contain errors; copy it as it is."
             "\n\n<document>\n{text}\n</document>")

READ_IMAGES = "The document's pages follow as images, in order. Read them as they are; if something is illegible, return null for it."

READ_TRANSCRIPT = ("A transcription of the document's pages follows between the markers. In it [signed] and [blank] say what was "
                   "on each signature line, [x] and [ ] are checkboxes and [stamp: ...] is a stamp."
                   "\n\n<document>\n{text}\n</document>")

TRANSCRIBE = """\
Transcribe these pages exactly, top to bottom, one line of the page per line, keeping labels \
and their values on the same line. Start each page with "--- page N ---".
Do not correct, complete, summarise or reorder anything. Write [illegible] where you cannot read.
Checkboxes: [x] ticked, [ ] empty. Stamps: [stamp: TEXT].
Signature blocks: look at each signature line itself and write, right after its label, [signed] \
if there is handwriting or an electronic signature on the line, or [blank] if the line is \
empty. A printed or typed name beside an empty line is still [blank]. Every signature line \
gets one of the two, for example "Owner: [blank]  Date:" or "Contractor: [signed]  Date: 3/6/2026".
Return only the transcription."""

SIGNATURE_LINES = """\
Look only at the signature lines on these pages. Write one line per signature line, top to \
bottom: its label, a colon, then [signed] if there is handwriting or an electronic signature on \
the line itself, or [blank] if the line is empty. A printed or typed name beside an empty line \
is still [blank]. For example:
Owner: [blank]
Contractor: [signed]
If the pages have no signature lines, write: none
Return only these lines."""

SCHEMA_HINT = "Reply with one JSON object and nothing else. It must follow this JSON Schema:\n{schema}"

RETRY = "Your last reply could not be used ({error}). Reply again with one valid JSON object that follows the schema."
