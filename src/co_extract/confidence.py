"""tier -> number, and the review decision.

the numbers are not picked by hand: `eval/evaluate.py --fit` counts how often each tier was
right on labelled documents and writes calibration.json, one table per model. a model that has
none yet gets the priors below, and the output says so.
"""

from __future__ import annotations

import json
from pathlib import Path

TIERS = ("A", "B", "C", "D", "N1", "N2")
# rough starting points, replaced by measured values. N1/N2 are for nulls: clean and doubtful
PRIOR = {"A": 0.97, "B": 0.90, "C": 0.70, "D": 0.35, "N1": 0.93, "N2": 0.50}
REVIEW_THRESHOLD = 0.85
ALWAYS_REVIEW = ("D", "N2")  # a disagreement or a dropped value goes to a person whatever the table says
PRIOR_WEIGHT = 10            # the starting point counts as this many fields
TABLE = Path(__file__).with_name("calibration.json")  # model name -> the table fitted with it
NO_MODEL = "no model"        # the name the regex rules go by when they run on their own


def fitted(right: int, seen: int, prior: float) -> float:
    """measured accuracy, held near the starting point while there are few fields behind it.
    3 right out of 3 does not lift a weak tier over the review threshold; 30 out of 30 does."""
    return round((right + PRIOR_WEIGHT * prior) / (seen + PRIOR_WEIGHT), 3)


def starting() -> dict:
    return {"provisional": True, "threshold": REVIEW_THRESHOLD, "tiers": {t: {"confidence": p} for t, p in PRIOR.items()}}


def tables() -> dict:
    """every fitted table, under the name of the model it was fitted with."""
    return json.loads(TABLE.read_text()) if TABLE.is_file() else {}


def keep(tab: dict) -> None:
    """store a fitted table next to the ones other models have."""
    known = {**tables(), tab["model"] or NO_MODEL: tab}
    TABLE.write_text(json.dumps(dict(sorted(known.items())), indent=2) + "\n")


def table_for(model: str | None, tab: dict | None = None) -> tuple[dict, str | None]:
    """-> (the table to print with, a note). what was measured on one reader says nothing about
    another: a model with no table of its own gets the starting values and the run says so.
    `tab` stands in for what is on file. one that names no model is used as it is."""
    if tab is not None and "model" not in tab:
        return tab, None
    known = tables() if tab is None else {tab["model"] or NO_MODEL: tab}
    if (model or NO_MODEL) in known:
        return known[model or NO_MODEL], None
    if not known:
        return starting(), None
    return starting(), (f"no confidence table for {model or 'a run with no model'} yet (fitted so far: {', '.join(known)}); "
                        "this run prints the starting values. `make fit` fits one")


def score(tier: str, tab: dict) -> float:
    return float(tab["tiers"][tier]["confidence"])


def review(fields: dict, failed: list, problems: list[str], tab: dict) -> list[str]:
    """-> the reasons this document needs a person. empty list: it does not."""
    threshold = tab.get("threshold", REVIEW_THRESHOLD)
    reasons = list(problems)
    reasons += [f"{c.name}: {c.detail}" for c in failed]
    for name, f in fields.items():
        conf = score(f.tier, tab)
        if conf < threshold or f.tier in ALWAYS_REVIEW:
            what = "null is doubtful" if f.value is None else "low confidence"
            why = f" ({f.notes[0]})" if f.notes else ""
            reasons.append(f"{name}: {what}, {conf:.2f}{why}")
    return reasons
