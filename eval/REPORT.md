# Evaluation

Written by `eval/evaluate.py` from the files in `eval/results/`. Nothing here is typed by hand.

## claude-haiku-5-5

Run on 2027-01-01. Output mode `json_schema`. 223 model requests, 1,498,161 tokens in, 430,197 out, 27 s per document on average. At most 6 pages read per file.
Confidence table: 21 labelled documents (dev split), 2027-01-01, fitted with claude-haiku-5-5.

Documents: 16 public, 48 synthetic. Labels checked by a person or generated together with the document: 48; not yet checked: 16.

### Held-out documents (kept out of the fit of the confidence table)

27 documents, 239 scored fields. Field accuracy 100.0% (95% interval 100.0% to 100.0%).

| field | right | wrong value | made up | missed |
|---|---|---|---|---|
| project_name | 27/27 | 0 | 0 | 0 |
| contract_number | 27/27 | 0 | 0 | 0 |
| change_order_number | 26/26 | 0 | 0 | 0 |
| date | 27/27 | 0 | 0 | 0 |
| requested_by | 27/27 | 0 | 0 | 0 |
| description | 27/27 | 0 | 0 | 0 |
| amount | 25/25 | 0 | 0 | 0 |
| schedule_impact_days | 27/27 | 0 | 0 | 0 |
| approval_status | 26/26 | 0 | 0 | 0 |

Does the confidence mean something? Each row is one kind of evidence; `stated` is the number the output carries.

| tier | fields | right | measured | 95% interval | stated |
|---|---|---|---|---|---|
| A | 159 | 159 | 100.0% | 97.6% to 100.0% | 0.997 |
| B | 64 | 64 | 100.0% | 94.3% to 100.0% | 0.988 |
| D | 1 | 1 | 100.0% | 20.7% to 100.0% | 0.409 |
| N1 | 15 | 15 | 100.0% | 79.6% to 100.0% | 0.963 |

- Mean gap between stated and measured, weighted by fields: 1.0%.
- Ranking: AUROC of our confidence n/a over all 239 fields, 0 of them wrong (0.5 is a coin, 1.0 is perfect). On the 230 fields where the model gave its own `sure`, 0 of them wrong: ours n/a, the model's n/a.

| keep fields with confidence at least | fields kept | of those wrong |
|---|---|---|
| 0.997 | 159 (67%) | 0 |
| 0.988 | 223 (93%) | 0 |
| 0.963 | 238 (100%) | 0 |
| 0.409 | 239 (100%) | 0 |

Review decision: 19 of 27 documents went through without review.
- Silent errors (a wrong field in a document that was not flagged): 0 fields, in 0 of 19 accepted documents. With this sample, the share of accepted documents that carry one could be as high as 14.6% (95% upper limit).
- Documents flagged with a wrong or missing field, so the flag did its job: 0.
- False flags (every field right, flagged anyway): 4 of 23 clean documents.
  - E02: is_a_change_order: this does not look like a change order
  - E04: is_a_change_order: this does not look like a change order
  - E06: is_a_change_order: this does not look like a change order
  - E08: is_a_change_order: this does not look like a change order
- Missed flags (labelled as needing a person, not flagged): 0 of 4.

### Development documents (the confidence table is fitted here)

21 documents, 177 scored fields. Field accuracy 100.0% (95% interval 100.0% to 100.0%).

| field | right | wrong value | made up | missed |
|---|---|---|---|---|
| project_name | 20/20 | 0 | 0 | 0 |
| contract_number | 20/20 | 0 | 0 | 0 |
| change_order_number | 19/19 | 0 | 0 | 0 |
| date | 20/20 | 0 | 0 | 0 |
| requested_by | 20/20 | 0 | 0 | 0 |
| description | 20/20 | 0 | 0 | 0 |
| amount | 20/20 | 0 | 0 | 0 |
| schedule_impact_days | 20/20 | 0 | 0 | 0 |
| approval_status | 18/18 | 0 | 0 | 0 |

Does the confidence mean something? Each row is one kind of evidence; `stated` is the number the output carries.

| tier | fields | right | measured | 95% interval | stated |
|---|---|---|---|---|---|
| A | 92 | 92 | 100.0% | 96.0% to 100.0% | 0.997 |
| B | 72 | 72 | 100.0% | 94.9% to 100.0% | 0.988 |
| C | 3 | 3 | 100.0% | 43.8% to 100.0% | 0.769 |
| D | 1 | 1 | 100.0% | 20.7% to 100.0% | 0.409 |
| N1 | 9 | 9 | 100.0% | 70.1% to 100.0% | 0.963 |

- Mean gap between stated and measured, weighted by fields: 1.6%.
- Ranking: AUROC of our confidence n/a over all 177 fields, 0 of them wrong (0.5 is a coin, 1.0 is perfect). On the 172 fields where the model gave its own `sure`, 0 of them wrong: ours n/a, the model's n/a.

| keep fields with confidence at least | fields kept | of those wrong |
|---|---|---|
| 0.997 | 92 (52%) | 0 |
| 0.988 | 164 (93%) | 0 |
| 0.963 | 173 (98%) | 0 |
| 0.769 | 176 (99%) | 0 |
| 0.409 | 177 (100%) | 0 |

Review decision: 13 of 21 documents went through without review.
- Silent errors (a wrong field in a document that was not flagged): 0 fields, in 0 of 13 accepted documents. With this sample, the share of accepted documents that carry one could be as high as 20.6% (95% upper limit).
- Documents flagged with a wrong or missing field, so the flag did its job: 0.
- False flags (every field right, flagged anyway): 5 of 18 clean documents.
  - A09: approval_status: low confidence, 0.77 (a signature cannot be made out)
  - B03: requested_by: low confidence, 0.77
  - C07: amount: low confidence, 0.41 (a labelled value in the text differs)
  - D05: approval_status: low confidence, 0.77 (a signature cannot be made out)
  - E01: is_a_change_order: this does not look like a change order
- Missed flags (labelled as needing a person, not flagged): 0 of 3.

### Documents whose labels nobody has checked yet (not counted above)

16 documents, 120 scored fields. Field accuracy 100.0% (95% interval 100.0% to 100.0%).

| field | right | wrong value | made up | missed |
|---|---|---|---|---|
| project_name | 13/13 | 0 | 0 | 0 |
| contract_number | 12/12 | 0 | 0 | 0 |
| change_order_number | 15/15 | 0 | 0 | 0 |
| date | 10/10 | 0 | 0 | 0 |
| requested_by | 11/11 | 0 | 0 | 0 |
| description | 15/15 | 0 | 0 | 0 |
| amount | 15/15 | 0 | 0 | 0 |
| schedule_impact_days | 15/15 | 0 | 0 | 0 |
| approval_status | 14/14 | 0 | 0 | 0 |

Does the confidence mean something? Each row is one kind of evidence; `stated` is the number the output carries.

| tier | fields | right | measured | 95% interval | stated |
|---|---|---|---|---|---|
| A | 65 | 65 | 100.0% | 94.4% to 100.0% | 0.997 |
| B | 29 | 29 | 100.0% | 88.3% to 100.0% | 0.988 |
| C | 3 | 3 | 100.0% | 43.8% to 100.0% | 0.769 |
| D | 3 | 3 | 100.0% | 43.8% to 100.0% | 0.409 |
| N1 | 20 | 20 | 100.0% | 83.9% to 100.0% | 0.963 |

- Mean gap between stated and measured, weighted by fields: 3.1%.
- Ranking: AUROC of our confidence n/a over all 120 fields, 0 of them wrong (0.5 is a coin, 1.0 is perfect). On the 108 fields where the model gave its own `sure`, 0 of them wrong: ours n/a, the model's n/a.

| keep fields with confidence at least | fields kept | of those wrong |
|---|---|---|
| 0.997 | 65 (54%) | 0 |
| 0.988 | 94 (78%) | 0 |
| 0.963 | 114 (95%) | 0 |
| 0.769 | 117 (98%) | 0 |
| 0.409 | 120 (100%) | 0 |

Review decision: 7 of 16 documents went through without review.
- Silent errors (a wrong field in a document that was not flagged): 0 fields, in 0 of 7 accepted documents. With this sample, the share of accepted documents that carry one could be as high as 34.8% (95% upper limit).
- Documents flagged with a wrong or missing field, so the flag did its job: 0.
- False flags (every field right, flagged anyway): 7 of 14 clean documents.
  - S01: requested_by: null is doubtful, 0.50 (a labelled value shows in the text but the model did not take it)
  - S03: description: low confidence, 0.77 (a value was read but it is not in the document where its quote points)
  - S04: amount: low confidence, 0.41 (the wording says increase; the model read it as decreasing)
  - S08: description: low confidence, 0.41 (a value was read but it is not in the document where its quote points)
  - S11: description: low confidence, 0.41 (readings disagree)
  - S14: project_name: low confidence, 0.77 (a value was read but it is not in the document where its quote points); date: low confidence, 0.77 (a date was read but could not be parsed); approval_status: low confidence, 0.77 (a signature cannot be made out)
  - S15: single_change_order: 2 change orders in one file; only the first is reported
- Missed flags (labelled as needing a person, not flagged): 0 of 2.

## gpt-6-luna

Run on 2027-01-01. Output mode `json_schema`. 215 model requests, 1,012,009 tokens in, 156,877 out, 17 s per document on average. At most 6 pages read per file.
Confidence table: 21 labelled documents (dev split), 2027-01-01, fitted with gpt-6-luna.

Documents: 16 public, 48 synthetic. Labels checked by a person or generated together with the document: 48; not yet checked: 16.

### Held-out documents (kept out of the fit of the confidence table)

27 documents, 239 scored fields. Field accuracy 100.0% (95% interval 100.0% to 100.0%).

| field | right | wrong value | made up | missed |
|---|---|---|---|---|
| project_name | 27/27 | 0 | 0 | 0 |
| contract_number | 27/27 | 0 | 0 | 0 |
| change_order_number | 26/26 | 0 | 0 | 0 |
| date | 27/27 | 0 | 0 | 0 |
| requested_by | 27/27 | 0 | 0 | 0 |
| description | 27/27 | 0 | 0 | 0 |
| amount | 25/25 | 0 | 0 | 0 |
| schedule_impact_days | 27/27 | 0 | 0 | 0 |
| approval_status | 26/26 | 0 | 0 | 0 |

Does the confidence mean something? Each row is one kind of evidence; `stated` is the number the output carries.

| tier | fields | right | measured | 95% interval | stated |
|---|---|---|---|---|---|
| A | 158 | 158 | 100.0% | 97.6% to 100.0% | 0.997 |
| B | 65 | 65 | 100.0% | 94.4% to 100.0% | 0.988 |
| D | 1 | 1 | 100.0% | 20.7% to 100.0% | 0.409 |
| N1 | 15 | 15 | 100.0% | 79.6% to 100.0% | 0.963 |

- Mean gap between stated and measured, weighted by fields: 1.0%.
- Ranking: AUROC of our confidence n/a over all 239 fields, 0 of them wrong (0.5 is a coin, 1.0 is perfect). On the 235 fields where the model gave its own `sure`, 0 of them wrong: ours n/a, the model's n/a.

| keep fields with confidence at least | fields kept | of those wrong |
|---|---|---|
| 0.997 | 158 (66%) | 0 |
| 0.988 | 223 (93%) | 0 |
| 0.963 | 238 (100%) | 0 |
| 0.409 | 239 (100%) | 0 |

Review decision: 23 of 27 documents went through without review.
- Silent errors (a wrong field in a document that was not flagged): 0 fields, in 0 of 23 accepted documents. With this sample, the share of accepted documents that carry one could be as high as 12.2% (95% upper limit).
- Documents flagged with a wrong or missing field, so the flag did its job: 0.
- False flags (every field right, flagged anyway): 0 of 23 clean documents.
- Missed flags (labelled as needing a person, not flagged): 0 of 4.

### Development documents (the confidence table is fitted here)

21 documents, 177 scored fields. Field accuracy 100.0% (95% interval 100.0% to 100.0%).

| field | right | wrong value | made up | missed |
|---|---|---|---|---|
| project_name | 20/20 | 0 | 0 | 0 |
| contract_number | 20/20 | 0 | 0 | 0 |
| change_order_number | 19/19 | 0 | 0 | 0 |
| date | 20/20 | 0 | 0 | 0 |
| requested_by | 20/20 | 0 | 0 | 0 |
| description | 20/20 | 0 | 0 | 0 |
| amount | 20/20 | 0 | 0 | 0 |
| schedule_impact_days | 20/20 | 0 | 0 | 0 |
| approval_status | 18/18 | 0 | 0 | 0 |

Does the confidence mean something? Each row is one kind of evidence; `stated` is the number the output carries.

| tier | fields | right | measured | 95% interval | stated |
|---|---|---|---|---|---|
| A | 93 | 93 | 100.0% | 96.0% to 100.0% | 0.997 |
| B | 74 | 74 | 100.0% | 95.1% to 100.0% | 0.988 |
| D | 1 | 1 | 100.0% | 20.7% to 100.0% | 0.409 |
| N1 | 9 | 9 | 100.0% | 70.1% to 100.0% | 0.963 |

- Mean gap between stated and measured, weighted by fields: 1.2%.
- Ranking: AUROC of our confidence n/a over all 177 fields, 0 of them wrong (0.5 is a coin, 1.0 is perfect). On the 174 fields where the model gave its own `sure`, 0 of them wrong: ours n/a, the model's n/a.

| keep fields with confidence at least | fields kept | of those wrong |
|---|---|---|
| 0.997 | 93 (53%) | 0 |
| 0.988 | 167 (94%) | 0 |
| 0.963 | 176 (99%) | 0 |
| 0.409 | 177 (100%) | 0 |

Review decision: 17 of 21 documents went through without review.
- Silent errors (a wrong field in a document that was not flagged): 0 fields, in 0 of 17 accepted documents. With this sample, the share of accepted documents that carry one could be as high as 16.2% (95% upper limit).
- Documents flagged with a wrong or missing field, so the flag did its job: 0.
- False flags (every field right, flagged anyway): 1 of 18 clean documents.
  - C07: amount: low confidence, 0.41 (a labelled value in the text differs)
- Missed flags (labelled as needing a person, not flagged): 0 of 3.

### Documents whose labels nobody has checked yet (not counted above)

16 documents, 120 scored fields. Field accuracy 99.2% (95% interval 97.2% to 100.0%).

| field | right | wrong value | made up | missed |
|---|---|---|---|---|
| project_name | 13/13 | 0 | 0 | 0 |
| contract_number | 12/12 | 0 | 0 | 0 |
| change_order_number | 15/15 | 0 | 0 | 0 |
| date | 10/10 | 0 | 0 | 0 |
| requested_by | 11/11 | 0 | 0 | 0 |
| description | 14/15 | 1 | 0 | 0 |
| amount | 15/15 | 0 | 0 | 0 |
| schedule_impact_days | 15/15 | 0 | 0 | 0 |
| approval_status | 14/14 | 0 | 0 | 0 |

Does the confidence mean something? Each row is one kind of evidence; `stated` is the number the output carries.

| tier | fields | right | measured | 95% interval | stated |
|---|---|---|---|---|---|
| A | 60 | 60 | 100.0% | 94.0% to 100.0% | 0.997 |
| B | 27 | 27 | 100.0% | 87.5% to 100.0% | 0.988 |
| C | 3 | 3 | 100.0% | 43.8% to 100.0% | 0.70 |
| D | 10 | 9 | 90.0% | 59.6% to 98.2% | 0.409 |
| N1 | 20 | 20 | 100.0% | 83.9% to 100.0% | 0.963 |

- Mean gap between stated and measured, weighted by fields: 5.9%.
- Ranking: AUROC of our confidence 0.962 over all 120 fields, 1 of them wrong (0.5 is a coin, 1.0 is perfect). On the 118 fields where the model gave its own `sure`, 1 of them wrong: ours 0.962, the model's 0.671.

| keep fields with confidence at least | fields kept | of those wrong |
|---|---|---|
| 0.997 | 60 (50%) | 0 |
| 0.988 | 87 (72%) | 0 |
| 0.963 | 107 (89%) | 0 |
| 0.70 | 110 (92%) | 0 |
| 0.409 | 120 (100%) | 1 |

Review decision: 5 of 16 documents went through without review.
- Silent errors (a wrong field in a document that was not flagged): 0 fields, in 0 of 5 accepted documents. With this sample, the share of accepted documents that carry one could be as high as 45.1% (95% upper limit).
- Documents flagged with a wrong or missing field, so the flag did its job: 1.
- False flags (every field right, flagged anyway): 8 of 14 clean documents.
  - S01: contract_number: low confidence, 0.70 (2 different labelled values in the document); requested_by: null is doubtful, 0.50 (a labelled value shows in the text but the model did not take it)
  - S04: amount_sign_matches_wording: read as increase, amount is -92418.55; project_name: low confidence, 0.41 (readings disagree); amount: low confidence, 0.41 (check failed: amount_sign_matches_wording)
  - S05: status_matches_signatures: the document states a status that its signature blocks do not support; approval_status: low confidence, 0.41 (the stated status and the signature blocks do not match)
  - S06: amount_sign_matches_wording: read as increase, amount is -3365.65; signed_on_or_after_date: dated 2017-09-19, first signature 2017-08-16; date: low confidence, 0.41 (check failed: signed_on_or_after_date)
  - S11: project_name: low confidence, 0.70 (a value was read but it is not in the document where its quote points); description: low confidence, 0.41 (readings disagree)
  - S13: description: low confidence, 0.41 (readings disagree)
  - S14: requested_by: low confidence, 0.70
  - S15: project_name: low confidence, 0.41 (a labelled value in the text differs)
- Missed flags (labelled as needing a person, not flagged): 0 of 2.

## qwen3.5:4b-ctx16k

Run on 2026-12-31. Output mode `text`. 245 model requests, all answered from the response cache of an earlier run: no token count or timing for this one. At most 2 pages read per file.
Confidence table: 21 labelled documents (dev split), 2026-12-31, fitted with qwen3.5:4b-ctx16k.

Documents: 16 public, 48 synthetic. Labels checked by a person or generated together with the document: 48; not yet checked: 16.

### Held-out documents (kept out of the fit of the confidence table)

27 documents, 239 scored fields. Field accuracy 99.2% (95% interval 97.9% to 100.0%).

| field | right | wrong value | made up | missed |
|---|---|---|---|---|
| project_name | 27/27 | 0 | 0 | 0 |
| contract_number | 27/27 | 0 | 0 | 0 |
| change_order_number | 26/26 | 0 | 0 | 0 |
| date | 27/27 | 0 | 0 | 0 |
| requested_by | 27/27 | 0 | 0 | 0 |
| description | 27/27 | 0 | 0 | 0 |
| amount | 25/25 | 0 | 0 | 0 |
| schedule_impact_days | 27/27 | 0 | 0 | 0 |
| approval_status | 24/26 | 2 | 0 | 0 |

Does the confidence mean something? Each row is one kind of evidence; `stated` is the number the output carries.

| tier | fields | right | measured | 95% interval | stated |
|---|---|---|---|---|---|
| A | 153 | 153 | 100.0% | 97.6% to 100.0% | 0.997 |
| B | 60 | 60 | 100.0% | 94.0% to 100.0% | 0.988 |
| C | 1 | 1 | 100.0% | 20.7% to 100.0% | 0.70 |
| D | 10 | 8 | 80.0% | 49.0% to 94.3% | 0.375 |
| N1 | 14 | 14 | 100.0% | 78.5% to 100.0% | 0.961 |
| N2 | 1 | 1 | 100.0% | 20.7% to 100.0% | 0.545 |

- Mean gap between stated and measured, weighted by fields: 2.8%.
- Ranking: AUROC of our confidence 0.983 over all 239 fields, 2 of them wrong (0.5 is a coin, 1.0 is perfect). On the 135 fields where the model gave its own `sure`, 2 of them wrong: ours 0.974, the model's 0.906.

| keep fields with confidence at least | fields kept | of those wrong |
|---|---|---|
| 0.997 | 153 (64%) | 0 |
| 0.988 | 213 (89%) | 0 |
| 0.961 | 227 (95%) | 0 |
| 0.70 | 228 (95%) | 0 |
| 0.545 | 229 (96%) | 0 |
| 0.375 | 239 (100%) | 2 |

Review decision: 11 of 27 documents went through without review.
- Silent errors (a wrong field in a document that was not flagged): 0 fields, in 0 of 11 accepted documents. With this sample, the share of accepted documents that carry one could be as high as 23.8% (95% upper limit).
- Documents flagged with a wrong or missing field, so the flag did its job: 2.
- False flags (every field right, flagged anyway): 10 of 23 clean documents.
  - A02: approval_status: low confidence, 0.38 (readings disagree)
  - A10: approval_status: low confidence, 0.38 (readings disagree)
  - D02: status_matches_signatures: the document states a status that its signature blocks do not support; approval_status: low confidence, 0.38 (the stated status and the signature blocks do not match)
  - E02: is_an_issued_change_order: looks like a request or proposal
  - E04: is_an_issued_change_order: looks like a request or proposal
  - E06: is_an_issued_change_order: looks like a request or proposal
  - E08: is_an_issued_change_order: looks like a request or proposal; approval_status: null is doubtful, 0.55 (signatures were read from typed text that shows no place to sign; they were not counted)
  - F01: change_order_number: low confidence, 0.70 (a value was read but it is not in the document where its quote points)
  - F02: amount_sign_matches_wording: read as increase, amount is -336779.07; amount: low confidence, 0.38 (check failed: amount_sign_matches_wording)
  - F06: contract_number: low confidence, 0.38 (readings disagree)
- Missed flags (labelled as needing a person, not flagged): 0 of 4.

### Development documents (the confidence table is fitted here)

21 documents, 177 scored fields. Field accuracy 99.4% (95% interval 98.1% to 100.0%).

| field | right | wrong value | made up | missed |
|---|---|---|---|---|
| project_name | 20/20 | 0 | 0 | 0 |
| contract_number | 20/20 | 0 | 0 | 0 |
| change_order_number | 19/19 | 0 | 0 | 0 |
| date | 20/20 | 0 | 0 | 0 |
| requested_by | 20/20 | 0 | 0 | 0 |
| description | 20/20 | 0 | 0 | 0 |
| amount | 20/20 | 0 | 0 | 0 |
| schedule_impact_days | 20/20 | 0 | 0 | 0 |
| approval_status | 17/18 | 1 | 0 | 0 |

Does the confidence mean something? Each row is one kind of evidence; `stated` is the number the output carries.

| tier | fields | right | measured | 95% interval | stated |
|---|---|---|---|---|---|
| A | 93 | 93 | 100.0% | 96.0% to 100.0% | 0.997 |
| B | 73 | 73 | 100.0% | 95.0% to 100.0% | 0.988 |
| D | 2 | 1 | 50.0% | 9.5% to 90.5% | 0.375 |
| N1 | 8 | 8 | 100.0% | 67.6% to 100.0% | 0.961 |
| N2 | 1 | 1 | 100.0% | 20.7% to 100.0% | 0.545 |

- Mean gap between stated and measured, weighted by fields: 1.2%.
- Ranking: AUROC of our confidence 0.997 over all 177 fields, 1 of them wrong (0.5 is a coin, 1.0 is perfect). On the 109 fields where the model gave its own `sure`, 1 of them wrong: ours 0.995, the model's 0.931.

| keep fields with confidence at least | fields kept | of those wrong |
|---|---|---|
| 0.997 | 93 (53%) | 0 |
| 0.988 | 166 (94%) | 0 |
| 0.961 | 174 (98%) | 0 |
| 0.545 | 175 (99%) | 0 |
| 0.375 | 177 (100%) | 1 |

Review decision: 14 of 21 documents went through without review.
- Silent errors (a wrong field in a document that was not flagged): 0 fields, in 0 of 14 accepted documents. With this sample, the share of accepted documents that carry one could be as high as 19.3% (95% upper limit).
- Documents flagged with a wrong or missing field, so the flag did its job: 1.
- False flags (every field right, flagged anyway): 3 of 18 clean documents.
  - C07: amount: low confidence, 0.38 (a labelled value in the text differs)
  - D05: date: null is doubtful, 0.55 (a date was read as the document's, but the page shows it only beside a signature)
  - E01: is_an_issued_change_order: looks like a request or proposal
- Missed flags (labelled as needing a person, not flagged): 0 of 3.

### Documents whose labels nobody has checked yet (not counted above)

16 documents, 120 scored fields. Field accuracy 85.0% (95% interval 76.0% to 92.3%).

| field | right | wrong value | made up | missed |
|---|---|---|---|---|
| project_name | 12/13 | 0 | 0 | 1 |
| contract_number | 8/12 | 1 | 2 | 1 |
| change_order_number | 14/15 | 0 | 0 | 1 |
| date | 10/10 | 0 | 0 | 0 |
| requested_by | 11/11 | 0 | 0 | 0 |
| description | 11/15 | 3 | 0 | 1 |
| amount | 13/15 | 0 | 0 | 2 |
| schedule_impact_days | 12/15 | 2 | 0 | 1 |
| approval_status | 11/14 | 3 | 0 | 0 |

Does the confidence mean something? Each row is one kind of evidence; `stated` is the number the output carries.

| tier | fields | right | measured | 95% interval | stated |
|---|---|---|---|---|---|
| A | 48 | 47 | 97.9% | 89.1% to 99.6% | 0.997 |
| B | 16 | 16 | 100.0% | 80.6% to 100.0% | 0.988 |
| C | 5 | 1 | 20.0% | 3.6% to 62.4% | 0.70 |
| D | 26 | 20 | 76.9% | 57.9% to 89.0% | 0.375 |
| N1 | 20 | 18 | 90.0% | 69.9% to 97.2% | 0.961 |
| N2 | 5 | 0 | 0.0% | 0.0% to 43.4% | 0.545 |

- Mean gap between stated and measured, weighted by fields: 14.8%.
- Ranking: AUROC of our confidence 0.793 over all 120 fields, 18 of them wrong (0.5 is a coin, 1.0 is perfect). On the 86 fields where the model gave its own `sure`, 12 of them wrong: ours 0.743, the model's 0.649.

| keep fields with confidence at least | fields kept | of those wrong |
|---|---|---|
| 0.997 | 48 (40%) | 1 |
| 0.988 | 64 (53%) | 1 |
| 0.961 | 84 (70%) | 3 |
| 0.70 | 89 (74%) | 7 |
| 0.545 | 94 (78%) | 12 |
| 0.375 | 120 (100%) | 18 |

Review decision: 1 of 16 documents went through without review.
- Silent errors (a wrong field in a document that was not flagged): 0 fields, in 0 of 1 accepted documents. With this sample, the share of accepted documents that carry one could be as high as 95.0% (95% upper limit).
- Documents flagged with a wrong or missing field, so the flag did its job: 11.
- False flags (every field right, flagged anyway): 2 of 14 clean documents.
  - S11: signed_on_or_after_date: dated 2026-01-07, first signature 2024-01-12; contract_number: low confidence, 0.70 (a value was read but it is not in the document where its quote points); date: low confidence, 0.38 (a date was read but could not be parsed)
  - S13: approval_status: low confidence, 0.38 (readings disagree)
- Missed flags (labelled as needing a person, not flagged): 0 of 2.

## no model (regex rules only)

Run on 2026-12-31. No model requests. At most 2 pages read per file.
Confidence table: not fitted, starting values.

Documents: 16 public, 48 synthetic. Labels checked by a person or generated together with the document: 48; not yet checked: 16.

### Held-out documents (kept out of the fit of the confidence table)

27 documents, 239 scored fields. Field accuracy 38.5% (95% interval 32.2% to 44.9%).

| field | right | wrong value | made up | missed |
|---|---|---|---|---|
| project_name | 8/27 | 0 | 0 | 19 |
| contract_number | 22/27 | 0 | 0 | 5 |
| change_order_number | 15/26 | 0 | 0 | 11 |
| date | 1/27 | 0 | 0 | 26 |
| requested_by | 21/27 | 0 | 0 | 6 |
| description | 0/27 | 0 | 0 | 27 |
| amount | 10/25 | 1 | 0 | 14 |
| schedule_impact_days | 14/27 | 0 | 0 | 13 |
| approval_status | 1/26 | 0 | 0 | 25 |

Does the confidence mean something? Each row is one kind of evidence; `stated` is the number the output carries.

| tier | fields | right | measured | 95% interval | stated |
|---|---|---|---|---|---|
| A | 3 | 3 | 100.0% | 43.8% to 100.0% | 0.97 |
| C | 73 | 73 | 100.0% | 95.0% to 100.0% | 0.70 |
| D | 2 | 1 | 50.0% | 9.5% to 90.5% | 0.35 |
| N2 | 161 | 15 | 9.3% | 5.7% to 14.8% | 0.50 |

- Mean gap between stated and measured, weighted by fields: 36.7%.
- Ranking: AUROC of our confidence 0.908 over all 239 fields, 147 of them wrong (0.5 is a coin, 1.0 is perfect).

| keep fields with confidence at least | fields kept | of those wrong |
|---|---|---|
| 0.97 | 3 (1%) | 0 |
| 0.70 | 76 (32%) | 0 |
| 0.50 | 237 (99%) | 146 |
| 0.35 | 239 (100%) | 147 |

Review decision: 0 of 27 documents went through without review.
- Silent errors (a wrong field in a document that was not flagged): 0 fields, in 0 of 0 accepted documents.
- Documents flagged with a wrong or missing field, so the flag did its job: 23.
- False flags (every field right, flagged anyway): 0 of 23 clean documents.
- Missed flags (labelled as needing a person, not flagged): 0 of 4.

### Development documents (the confidence table is fitted here)

21 documents, 177 scored fields. Field accuracy 33.9% (95% interval 22.7% to 45.1%).

| field | right | wrong value | made up | missed |
|---|---|---|---|---|
| project_name | 6/20 | 0 | 0 | 14 |
| contract_number | 12/20 | 0 | 0 | 8 |
| change_order_number | 9/19 | 0 | 0 | 10 |
| date | 4/20 | 0 | 0 | 16 |
| requested_by | 12/20 | 0 | 0 | 8 |
| description | 0/20 | 0 | 0 | 20 |
| amount | 8/20 | 1 | 0 | 11 |
| schedule_impact_days | 7/20 | 0 | 0 | 13 |
| approval_status | 2/18 | 0 | 0 | 16 |

Does the confidence mean something? Each row is one kind of evidence; `stated` is the number the output carries.

| tier | fields | right | measured | 95% interval | stated |
|---|---|---|---|---|---|
| A | 2 | 2 | 100.0% | 34.2% to 100.0% | 0.97 |
| C | 50 | 49 | 98.0% | 89.5% to 99.6% | 0.70 |
| N2 | 125 | 9 | 7.2% | 3.8% to 13.1% | 0.50 |

- Mean gap between stated and measured, weighted by fields: 38.2%.
- Ranking: AUROC of our confidence 0.921 over all 177 fields, 117 of them wrong (0.5 is a coin, 1.0 is perfect).

| keep fields with confidence at least | fields kept | of those wrong |
|---|---|---|
| 0.97 | 2 (1%) | 0 |
| 0.70 | 52 (29%) | 1 |
| 0.50 | 177 (100%) | 117 |

Review decision: 0 of 21 documents went through without review.
- Silent errors (a wrong field in a document that was not flagged): 0 fields, in 0 of 0 accepted documents.
- Documents flagged with a wrong or missing field, so the flag did its job: 18.
- False flags (every field right, flagged anyway): 0 of 18 clean documents.
- Missed flags (labelled as needing a person, not flagged): 0 of 3.

### Documents whose labels nobody has checked yet (not counted above)

16 documents, 120 scored fields. Field accuracy 41.7% (95% interval 32.8% to 48.8%).

| field | right | wrong value | made up | missed |
|---|---|---|---|---|
| project_name | 1/13 | 1 | 0 | 11 |
| contract_number | 10/12 | 0 | 0 | 2 |
| change_order_number | 9/15 | 0 | 0 | 6 |
| date | 2/10 | 0 | 0 | 8 |
| requested_by | 11/11 | 0 | 0 | 0 |
| description | 0/15 | 0 | 0 | 15 |
| amount | 8/15 | 0 | 0 | 7 |
| schedule_impact_days | 8/15 | 0 | 0 | 7 |
| approval_status | 1/14 | 0 | 0 | 13 |

Does the confidence mean something? Each row is one kind of evidence; `stated` is the number the output carries.

| tier | fields | right | measured | 95% interval | stated |
|---|---|---|---|---|---|
| A | 5 | 5 | 100.0% | 56.6% to 100.0% | 0.97 |
| C | 26 | 25 | 96.2% | 81.1% to 99.3% | 0.70 |
| N2 | 89 | 20 | 22.5% | 15.0% to 32.2% | 0.50 |

- Mean gap between stated and measured, weighted by fields: 26.2%.
- Ranking: AUROC of our confidence 0.794 over all 120 fields, 70 of them wrong (0.5 is a coin, 1.0 is perfect).

| keep fields with confidence at least | fields kept | of those wrong |
|---|---|---|
| 0.97 | 5 (4%) | 0 |
| 0.70 | 31 (26%) | 1 |
| 0.50 | 120 (100%) | 70 |

Review decision: 0 of 16 documents went through without review.
- Silent errors (a wrong field in a document that was not flagged): 0 fields, in 0 of 0 accepted documents.
- Documents flagged with a wrong or missing field, so the flag did its job: 14.
- False flags (every field right, flagged anyway): 0 of 14 clean documents.
- Missed flags (labelled as needing a person, not flagged): 0 of 2.
