"""Grade a ReviewResult against human-confirmed labels."""
from review.types import ITEMS


def _verdict(value):
    if hasattr(value, "verdict"):
        return value.verdict
    if isinstance(value, dict):
        return value.get("verdict", "unsure")
    return "unsure"


def grade(result, labels, items=ITEMS):
    """Return per-item correctness and summary counts for one reviewed site.

    items defaults to the store review items; another problem passes its own item IDs.

    An unsure checker answer is never correct. Missing or malformed labels are
    also not correct; the grader does not guess.
    """
    site_labels = labels.get(result.site_id, {}) if isinstance(labels, dict) else {}
    correct = {}
    n_unsure = 0
    for item in items:
        verdict = _verdict(result.items.get(item, {}))
        if verdict == "unsure":
            n_unsure += 1
        if site_labels.get(item) == "excluded":  # a human set it aside as too ambiguous
            continue
        correct[item] = verdict in ("pass", "fail") and site_labels.get(item) == verdict
    n_correct = sum(1 for value in correct.values() if value)
    return {
        "correct": correct,
        "n_correct": n_correct,
        "n_labeled": len(correct),
        "n_unsure": n_unsure,
        "all_correct": n_correct == len(correct),
    }
