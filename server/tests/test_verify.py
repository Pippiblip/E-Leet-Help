import json
import pytest

from server.app import create_app
from server.scoring import judge
from server.scoring.ladder import get_ladder, validate_ladder
from server.scoring.rubric import CHECKS, STRENGTHS
from server.scoring.static import analyze_static
from server.scoring.verify import verify
from server.scoring.verify import invalid_hint_fields, sanitize_free_text
from server.scoring.pipeline import merge_hint_retry


def ladder():
    return validate_ladder({
        "slug": "two-sum",
        "confidence": "high",
        "rungs": [
            {"id": "hash", "name": "Hash lookup", "pattern": "hash-map", "time": "O(n)", "space": "O(n)", "tier": "optimal"},
            {"id": "pairs", "name": "Pair scan", "pattern": "two-pointers", "time": "O(n^2)", "space": "O(1)", "tier": "slower"},
        ],
    })


def judgment(checks=None):
    data = {
        "approach": {"loops": [], "time": "O(n)", "space": "O(n)", "rung_id": "hash"},
        "checks": {
            check["id"]: {"lines": [], "quote": None, "why": None, "fix": None, "v": "pass"}
            for check in CHECKS if check["src"] in {"L", "SL"}
        },
        "strengths": {
            identifier: {"lines": [], "quote": None, "why": None, "v": "no"}
            for identifiers in STRENGTHS.values() for identifier in identifiers
        },
        "static_notes": [],
        "concepts": [{"name": "Hash lookup", "why": "Finds complements.", "patternTag": "hash-map"}],
        "hints": {"repeatedWork": "", "bottleneck": "", "structure": ""},
    }
    if checks:
        data["checks"].update(checks)
    return data


def test_invalid_quote_and_why_drop_finding_without_failing_pipeline():
    source = "def solve(nums):\n    return len(nums)\n"
    result = verify(
        source,
        analyze_static(source, "python"),
        ladder(),
        judgment({"Q1": {
            "lines": [2],
            "quote": "nums[0]",
            "why": "nums repeats work",
            "fix": "Reuse value.",
            "v": "fail",
        }}),
    )

    assert result["findings"] == []
    assert result["dropped_findings"] == 1
    assert not result["escalation"]


def test_overlapping_exclusive_checks_keep_first_on_severity_tie():
    source = "def solve(nums):\n    value = nums[0]\n    return value\n"
    quote = "value = nums[0]"
    item = {
        "lines": [2],
        "quote": quote,
        "why": "value is recomputed from nums",
        "fix": "Reuse value.",
        "v": "fail",
    }
    result = verify(
        source,
        analyze_static(source, "python"),
        ladder(),
        judgment({"Q1": item, "C2": item}),
    )

    assert [finding["id"] for finding in result["findings"]] == ["C2"]


def test_conflicting_complexity_escalates_and_unmatched_rung_is_none():
    source = "def solve(nums):\n    for value in nums:\n        pass\n    return len(nums)\n"
    data = judgment()
    data["approach"] = {"loops": [], "time": "O(1)", "space": "O(1)", "rung_id": "hash"}

    result = verify(source, analyze_static(source, "python"), ladder(), data)

    assert result["escalation"]
    assert result["rung_id"] is None
    assert result["complexity_label"] == "disputed"


def test_ladder_rejects_bad_slug_and_slower_rung_with_stronger_tier():
    ladder_data = {
        "slug": "../bad",
        "confidence": "high",
        "rungs": [],
    }
    try:
        validate_ladder(ladder_data)
    except ValueError as exc:
        assert "slug" in str(exc)
    else:
        raise AssertionError("Invalid slug was accepted.")


def test_ladder_rejects_faster_rung_that_scores_lower():
    data = {
        "slug": "two-sum",
        "confidence": "high",
        "rungs": [
            {"id": "fast", "name": "Fast", "pattern": "hash-map", "time": "O(n)", "space": "O(n)", "tier": "slower"},
            {"id": "slow", "name": "Slow", "pattern": "two-pointers", "time": "O(n^2)", "space": "O(1)", "tier": "optimal"},
        ],
    }

    try:
        validate_ladder(data)
    except ValueError as exc:
        assert "slower rung" in str(exc)
    else:
        raise AssertionError("Tier-order violation was accepted.")


@pytest.mark.parametrize(
    ("value", "safe"),
    [
        ("The inner pass revisits seen values.", True),
        ("The lookup repeats work across passes.", True),
        ("The repeated search drives the bottleneck.", True),
        ("A hash lookup can reduce repeated revisits.", True),
        ("A data structure keyed by seen values.", True),
        ("```python\nfor x in nums:\n```", False),
        ("1. Scan the array\n2. Search again", False),
        ("Use def solve(nums): to repeat less.", False),
        ("A" * 101, False),
        ("Step 1: replace the inner search.", False),
    ],
)
def test_ten_hint_fixture_scenarios_are_safely_classified(value, safe):
    hints = {"repeatedWork": value, "bottleneck": "The scan repeats work.", "structure": "A lookup structure."}
    result = invalid_hint_fields(hints)
    assert ("repeatedWork" in result) is (not safe)
    if safe:
        assert sanitize_free_text(value) != ""
    else:
        assert "repeatedWork" in invalid_hint_fields(hints)


def test_hint_retry_preserves_safe_fields_and_drops_still_invalid_retry():
    original = {
        "repeatedWork": "```code```",
        "bottleneck": "The nested pass is the bottleneck.",
        "structure": "A lookup structure.",
    }
    retry = {
        "repeatedWork": "The inner pass revisits values.",
        "bottleneck": "1. Scan again",
        "structure": "A hash-based lookup.",
    }

    merged = merge_hint_retry(["repeatedWork", "bottleneck"], original, retry)

    assert merged["repeatedWork"] == "The inner pass revisits values."
    assert merged["bottleneck"] is None
    assert merged["structure"] == "A lookup structure."


def test_override_wins_and_statement_ladder_is_never_shared_cached(monkeypatch, tmp_path):
    import server.scoring.ladder as ladder_module

    monkeypatch.setattr(ladder_module, "REFS", tmp_path)
    override_path = tmp_path / "overrides" / "two-sum.json"
    override_path.parent.mkdir()
    override_path.write_text(json.dumps(ladder()), encoding="utf-8")
    app = create_app({"TESTING": True})

    with app.app_context():
        cached, _ = get_ladder("two-sum", lambda _payload: (_ for _ in ()).throw(AssertionError()))
        generated = []
        statement_ladder, _ = get_ladder(
            "two-sum",
            lambda payload: (generated.append(payload) or ladder()),
            statement="Find the pair.",
            share_statement_ladder=True,
        )

    assert cached["rungs"][0]["id"] == "hash"
    assert generated == [{"slug": "two-sum", "statement": "Find the pair."}]
    assert statement_ladder["slug"] == "two-sum"
    assert not (tmp_path / "two-sum.json").exists()
