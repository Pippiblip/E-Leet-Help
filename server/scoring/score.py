from __future__ import annotations

from decimal import Decimal, ROUND_HALF_DOWN
from typing import Any


DIMENSIONS = ("quality", "readability", "concept")


def _points(finding: dict[str, Any]) -> Decimal:
    severity = int(finding["sev"])
    return Decimal(severity) / 2 if finding.get("v") == "partial" else Decimal(severity)


def _round_half_down(value: Decimal) -> int:
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_DOWN))


def score_dimension(
    dimension: str,
    findings: list[dict[str, Any]],
    strengths: list[dict[str, Any]],
    concept_band: int | None = None,
) -> dict[str, Any]:
    if dimension not in DIMENSIONS:
        raise ValueError(f"Unknown score dimension: {dimension}")

    confirmed = [item for item in findings if item.get("v") in {"fail", "partial"}]
    verified_strengths = [item for item in strengths if item.get("v") == "yes"]
    severe_points = sum(
        (_points(item) for item in confirmed if int(item["sev"]) >= 2),
        Decimal(0),
    )
    minor_points = sum(
        (_points(item) for item in confirmed if int(item["sev"]) == 1),
        Decimal(0),
    )
    deductions = severe_points + min(Decimal(3), minor_points)
    base = 10 if len(verified_strengths) >= 2 else 8
    raw = Decimal(base) - deductions
    caps = [Decimal(10)]
    if any(int(item["sev"]) >= 2 for item in confirmed):
        caps.append(Decimal(8))
    if any(int(item["sev"]) == 3 and item.get("v") == "fail" for item in confirmed):
        caps.append(Decimal(6))
    if dimension == "concept" and concept_band is not None:
        if concept_band not in {3, 5, 8, 10}:
            raise ValueError("Concept band must be one of 3, 5, 8, or 10.")
        caps.append(Decimal(concept_band))
    capped = min(raw, *caps)
    rounded = _round_half_down(capped)
    value = max(2, min(10, rounded))
    adjustments = []
    if minor_points > 3:
        adjustments.append({"name": "minor_finding_cap", "effect": minor_points - 3})
    if capped < raw:
        adjustments.append({"name": "score_cap", "effect": capped - raw})
    if Decimal(rounded) != capped:
        adjustments.append({"name": "rounding", "effect": Decimal(rounded) - capped})
    if value != rounded:
        adjustments.append({"name": "score_floor", "effect": value - rounded})

    ledger = [
        {
            "check": item["id"],
            "sev": int(item["sev"]),
            "points": float(_points(item)),
            "lines": item.get("lines", []),
            "why": item.get("why", ""),
            "fix": item.get("fix", ""),
            "quote": item.get("quote"),
        }
        for item in confirmed
    ]
    return {
        "value": value,
        "base": base,
        "ledger": ledger,
        "strengths": verified_strengths,
        "adjustments": [
            {"name": item["name"], "effect": float(item["effect"])}
            for item in adjustments
        ],
        "confidence": "high",
    }


def score_all(
    findings: list[dict[str, Any]],
    strengths: list[dict[str, Any]],
    concept_band: int,
) -> dict[str, dict[str, Any]]:
    result = {}
    for dimension in DIMENSIONS:
        result[dimension] = score_dimension(
            dimension,
            [item for item in findings if item["dim"] == dimension],
            [item for item in strengths if item["dim"] == dimension],
            concept_band if dimension == "concept" else None,
        )
    return result
