from __future__ import annotations

import hashlib
from typing import Any

from flask import current_app

from ..schema import AnalyzeRequest
from .ladder import PATTERN_TAGS
from .rubric import PROMPT_VERSION, RUBRIC_VERSION
from .score import score_all
from .verify import line_hash, sanitize_free_text


_TIER_BANDS = {"optimal": 10, "tradeoff": 8, "slower": 5, "brute": 3}
_COMPLEXITY_RANK = {
    "O(1)": 0,
    "O(log n)": 1,
    "O(n)": 2,
    "O(n log n)": 3,
    "O(n^2)": 4,
    "O(n^3)": 5,
    "O(2^n)": 6,
    "O(n!)": 7,
    "other": 8,
}


def compose(
    request: AnalyzeRequest,
    verified: dict[str, Any],
    judgment: dict[str, Any],
    ladder: dict[str, Any],
    ladder_version: str,
    *,
    keep_code: bool,
    call_confidence: str,
    judge_calls: int,
    complexity_escalated: bool,
) -> dict[str, Any]:
    concepts = _concepts(judgment["concepts"])
    best_rung = max(ladder["rungs"], key=lambda rung: (_TIER_BANDS[rung["tier"]], -_COMPLEXITY_RANK[rung["time"]]))
    selected_rung = verified["rung"]
    band = _TIER_BANDS[selected_rung["tier"]] if selected_rung else _none_rung_band(verified["time"], best_rung["time"])
    findings = verified["findings"]
    strengths = verified["strengths"]
    score_data = score_all(findings, strengths, band)
    overall_score = min(score["value"] for score in score_data.values())
    low_score = overall_score <= current_app.config["LOW_SCORE_THRESHOLD"]
    confidence = _confidence(
        verified,
        ladder,
        call_confidence,
    )

    for dimension, result in score_data.items():
        result["confidence"] = confidence
        result["strengths"] = [
            {
                "check": item["id"],
                "lines": item["lines"],
                "quote": item["quote"] if keep_code else None,
                "why": item["why"],
            }
            for item in result["strengths"]
        ]
        result["evidence"] = [
            {
                "check": item["check"],
                "lines": item["lines"],
                "line_hashes": [line_hash(request.code, line) for line in item["lines"]],
                "quote": item["quote"] if keep_code else None,
            }
            for item in result["ledger"]
        ]
        result["reason"] = _reason(result, dimension, selected_rung, verified)

    recommendations = []
    seen_fixes = set()
    all_findings = sorted(findings, key=lambda item: (-float(item.get("points", item["sev"])), item["id"]))
    for finding in all_findings:
        fix = finding["fix"].strip()
        if fix and fix not in seen_fixes:
            recommendations.append(fix[:120])
            seen_fixes.add(fix)
        if len(recommendations) == 2:
            break
    hints = {
        key: sanitize_free_text(value) if low_score else None
        for key, value in judgment["hints"].items()
    }
    hint = " ".join(value for value in hints.values() if value) or None
    if hint is not None:
        hint = hint[:300]

    selected = best_rung
    analysis = (
        f"Estimated time is {verified['time']} and auxiliary space is {verified['space']}. "
        f"The strongest ladder approach is {best_rung['name']}."
    )
    response = {
        "rubric_version": RUBRIC_VERSION,
        "prompt_version": PROMPT_VERSION,
        "model": current_app.config["LLM_MODEL"],
        "ladder_version": ladder_version,
        "analysis": analysis[:1200],
        "scores": score_data,
        "complexity": {
            "time": verified["time"],
            "space": verified["space"],
            "label": verified["complexity_label"],
            "rung": verified["rung_id"],
            "confidence": confidence,
        },
        "suggested": {
            "approach": selected["name"],
            "time": selected["time"],
            "space": selected["space"],
        },
        "concepts": concepts,
        "recommendations": recommendations,
        "hints": hints,
        "hint": hint,
        "deltas": _deltas(request, score_data, ladder_version),
        "validation": {
            "dropped_findings": verified["dropped_findings"],
            "finding_candidates": verified["finding_candidates"],
            "judge_calls": judge_calls,
            "complexity_escalated": complexity_escalated,
        },
    }
    return response


def _concepts(concepts: list[dict[str, Any]]) -> list[dict[str, str]]:
    result = []
    for concept in concepts:
        if concept["patternTag"] not in PATTERN_TAGS:
            continue
        result.append({
            "name": concept["name"][:100],
            "why": concept["why"][:100],
            "patternTag": concept["patternTag"],
        })
    if not result:
        return [{"name": "Problem-solving", "why": "The solution follows a direct approach.", "patternTag": "other"}]
    return result[:3]


def _none_rung_band(time_value: str, best_time: str) -> int:
    difference = _COMPLEXITY_RANK.get(time_value, 8) - _COMPLEXITY_RANK.get(best_time, 8)
    if difference <= 0:
        return 8
    if difference == 1:
        return 5
    return 3


def _confidence(verified: dict[str, Any], ladder: dict[str, Any], call_confidence: str) -> str:
    if call_confidence == "disputed" or verified["complexity_label"] == "disputed":
        return "disputed"
    if verified["dropped"] >= 2 or call_confidence == "low":
        return "low"
    if (
        ladder["confidence"] == "low"
        or verified["rung"] is None
        or not verified.get("static_supported", True)
        or not current_app.config.get("SCORING_GATES_PASSED", False)
    ):
        return "provisional"
    return "high"


def _reason(result: dict[str, Any], dimension: str, rung: dict[str, Any] | None, verified: dict[str, Any]) -> str:
    raw_before_caps = result["base"] - sum(item["points"] for item in result["ledger"])
    if dimension == "concept" and rung is not None and raw_before_caps > _TIER_BANDS[rung["tier"]]:
        return f"{rung['name']} · {verified['time']} time, {verified['space']} space"[:140]
    if result["ledger"]:
        largest = max(result["ledger"], key=lambda item: item["points"])
        extra = len(result["ledger"]) - 1
        suffix = f" (+{extra} more)" if extra else ""
        return (largest["why"] + suffix)[:140]
    if result["strengths"]:
        return result["strengths"][0]["why"][:140]
    return ""


def _deltas(
    request: AnalyzeRequest,
    scores: dict[str, dict[str, Any]],
    ladder_version: str,
) -> dict[str, str]:
    previous = next(
        (
            item for item in reversed(request.history)
            if item.rubric_version == RUBRIC_VERSION
            and item.prompt_version == PROMPT_VERSION
            and item.model == current_app.config["LLM_MODEL"]
            and item.ladder_version is not None
        ),
        None,
    )
    if previous is None:
        return {}
    deltas = {}
    for dimension, current in scores.items():
        if dimension == "concept" and previous.ladder_version != ladder_version:
            continue
        old_score = previous.scores.get(dimension)
        if old_score is None:
            continue
        before = previous.dimensions.get(dimension, {})
        old_checks = {
            item.get("check"): item
            for item in before.get("ledger", []) + before.get("strengths", [])
            if isinstance(item, dict) and isinstance(item.get("check"), str)
        }
        old_evidence = {
            item.get("check"): item
            for item in before.get("evidence", [])
            if isinstance(item, dict) and isinstance(item.get("check"), str)
        }
        new_checks = {
            item["check"]: item
            for item in current["ledger"] + current["strengths"]
        }
        new_evidence = {item["check"]: item for item in current["evidence"]}
        changed = []
        noisy = []
        for check in set(old_checks) ^ set(new_checks):
            older = old_checks.get(check)
            newer = new_checks.get(check)
            previous_citation = old_evidence.get(check)
            current_citation = new_evidence.get(check)
            if _unchanged_citation(
                request.code,
                previous_citation,
                current_citation,
                old_evidence.values(),
            ):
                noisy.append(check)
            else:
                changed.append(check)
        if changed:
            delta = current["value"] - old_score
            sign = "+" if delta > 0 else ""
            deltas[dimension] = f"{sign}{delta}; checks changed: {', '.join(sorted(changed))}"[:120]
        else:
            if noisy:
                current_app.logger.info(
                    "Scoring delta noise slug=%s dimension=%s checks=%s",
                    request.slug,
                    dimension,
                    ",".join(sorted(noisy)),
                )
            deltas[dimension] = "no change"
    return deltas


def _unchanged_citation(
    code: str,
    previous: dict[str, Any] | None,
    current: dict[str, Any] | None,
    prior_evidence: Any,
) -> bool:
    if previous and current:
        return (
            previous.get("lines") == current.get("lines")
            and previous.get("line_hashes") == current.get("line_hashes")
        )
    citation = previous or current
    if citation is None:
        return False
    prior_hashes = {
        line: line_hash
        for item in prior_evidence
        for line, line_hash in zip(item.get("lines", []), item.get("line_hashes", []))
    }
    current_lines = code.splitlines()
    cited_lines = citation.get("lines", [])
    if not cited_lines or any(line not in prior_hashes for line in cited_lines):
        return False
    try:
        return all(
            hashlib.sha256(
                " ".join(current_lines[line - 1].split()).encode("utf-8")
            ).hexdigest() == prior_hashes[line]
            for line in cited_lines
        )
    except IndexError:
        return False
