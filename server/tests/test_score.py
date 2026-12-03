import pytest

from server.scoring.score import score_dimension


def finding(severity, verdict="fail"):
    return {"id": f"F{severity}", "sev": severity, "v": verdict, "lines": [1], "why": "x", "fix": "y"}


def strengths(count=2):
    return [{"id": f"S{index}", "v": "yes"} for index in range(count)]


@pytest.mark.parametrize(("findings", "strength_count", "band", "expected"), [
    ([], 2, None, 10),
    ([], 1, None, 8),
    ([finding(1)], 2, None, 9),
    ([finding(2)], 2, None, 8),
    ([finding(2), finding(1)], 2, None, 7),
    ([finding(2), finding(2), finding(1)], 2, None, 5),
    ([finding(2), finding(2), finding(3)], 2, None, 3),
    ([finding(3)], 2, None, 6),
    ([finding(2)], 1, None, 6),
    ([], 2, 3, 3),
])
def test_score_unit_cases(findings, strength_count, band, expected):
    result = score_dimension("concept" if band is not None else "quality", findings, strengths(strength_count), band)
    assert result["value"] == expected


def test_partial_is_half_severity_and_only_severity_one_is_capped():
    result = score_dimension("quality", [finding(2, "partial")], strengths())
    assert result["ledger"][0]["points"] == 1
    assert result["value"] == 8


def test_ledger_and_adjustments_reconcile_to_final_value():
    result = score_dimension("quality", [finding(1) for _ in range(5)], strengths())
    adjusted = result["base"] - sum(item["points"] for item in result["ledger"])
    adjusted += sum(item["effect"] for item in result["adjustments"])

    assert adjusted == result["value"]


def test_partial_minor_point_uses_half_down_rounding_and_floor_is_traced():
    rounded = score_dimension("quality", [finding(1, "partial")], strengths())
    floored = score_dimension("quality", [finding(3) for _ in range(4)], [])

    assert rounded["value"] == 9
    assert any(item["name"] == "rounding" for item in rounded["adjustments"])
    assert floored["value"] == 2
    assert any(item["name"] == "score_floor" for item in floored["adjustments"])


def test_unknown_dimension_and_invalid_concept_band_fail_loudly():
    with pytest.raises(ValueError, match="Unknown score dimension"):
        score_dimension("other", [], [])
    with pytest.raises(ValueError, match="Concept band"):
        score_dimension("concept", [], [], 7)
