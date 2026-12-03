from __future__ import annotations

import hashlib
import re
from typing import Any

from .rubric import CHECK_BY_ID, EXCLUSIVE_PAIRS, STRENGTHS


_TOKEN = re.compile(r"[A-Za-z_][A-Za-z_0-9]*")
_CODE_OR_STEP = re.compile(
    r"```|(?:^|\n)\s*\d+[.)]\s|(?:^|\n)\s*step\s+\d+\b|"
    r"(?:==|!=|=>|->|:=|[;{}])|"
    r"\b(?:def\s+\w+\s*\(|class\s+\w+|function\s+\w+\s*\(|"
    r"(?:return|const|let|var)\s+[A-Za-z_(])|"
    r"(?:^|\n)\s*(?:if|for|while)\b",
    re.IGNORECASE,
)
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
_PLATFORM_SIGNATURE = re.compile(
    r"\bclass\s+Solution\b|\b(?:public\s+)?(?:static\s+)?[\w<>[\],*&]+\s+"
    r"(?:twoSum|solve|main|solution)\s*\(",
    re.IGNORECASE,
)


def verify(
    code: str,
    static: Any,
    ladder: dict[str, Any],
    judgment: dict[str, Any],
) -> dict[str, Any]:
    lines = code.splitlines()
    findings: list[dict[str, Any]] = []
    strengths: list[dict[str, Any]] = []
    dropped = 0
    dropped_findings = 0
    finding_candidates = 0

    for identifier, check in CHECK_BY_ID.items():
        if check["src"] == "S":
            continue
        item = judgment["checks"][identifier]
        if item["v"] not in {"fail", "partial"}:
            continue
        finding_candidates += 1
        if not _valid_evidence(item, lines):
            dropped += 1
            dropped_findings += 1
            continue
        findings.append({
            "id": identifier,
            "dim": check["dim"],
            "sev": check["sev"],
            "v": item["v"],
            "lines": item["lines"],
            "quote": item["quote"],
            "why": item["why"],
            "fix": sanitize_free_text(item["fix"]),
            "source": check["src"],
        })

    strength_dimensions = {identifier: dimension for dimension, ids in STRENGTHS.items() for identifier in ids}
    for identifier, dimension in strength_dimensions.items():
        item = judgment["strengths"][identifier]
        if item["v"] != "yes":
            continue
        if not _valid_evidence(item, lines):
            dropped += 1
            continue
        strengths.append({
            "id": identifier,
            "dim": dimension,
            "lines": item["lines"],
            "quote": item["quote"],
            "why": item["why"],
            "v": "yes",
            "source": "L",
        })

    candidates = {hit["id"]: hit for hit in static.hits}
    notes = {note["id"]: note for note in judgment["static_notes"]}
    for identifier, hit in candidates.items():
        if CHECK_BY_ID[identifier]["src"] != "S":
            continue
        check = CHECK_BY_ID[identifier]
        lines_cited = hit["lines"]
        quote = _line_quote(lines, lines_cited)
        why = notes.get(identifier, {}).get("why") or f"Static metric {hit['metric']} triggered {identifier}."
        fix = sanitize_free_text(notes.get(identifier, {}).get("fix") or "") or "Remove or simplify the flagged construct."
        findings.append({
            "id": identifier,
            "dim": check["dim"],
            "sev": hit.get("sev", check["sev"]),
            "v": "fail",
            "lines": lines_cited,
            "quote": quote,
            "why": why,
            "fix": fix,
            "source": "S",
            "metric": hit["metric"],
        })

    findings = _apply_exclusive_pairs(findings)
    ladder_rung = next(
        (rung for rung in ladder["rungs"] if rung["id"] == judgment["approach"]["rung_id"]),
        None,
    )
    time_complexity = judgment["approach"]["time"]
    space_complexity = judgment["approach"]["space"]
    matching = [
        rung for rung in ladder["rungs"]
        if rung["time"] == time_complexity and rung["space"] == space_complexity
    ]
    escalation = (
        _time_violates_bounds(time_complexity, static.time_signal)
        or ladder_rung is None
        or (ladder_rung is not None and (ladder_rung["time"] != time_complexity or ladder_rung["space"] != space_complexity))
        or not matching
    )
    selected_matches = (
        ladder_rung is not None
        and ladder_rung["time"] == time_complexity
        and ladder_rung["space"] == space_complexity
    )
    if not selected_matches or not matching:
        rung_id = None
    else:
        rung_id = ladder_rung["id"]
    complexity_label = (
        "disputed" if escalation
        else "llm_only" if not static.supported or static.parse_error
        or static.time_signal.get("multiple_variables")
        else "agree"
    )
    return {
        "findings": findings,
        "strengths": strengths,
        "dropped": dropped,
        "dropped_findings": dropped_findings,
        "finding_candidates": finding_candidates,
        "escalation": escalation,
        "time": time_complexity,
        "space": space_complexity,
        "rung": ladder_rung if rung_id is not None else None,
        "rung_id": rung_id,
        "complexity_label": complexity_label,
        "static_notes": notes,
        "invalid_hint_fields": invalid_hint_fields(judgment["hints"]),
    }


def _valid_evidence(item: dict[str, Any], source_lines: list[str]) -> bool:
    cited = item["lines"]
    if not cited or any(line > len(source_lines) for line in cited):
        return False
    cited_text = "\n".join(source_lines[line - 1] for line in cited)
    quote = item.get("quote")
    if not quote or _normalize(quote) not in _normalize(cited_text):
        return False
    if not set(_TOKEN.findall(item.get("why") or "")) & set(_TOKEN.findall(cited_text)):
        return False
    if any(_PLATFORM_SIGNATURE.search(source_lines[line - 1]) for line in cited):
        return False
    return True


def _normalize(value: str) -> str:
    return re.sub(r"\s+", "", value)


def _line_quote(lines: list[str], cited: list[int]) -> str | None:
    if not cited or any(number < 1 or number > len(lines) for number in cited):
        return None
    return "\n".join(lines[number - 1] for number in cited)[:120]


def _apply_exclusive_pairs(findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_id = {item["id"]: item for item in findings}
    removed = set()
    for first, second in EXCLUSIVE_PAIRS:
        left, right = by_id.get(first), by_id.get(second)
        if left is None or right is None or not set(left["lines"]) & set(right["lines"]):
            continue
        if int(left["sev"]) >= int(right["sev"]):
            removed.add(second)
        else:
            removed.add(first)
    return [item for item in findings if item["id"] not in removed]


def _time_violates_bounds(value: str, signal: dict[str, Any]) -> bool:
    if signal.get("multiple_variables"):
        return False
    rank = _COMPLEXITY_RANK.get(value, 8)
    lower = signal.get("lb")
    upper = signal.get("ub")
    if lower and rank < _signal_rank(lower):
        return True
    if upper and rank > _signal_rank(upper):
        return True
    depth = signal.get("depth", 0)
    if signal.get("suspect") and depth and rank < _signal_rank(f"n^{depth}"):
        return True
    return False


def _signal_rank(value: str) -> int:
    if value == "n log n":
        return _COMPLEXITY_RANK["O(n log n)"]
    if value == "n":
        return _COMPLEXITY_RANK["O(n)"]
    match = re.fullmatch(r"n\^(\d+)", value)
    if match:
        exponent = int(match.group(1))
        return min(_COMPLEXITY_RANK["O(n^3)"], max(2, exponent + 2))
    return _COMPLEXITY_RANK["other"]


def line_hash(code: str, line_number: int) -> str:
    lines = code.splitlines()
    if not 1 <= line_number <= len(lines):
        raise ValueError("Line number is outside submitted code.")
    normalized = re.sub(r"\s+", " ", lines[line_number - 1]).strip()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def sanitize_free_text(value: str) -> str:
    if _CODE_OR_STEP.search(value):
        return ""
    return value


def invalid_hint_fields(hints: dict[str, Any]) -> list[str]:
    invalid = []
    for key in ("repeatedWork", "bottleneck", "structure"):
        value = hints.get(key)
        if not isinstance(value, str) or len(value) > 100 or sanitize_free_text(value) == "":
            invalid.append(key)
    return invalid
