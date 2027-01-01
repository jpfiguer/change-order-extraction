"""score the pipeline against labelled documents.

    python eval/evaluate.py            run every labelled document, save eval/results/<model>.json, rebuild eval/REPORT.md
    python eval/evaluate.py --fit      same, but first refit src/co_extract/calibration.json on the dev split
    python eval/evaluate.py --plan     what a run would call and roughly cost, without calling anything
    python eval/evaluate.py --report   rebuild the report from the saved results

a field is right when it matches the label under the same normalisation the pipeline uses
(normalize.same). fields a label marks as unclear are left out of every number: the document
admits more than one reading there. the review flag is scored against the label's own `review`.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import random
import sys
import time
from collections import Counter

from common import ROOT, make_client, slug

from co_extract import confidence, normalize as nz, pipeline, reader
from co_extract.models import FIELDS

LABELS = ROOT / "eval" / "labels"
RESULTS = ROOT / "eval" / "results"
REPORT = ROOT / "eval" / "REPORT.md"
VALUE_TIERS, NULL_TIERS = ("A", "B", "C", "D"), ("N1", "N2")


# ---- data ------------------------------------------------------------------------


def load_labels() -> tuple[list[dict], int]:
    """-> (labelled documents whose file is here, how many labels point at a missing file)."""
    docs, missing = [], 0
    for path in sorted(LABELS.glob("*.json")):
        for doc_id, entry in json.loads(path.read_text()).items():
            if (ROOT / entry["file"]).is_file():
                docs.append({"id": doc_id, **entry})
            else:
                missing += 1
    return docs, missing


def grade(name: str, got, want) -> str:
    if nz.same(name, got, want):
        return "right"
    if want is None:
        return "made_up"   # the document does not state it and we returned something
    if got is None:
        return "missed"    # it is there and we returned null
    return "wrong"


def run_one(doc: dict, client, tab: dict | None) -> dict:
    started = time.monotonic()
    before = dict(client.usage) if client else {}
    rec = {k: doc.get(k) for k in ("id", "file", "source", "split", "layout", "render", "traits", "checked")}
    rec["review_label"] = bool(doc.get("review"))
    try:
        result = pipeline.extract(reader.load(str(ROOT / doc["file"])), client, tab=tab)
    except Exception as e:  # a crash is a result too: scored as what the cli prints then, nine nulls and a flag
        rec["crashed"] = f"{type(e).__name__}: {e}"
        result = pipeline.unreadable(f"crashed: {type(e).__name__}", tab, getattr(client, "model", None))
    out = result.as_dict()
    unclear = set(doc.get("unclear", []))
    rec["fields"] = {
        name: {
            "value": out[name]["value"], "label": doc["expect"][name], "scored": name not in unclear,
            "grade": grade(name, out[name]["value"], doc["expect"][name]),
            "tier": f.tier, "support": f.support, "confidence": out[name]["confidence"], "model_sure": f.sure,
        }
        for name, f in result.fields.items()
    }
    rec.update(needs_review=out["needs_review"], reasons=result.reasons, notes=result.notes,
               seconds=round(time.monotonic() - started, 1))
    if client:
        rec["usage"] = {k: client.usage[k] - before.get(k, 0) for k in client.usage}
    return rec


def run_all(docs: list[dict], client, tab: dict | None, quiet: bool = False) -> list[dict]:
    records = []
    for i, doc in enumerate(docs, 1):
        rec = run_one(doc, client, tab)
        records.append(rec)
        if not quiet:
            wrong = [n for n, f in rec["fields"].items() if f["scored"] and f["grade"] != "right"]
            state = "CRASHED" if rec.get("crashed") else ("review" if rec["needs_review"] else "ok")
            print(f"[{i}/{len(docs)}] {doc['id']:6} {state:7} {rec.get('seconds', 0):6.1f}s  wrong: {', '.join(wrong) or '-'}",
                  file=sys.stderr, flush=True)
    return records


# ---- calibration -------------------------------------------------------------------


def observations(records: list[dict]):
    """(tier, right?) for every scored field. a null is right when the label is null too."""
    for rec in records:
        for f in rec["fields"].values():
            if f["scored"]:
                yield f["tier"], f["grade"] == "right"


def fit(records: list[dict], model: str | None) -> dict:
    """tier -> measured accuracy on these records.

    a stronger tier never ends up below a weaker one: where the counts say otherwise (small
    samples do that) the two are pooled, so neither claims more than the data supports.
    """
    seen, right = Counter(), Counter()
    for tier, ok in observations(records):
        seen[tier] += 1
        right[tier] += ok
    tiers = {}
    # tiers that were pooled share the mean of their starting points
    level = lambda names, r, n: confidence.fitted(r, n, sum(confidence.PRIOR[t] for t in names) / len(names))
    for group in (VALUE_TIERS, NULL_TIERS):
        blocks = [[[t], right[t], seen[t]] for t in group]
        i = 0
        while i < len(blocks) - 1:  # pool adjacent violators, strongest tier first
            a, b = blocks[i], blocks[i + 1]
            if level(*a) < level(*b):
                blocks[i:i + 2] = [[a[0] + b[0], a[1] + b[1], a[2] + b[2]]]
                i = max(i - 1, 0)
            else:
                i += 1
        for names, r, n in blocks:
            for t in names:
                tiers[t] = {"confidence": level(names, r, n), "right": right[t], "seen": seen[t]}
                if len(names) > 1:
                    tiers[t]["pooled_with"] = [x for x in names if x != t]
    docs = len(records)
    return {
        "fitted_on": f"{docs} labelled documents (dev split), {dt.date.today().isoformat()}",
        "model": model,
        "threshold": confidence.REVIEW_THRESHOLD,
        "tiers": {t: tiers[t] for t in confidence.TIERS},
    }


# ---- metrics -----------------------------------------------------------------------


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return 0.0, 1.0
    p = k / n
    centre, half = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0.0, (centre - half) / (1 + z * z / n)), min(1.0, (centre + half) / (1 + z * z / n))


def auroc(pairs: list[tuple[float, bool]]) -> float | None:
    """chance that a right field gets a higher score than a wrong one. ties count half."""
    pos = [s for s, ok in pairs if ok]
    neg = [s for s, ok in pairs if not ok]
    if not pos or not neg:
        return None
    ranked = sorted(pairs, key=lambda p: p[0])
    rank_sum, i = 0.0, 0
    while i < len(ranked):
        j = i
        while j < len(ranked) and ranked[j][0] == ranked[i][0]:
            j += 1
        rank_sum += sum((i + j + 1) / 2 for k in range(i, j) if ranked[k][1])
        i = j
    return (rank_sum - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg))


def upper_bound(errors: int, n: int, level: float = 0.95) -> float | None:
    """one-sided exact (clopper-pearson) upper limit on the true rate after seeing `errors` in n."""
    if n == 0:
        return None
    if errors >= n:
        return 1.0
    at_most = lambda p: sum(math.comb(n, k) * p ** k * (1 - p) ** (n - k) for k in range(errors + 1))
    lo, hi = errors / n, 1.0
    for _ in range(60):  # the rate at which seeing this few errors would be a 5% event
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if at_most(mid) > 1 - level else (lo, mid)
    return hi


def bootstrap(records: list[dict], stat, rounds: int = 2000, seed: int = 7) -> tuple[float, float] | None:
    """95% interval for a statistic, resampling whole documents (fields of one document are not independent)."""
    if len(records) < 2:
        return None
    rng, values = random.Random(seed), []
    for _ in range(rounds):
        value = stat([rng.choice(records) for _ in records])
        if value is not None:
            values.append(value)
    values.sort()
    return (values[int(0.025 * len(values))], values[int(0.975 * len(values)) - 1]) if values else None


def scored(records):
    return [(rec, name, f) for rec in records for name, f in rec["fields"].items() if f["scored"]]


def accuracy(records) -> float | None:
    rows = scored(records)
    return sum(f["grade"] == "right" for _, _, f in rows) / len(rows) if rows else None


def summarise(records: list[dict]) -> dict:
    rows = scored(records)
    accepted = [r for r in records if not r["needs_review"]]
    clean = [r for r in records if not r["review_label"]]
    needs = [r for r in records if r["review_label"]]
    silent = [(rec["id"], name, f) for rec, name, f in scored(accepted) if f["grade"] != "right"]
    silent_docs = sorted({doc_id for doc_id, _, _ in silent})
    said = [f for _, _, f in rows if f["model_sure"] is not None]  # the model's own number, where it gave one
    wrong_in = lambda r: [n for n, f in r["fields"].items() if f["scored"] and f["grade"] != "right"]
    flagged_clean = [r for r in clean if r["needs_review"]]
    by_tier = {}
    for tier in confidence.TIERS:
        hits = [f for _, _, f in rows if f["tier"] == tier]
        k = sum(f["grade"] == "right" for f in hits)
        by_tier[tier] = {"n": len(hits), "right": k, "wilson": wilson(k, len(hits)),
                         "stated": hits[0]["confidence"] if hits else None}
    gaps = [(t["n"], abs(t["right"] / t["n"] - t["stated"])) for t in by_tier.values() if t["n"]]
    return {
        "documents": len(records), "crashed": [r["id"] for r in records if r.get("crashed")],
        "fields": len(rows), "accuracy": accuracy(records), "accuracy_ci": bootstrap(records, accuracy),
        "by_field": {name: Counter(f["grade"] for _, n, f in rows if n == name) for name in FIELDS},
        "by_tier": by_tier,
        "calibration_gap": sum(n * g for n, g in gaps) / sum(n for n, _ in gaps) if gaps else None,
        "auroc_confidence": auroc([(f["confidence"], f["grade"] == "right") for _, _, f in rows]),
        # the comparison with the model's own number only means something on the same fields
        "said": len(said), "said_wrong": sum(f["grade"] != "right" for f in said),
        "wrong": sum(f["grade"] != "right" for _, _, f in rows),
        "auroc_confidence_same": auroc([(f["confidence"], f["grade"] == "right") for f in said]),
        "auroc_model_sure": auroc([(f["model_sure"], f["grade"] == "right") for f in said]),
        "accepted": len(accepted),
        # counted per document: fields of one document go wrong together, so they are not separate trials
        "silent": silent, "silent_docs": silent_docs, "silent_bound": upper_bound(len(silent_docs), len(accepted)),
        "caught": [r for r in flagged_clean if wrong_in(r)],            # the flag did its job
        "false_flags": [r for r in flagged_clean if not wrong_in(r)],   # every field was right: pure cost
        "clean": len(clean),
        "missed_flags": [r for r in needs if not r["needs_review"]], "needs": len(needs),
        "risk_coverage": risk_coverage(rows),
    }


def risk_coverage(rows) -> list[dict]:
    """if we only kept fields at or above each confidence level: how many stay, how many of those are wrong."""
    out = []
    for level in sorted({f["confidence"] for _, _, f in rows}, reverse=True):
        kept = [f for _, _, f in rows if f["confidence"] >= level]
        errors = sum(f["grade"] != "right" for f in kept)
        out.append({"at_least": level, "kept": len(kept), "share": len(kept) / len(rows), "errors": errors})
    return out


# ---- report ------------------------------------------------------------------------


def pct(x: float | None, digits: int = 1) -> str:
    return "n/a" if x is None else f"{100 * x:.{digits}f}%"


def span(ci) -> str:
    return "" if ci is None else f" (95% interval {pct(ci[0])} to {pct(ci[1])})"


def show(v) -> str:
    return "null" if v is None else str(v).replace("|", "/")[:70]


def section(title: str, records: list[dict]) -> list[str]:
    if not records:
        return []
    s = summarise(records)
    L = [f"### {title}", ""]
    L.append(f"{s['documents']} documents, {s['fields']} scored fields. "
             f"Field accuracy {pct(s['accuracy'])}{span(s['accuracy_ci'])}.")
    if s["crashed"]:
        L.append(f"Crashed on: {', '.join(s['crashed'])}.")
    L += ["", "| field | right | wrong value | made up | missed |", "|---|---|---|---|---|"]
    for name, c in s["by_field"].items():
        n = sum(c.values())
        L.append(f"| {name} | {c['right']}/{n} | {c['wrong']} | {c['made_up']} | {c['missed']} |")
    L += ["", "Does the confidence mean something? Each row is one kind of evidence; `stated` is the number the output carries.", "",
          "| tier | fields | right | measured | 95% interval | stated |", "|---|---|---|---|---|---|"]
    for tier, t in s["by_tier"].items():
        if t["n"]:
            L.append(f"| {tier} | {t['n']} | {t['right']} | {pct(t['right'] / t['n'])} | "
                     f"{pct(t['wilson'][0])} to {pct(t['wilson'][1])} | {conf(t['stated'])} |")
    L += ["", f"- Mean gap between stated and measured, weighted by fields: {pct(s['calibration_gap'])}.",
          f"- Ranking: AUROC of our confidence {fmt(s['auroc_confidence'])} over all {s['fields']} fields, {s['wrong']} of them wrong "
          f"(0.5 is a coin, 1.0 is perfect)."
          + (f" On the {s['said']} fields where the model gave its own `sure`, {s['said_wrong']} of them wrong: "
             f"ours {fmt(s['auroc_confidence_same'])}, the model's {fmt(s['auroc_model_sure'])}." if s["said"] else "")]
    L += ["", "| keep fields with confidence at least | fields kept | of those wrong |", "|---|---|---|"]
    for r in s["risk_coverage"]:
        L.append(f"| {conf(r['at_least'])} | {r['kept']} ({pct(r['share'], 0)}) | {r['errors']} |")
    L += ["", f"Review decision: {s['accepted']} of {s['documents']} documents went through without review."]
    bound = "" if s["silent_bound"] is None else (f" With this sample, the share of accepted documents that carry one could be as high as "
                                                  f"{pct(s['silent_bound'])} (95% upper limit).")
    L.append(f"- Silent errors (a wrong field in a document that was not flagged): {len(s['silent'])} fields, in {len(s['silent_docs'])} "
             f"of {s['accepted']} accepted documents.{bound}")
    for doc_id, name, f in s["silent"]:
        L.append(f"  - {doc_id} {name}: got `{show(f['value'])}`, label `{show(f['label'])}` (tier {f['tier']}, {f['grade']})")
    L.append(f"- Documents flagged with a wrong or missing field, so the flag did its job: {len(s['caught'])}.")
    L.append(f"- False flags (every field right, flagged anyway): {len(s['false_flags'])} of {s['clean']} clean documents.")
    for r in s["false_flags"]:
        L.append(f"  - {r['id']}: {'; '.join(r['reasons'][:3])}")
    L.append(f"- Missed flags (labelled as needing a person, not flagged): {len(s['missed_flags'])} of {s['needs']}.")
    for r in s["missed_flags"]:
        L.append(f"  - {r['id']}: traits {', '.join(r.get('traits') or []) or '-'}")
    return L + [""]


def fmt(x: float | None) -> str:
    return "n/a" if x is None else f"{x:.3f}"


def conf(x: float) -> str:
    """a confidence as the output carries it: 0.97, 0.997."""
    s = f"{x:.3f}"
    return s[:-1] if s.endswith("0") else s


def spent(records: list[dict]) -> str:
    """requests, tokens and time. a run served from the response cache has nothing to say about the last two."""
    usage = Counter()
    for r in records:
        usage.update(r.get("usage") or {})
    asked = usage["calls"] + usage["cached"]
    if not asked:
        return "No model requests."
    if usage["cached"] == asked:
        return f"{asked} model requests, all answered from the response cache of an earlier run: no token count or timing for this one."
    return (f"{asked} model requests" + (f" ({usage['cached']} answered from the response cache)" if usage["cached"] else "")
            + f", {usage['prompt_tokens']:,} tokens in, {usage['completion_tokens']:,} out, "
              f"{sum(r.get('seconds', 0) for r in records) / max(len(records), 1):.0f} s per document on average.")


def write_report() -> str:
    runs = [json.loads(p.read_text()) for p in sorted(RESULTS.glob("*.json"))]
    L = ["# Evaluation", "",
         "Written by `eval/evaluate.py` from the files in `eval/results/`. Nothing here is typed by hand.", ""]
    if not runs:
        L.append("No results yet. Run `make eval` with LLM_API_KEY set.")
    for run in runs:
        records = run["records"]
        checked = [r for r in records if r.get("checked")]
        unchecked = [r for r in records if not r.get("checked")]
        L += [f"## {run['model'] or 'no model (regex rules only)'}", "",
              f"Run on {run['date']}. " + (f"Output mode `{run['output_mode']}`. " if run.get("output_mode") else "") + spent(records)
              + (f" At most {run['max_pages']} pages read per file." if run.get("max_pages") else ""),
              f"Confidence table: {run['calibration'].get('fitted_on') or 'not fitted, starting values'}"
              + (f", fitted with {run['calibration']['model']}." if run["calibration"].get("model") else "."), ""]
        by_source = Counter(r["source"] for r in records)
        L.append("Documents: " + ", ".join(f"{n} {s}" for s, n in sorted(by_source.items()))
                 + f". Labels checked by a person or generated together with the document: {len(checked)}; "
                 f"not yet checked: {len(unchecked)}.")
        L.append("")
        for split, title in (("test", "Held-out documents (kept out of the fit of the confidence table)"),
                             ("dev", "Development documents (the confidence table is fitted here)")):
            L += section(title, [r for r in checked if r["split"] == split])
        held_out = sorted({r["source"] for r in checked if r["split"] == "test"})
        for source in held_out if len(held_out) > 1 else []:
            L += section(f"Held-out, {source} only", [r for r in checked if r["source"] == source and r["split"] == "test"])
        if unchecked:
            L += section("Documents whose labels nobody has checked yet (not counted above)", unchecked)
    text = "\n".join(L).rstrip() + "\n"
    REPORT.write_text(text)
    return text


# ---- plan --------------------------------------------------------------------------


def plan(docs: list[dict], price_in: float, price_out: float) -> None:
    calls = tokens_in = tokens_out = 0
    for d in docs:
        doc = reader.load(str(ROOT / d["file"]))
        pages = len(doc.picked())
        text = len(doc.text) // 4
        if doc.kind == "text":
            readings, transcribed = 1, 0
        else:  # text layer if any + page images + (often) a transcription that is read again
            readings, transcribed = (1 if text else 0) + 2, pages
        calls += readings + (1 if transcribed else 0)
        tokens_in += readings * 1700 + text * 2 + pages * 1500 * (2 if transcribed else 1)
        tokens_out += readings * 700 + transcribed * 600
    cost = tokens_in / 1e6 * price_in + tokens_out / 1e6 * price_out
    print(f"{len(docs)} documents, about {calls} requests, about {tokens_in:,} tokens in and {tokens_out:,} out")
    print(f"about ${cost:.2f} at ${price_in}/M in and ${price_out}/M out (rough: image tokens vary a lot between providers)")
    print("nothing was called")


# ---- main --------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--fit", action="store_true", help="refit calibration.json on the dev split before scoring")
    ap.add_argument("--plan", action="store_true", help="estimate requests and cost, call nothing")
    ap.add_argument("--report", action="store_true", help="rebuild eval/REPORT.md from saved results")
    ap.add_argument("--price-in", type=float, default=0.10, help="USD per million input tokens, for --plan")
    ap.add_argument("--price-out", type=float, default=0.50, help="USD per million output tokens, for --plan")
    args = ap.parse_args(argv)
    if args.report:
        write_report()
        print(f"wrote {REPORT.relative_to(ROOT)}", file=sys.stderr)
        return 0
    client = make_client()
    docs, missing = load_labels()
    if missing:
        print(f"{missing} labelled documents are not on disk (make samples fetches the public ones)", file=sys.stderr)
    if args.plan:
        plan(docs, args.price_in, args.price_out)
        return 0
    if client is None:
        print("no LLM_API_KEY: scoring the regex rules on their own", file=sys.stderr)

    tab = confidence.starting() if args.fit else None  # None: the table fitted with this model, if there is one
    records = run_all(docs, client, tab)
    if args.fit:
        dev = [r for r in records if r["split"] == "dev" and r.get("checked")]
        tab = fit(dev, client.model if client else None)
        confidence.TABLE.write_text(json.dumps(tab, indent=2) + "\n")
        print(f"fitted on {len(dev)} dev documents -> {confidence.TABLE.relative_to(ROOT)}", file=sys.stderr)
        first, records = records, run_all(docs, client, tab, quiet=True)  # same requests, served from the cache
        for a, b in zip(first, records):  # what the documents cost was measured on the first pass
            b.update({k: a[k] for k in ("seconds", "usage") if k in a})

    tab = tab or confidence.table_for(client.model if client else None)[0]
    name = slug(client.model) if client else "rules-only"
    RESULTS.mkdir(parents=True, exist_ok=True)
    run = {"model": client.model if client else None, "output_mode": client.describe()["output_mode"] if client else None,
           "date": dt.date.today().isoformat(), "max_pages": reader.max_pages(),
           "calibration": {k: v for k, v in tab.items() if k != "provisional"},
           "records": records}
    (RESULTS / f"{name}.json").write_text(json.dumps(run, indent=1, ensure_ascii=False) + "\n")
    write_report()
    test = [r for r in records if r["split"] == "test" and r.get("checked")]
    s = summarise(test)
    print(f"held-out: {s['documents']} documents, field accuracy {pct(s['accuracy'])}, "
          f"{len(s['silent'])} silent errors, {len(s['false_flags'])} false flags. report: {REPORT.relative_to(ROOT)}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
