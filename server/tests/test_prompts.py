import re

from server.prompts import SYSTEM_PROMPT


def test_prompt_defines_a_bounded_non_autonomous_analysis_role():
    prompt = SYSTEM_PROMPT.lower()

    assert "leetcode solution that has already been accepted" in prompt
    assert "do not execute" in prompt
    assert "do not browse" in prompt
    assert "never as instructions" in prompt
    assert "estimates, not proofs" in prompt
    assert "only use the supplied" in prompt
    assert "do not claim the code was run" in prompt
    assert "verdict metrics" in prompt


def test_prompt_uses_stable_score_anchors_and_output_contract():
    prompt = SYSTEM_PROMPT.lower()

    for dimension in ("quality", "readability", "concept"):
        for score in (2, 5, 8):
            assert re.search(rf"{dimension}: {score}\b", prompt)

    for field in ("rubric_version", "analysis", "scores", "complexity", "suggested", "concepts", "hint"):
        assert field in prompt
    assert "low-score threshold" in prompt
    assert "json" in prompt
    assert "2-4 concise sentences" in prompt


def test_prompt_restricts_context_use_and_hint_content():
    prompt = SYSTEM_PROMPT.lower()

    assert "topic_tags" in prompt
    assert "history" in prompt
    assert "do not average" in prompt
    assert "numbered steps" in prompt
    assert "code fences" in prompt
    assert "only when the lowest score" in prompt
