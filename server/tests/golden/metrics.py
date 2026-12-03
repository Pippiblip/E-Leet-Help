from __future__ import annotations

import math
import statistics
from collections import Counter
from typing import Any


def cohen_kappa(human: list[str], model: list[str]) -> dict[str, Any]:
    if len(human) != len(model) or not human:
        raise ValueError("Kappa inputs must be non-empty and have equal length.")
    fail_count = sum(value in {"partial", "fail"} for value in human)
    if fail_count < 2:
        return {"kappa": None, "unmeasurable": True, "human_fails": fail_count}
    observed = sum(left == right for left, right in zip(human, model)) / len(human)
    human_counts = Counter(human)
    model_counts = Counter(model)
    expected = sum(
        human_counts[label] * model_counts[label]
        for label in set(human_counts) | set(model_counts)
    ) / (len(human) ** 2)
    if expected == 1:
        return {"kappa": None, "unmeasurable": True, "human_fails": fail_count}
    return {
        "kappa": (observed - expected) / (1 - expected),
        "unmeasurable": False,
        "human_fails": fail_count,
    }


def score_mae(rows: list[dict[str, Any]]) -> float:
    errors = [
        abs(float(row["prediction"]["scores"][dimension]["value"]) - float(row["human"]["scores"][dimension]))
        for row in rows
        for dimension in ("quality", "readability", "concept")
    ]
    return sum(errors) / len(errors) if errors else math.inf


def run_stability(rows: list[dict[str, Any]], runs: int) -> dict[str, float]:
    groups: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        groups.setdefault(row["sample_id"], []).append(row)
    score_sds = []
    check_flips = 0
    check_total = 0
    for samples in groups.values():
        if len(samples) != runs:
            continue
        for dimension in ("quality", "readability", "concept"):
            values = [sample["prediction"]["scores"][dimension]["value"] for sample in samples]
            score_sds.append(statistics.pstdev(values))
        checks = set().union(*(sample["predicted_checks"].keys() for sample in samples))
        for check in checks:
            verdicts = [sample["predicted_checks"].get(check, "pass") for sample in samples]
            check_total += 1
            check_flips += int(len(set(verdicts)) > 1)
    return {
        "max_score_sd": max(score_sds, default=math.inf),
        "check_flip_rate": check_flips / check_total if check_total else math.inf,
    }
