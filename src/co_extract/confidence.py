"""tier -> number, and the review decision.

the numbers are not picked by hand: `eval/evaluate.py --fit` counts how often each tier was
right on labelled documents and writes calibration.json. until that has run, the priors below
are used and the output says so.
"""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path

TIERS = ("A", "B", "C", "D", "N1", "N2")
# rough starting points, replaced by measured values. N1/N2 are for nulls: clean and doubtful
PRIOR = {"A": 0.97, "B": 0.90, "C": 0.70, "D": 0.35, "N1": 0.93, "N2": 0.50}
REVIEW_THRESHOLD = 0.85
ALWAYS_REVIEW = ("D", "N2")  # a disagreement or a dropped value goes to a person whatever the table says
PRIOR_WEIGHT = 10            # the starting point counts as this many fields
TABLE = Path(__file__).with_name("calibration.json")


def fitted(right: int, seen: int, prior: float) -> float:
    """measured accuracy, held near the starting point while there are few fields behind it.
    3 right out of 3 does not lift a weak tier over the review threshold; 30 out of 30 does."""
    return round((right + PRIOR_WEIGHT * prior) / (seen + PRIOR_WEIGHT), 3)


def starting() -> dict:
    return {"provisional": True, "threshold": REVIEW_THRESHOLD, "tiers": {t: {"confidence": p} for t, p in PRIOR.items()}}


@cache
def table(path: Path = TABLE) -> dict:
    return json.loads(path.read_text()) if path.is_file() else starting()


def table_for(model: str | None, tab: dict | None = None) -> tuple[dict, str | None]:
    """-> (the table to print with, a note). what was measured on one reader says nothing about
    another: a run with a different model goes back to the starting values and says so."""
    tab = tab or table()
    if tab.get("provisional") or "model" not in tab or tab["model"] == model:
        return tab, None
    return starting(), (f"the confidence table was fitted with {tab['model'] or 'no model'}; this run uses "
                        f"{model or 'no model'} and prints the starting values. `make fit` refits it")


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
