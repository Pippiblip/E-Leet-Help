import json
import logging
import time
from types import SimpleNamespace

from server import llm
from server.app import create_app
from server.scoring import judge, pipeline, provider
from server.scoring.rubric import CHECKS, STRENGTHS
from server.schema import AnalyzeRequest


def app_with_client(fake_client):
    app = create_app({
        "TESTING": True,
        "LLM_MODEL": "test/model",
        "LLM_MAX_TOKENS": 3000,
        "LLM_TIMEOUT_S": 18,
        "LLM_STRICT_SCHEMA": True,
        "RATE_PER_INSTALL": "20 per hour;60 per day",
        "RATE_PER_IP": "60 per hour",
        "RATELIMIT_STORAGE_URI": "memory://",
    })
    app.extensions["groq_client"] = fake_client
    return app


def provider_response(content):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content), finish_reason="stop")],
        usage=SimpleNamespace(prompt_tokens=250, completion_tokens=80),
    )


def test_provider_uses_strict_schema_adapter_and_low_variance_controls():
    captured = {}
    fake = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(
        create=lambda **kwargs: (captured.update(kwargs) or provider_response('{"ok":true}')),
    )))
    app = app_with_client(fake)

    with app.app_context():
        result = provider.complete_json(
            [{"role": "system", "content": "rules"}, {"role": "user", "content": "payload"}],
            {"type": "object"},
            time.monotonic() + 5,
            strict_schema=True,
        )

    assert json.loads(result["content"]) == {"ok": True}
    assert captured["temperature"] == 0
    assert captured["seed"] == 0
    assert captured["reasoning_effort"] == "low"
    assert captured["max_tokens"] == 3000
    assert captured["response_format"]["json_schema"]["strict"] is True
    assert captured["response_format"]["json_schema"]["schema"] == {"type": "object"}


def test_provider_uses_json_mode_when_strict_schema_is_unavailable():
    captured = {}
    fake = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(
        create=lambda **kwargs: (captured.update(kwargs) or provider_response('{"ok":true}')),
    )))
    app = app_with_client(fake)

    with app.app_context():
        provider.complete_json(
            [{"role": "user", "content": "{}"}],
            {"type": "object"},
            time.monotonic() + 5,
            strict_schema=False,
        )

    assert captured["response_format"] == {"type": "json_object"}


def test_provider_logs_call_metadata_without_prompt_or_response(caplog):
    private_prompt = "PRIVATE_SUBMITTED_SOURCE"
    private_response = "PRIVATE_MODEL_ANALYSIS"
    fake = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(
        create=lambda **_kwargs: provider_response(private_response),
    )))
    app = app_with_client(fake)

    with app.app_context(), caplog.at_level(logging.INFO):
        provider.complete_json(
            [{"role": "user", "content": private_prompt}],
            {"type": "object"},
            time.monotonic() + 5,
            strict_schema=True,
            purpose="solution_judgment",
        )

    events = [
        json.loads(record.getMessage())
        for record in caplog.records
        if record.getMessage().startswith("{")
    ]
    assert {event["event"] for event in events} == {
        "provider.request_started",
        "provider.response_received",
    }
    assert all(event["purpose"] == "solution_judgment" for event in events)
    assert private_prompt not in caplog.text
    assert private_response not in caplog.text


def test_provider_honors_one_retry_after_before_failing_or_succeeding():
    calls = []

    class RateLimitError(Exception):
        status_code = 429
        response = SimpleNamespace(headers={"retry-after": "0"})

    def create(**_kwargs):
        calls.append(True)
        if len(calls) == 1:
            raise RateLimitError()
        return provider_response('{"ok":true}')

    app = app_with_client(SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create))))
    with app.app_context():
        result = provider.complete_json(
            [{"role": "user", "content": "{}"}],
            {"type": "object"},
            time.monotonic() + 5,
            strict_schema=True,
        )

    assert len(calls) == 2
    assert json.loads(result["content"]) == {"ok": True}


def make_judgment():
    return {
        "approach": {"loops": [], "time": "O(n)", "space": "O(1)", "rung_id": "linear"},
        "checks": {
            check["id"]: {"lines": [], "quote": None, "why": None, "fix": None, "v": "pass"}
            for check in CHECKS if check["src"] in {"L", "SL"}
        },
        "strengths": {
            identifier: {"lines": [], "quote": None, "why": None, "v": "no"}
            for identifiers in STRENGTHS.values() for identifier in identifiers
        },
        "static_notes": [],
        "concepts": [{"name": "Array scan", "why": "Visits each input item.", "patternTag": "other"}],
        "hints": {"repeatedWork": "", "bottleneck": "", "structure": ""},
    }


def test_judge_schema_requires_exact_fields_and_all_rubric_keys():
    judgment = make_judgment()
    judge.validate_judgment(judgment)
    judgment["untrusted"] = "extra"

    try:
        judge.validate_judgment(judgment)
    except ValueError as exc:
        assert "Invalid judgment fields" in str(exc)
    else:
        raise AssertionError("Unexpected judgment key was accepted.")


def test_judge_input_excludes_history_verdict_and_rung_tiers():
    ladder = {
        "slug": "linear-problem",
        "confidence": "high",
        "rungs": [{
            "id": "linear",
            "name": "Linear scan",
            "pattern": "simulation",
            "time": "O(n)",
            "space": "O(1)",
            "tier": "optimal",
        }],
    }
    messages = judge.make_judge_messages(
        "linear-problem",
        ladder,
        [{"id": "Q6", "lines": [1], "metric": "debug_output"}],
        "def solve(nums): return len(nums)",
    )

    payload = json.loads(messages[1]["content"])
    assert set(payload) == {"slug", "ladder", "hits", "code"}
    assert "tier" not in messages[1]["content"]
    assert "history" not in messages[1]["content"]
    assert "runtime_percentile" not in messages[1]["content"]
    assert '"id": "Q1"' in messages[0]["content"]


def test_pipeline_runs_directly_with_fakes_and_never_sends_comment_text(monkeypatch, tmp_path):
    import server.scoring.ladder as ladder_module

    ladder_module.REFS = tmp_path
    ladder = {
        "slug": "linear-problem",
        "confidence": "high",
        "rungs": [{
            "id": "linear",
            "name": "Linear scan",
            "pattern": "simulation",
            "time": "O(n)",
            "space": "O(1)",
            "tier": "optimal",
        }, {
            "id": "quadratic",
            "name": "Pair scan",
            "pattern": "two-pointers",
            "time": "O(n^2)",
            "space": "O(1)",
            "tier": "slower",
        }],
    }
    monkeypatch.setattr(judge, "generate_ladder", lambda _payload, _deadline: ladder)

    def evaluate(messages, _deadline, **_kwargs):
        user = json.loads(messages[1]["content"])
        assert set(user) == {"slug", "ladder", "hits", "code"}
        assert "private comment" not in user["code"]
        return judge.JudgeResult(make_judgment(), 1, None)

    monkeypatch.setattr(judge, "evaluate", evaluate)
    app = app_with_client(None)
    app.config["SCORING_GATES_PASSED"] = False
    request = AnalyzeRequest.model_validate({
        "install_id": "3f2b8c1e-8d0a-4b6e-9a57-1c2d3e4f5a6b",
        "submission_id": "123",
        "slug": "linear-problem",
        "title": "Linear Problem",
        "difficulty": "Easy",
        "topic_tags": [],
        "lang": "python3",
        "code": "def solve(nums): # private comment\n    return len(nums)\n",
        "verdict": {"runtime_percentile": 99, "memory_percentile": 98},
        "history": [{
            "submission_id": "122",
            "scores": {"quality": 10, "readability": 10, "concept": 10},
            "time_complexity": "O(1)",
            "space_complexity": "O(1)",
            "rubric_version": "v4",
        }],
    })

    with app.app_context():
        outcome = llm.analyze(request)

    assert outcome.response.scores.quality.value == 8
    assert outcome.response.complexity.time == "O(n)"
    assert outcome.response.scores.quality.confidence == "provisional"
    assert outcome.response.hints.structure is None


def test_pipeline_uses_one_targeted_escalation_call(monkeypatch, tmp_path):
    import server.scoring.ladder as ladder_module

    ladder_module.REFS = tmp_path
    ladder = {
        "slug": "linear-escalation",
        "confidence": "high",
        "rungs": [
            {"id": "linear", "name": "Linear scan", "pattern": "simulation", "time": "O(n)", "space": "O(1)", "tier": "optimal"},
            {"id": "quadratic", "name": "Pair scan", "pattern": "two-pointers", "time": "O(n^2)", "space": "O(1)", "tier": "slower"},
        ],
    }
    monkeypatch.setattr(judge, "generate_ladder", lambda _payload, _deadline: ladder)
    calls = []

    def evaluate(messages, _deadline, **_kwargs):
        calls.append(messages)
        data = make_judgment()
        if len(calls) == 1:
            data["approach"] = {"loops": [], "time": "O(1)", "space": "O(1)", "rung_id": "linear"}
        return judge.JudgeResult(data, 1, None)

    monkeypatch.setattr(judge, "evaluate", evaluate)
    app = app_with_client(None)
    request = AnalyzeRequest.model_validate({
        "install_id": "3f2b8c1e-8d0a-4b6e-9a57-1c2d3e4f5a6b",
        "submission_id": "1234",
        "slug": "linear-escalation",
        "title": "Linear Problem",
        "difficulty": "Easy",
        "topic_tags": [],
        "lang": "python3",
        "code": "def solve(nums):\n    return len(nums)\n",
        "verdict": {},
        "history": [],
    })

    with app.app_context():
        outcome = llm.analyze(request)

    assert len(calls) == 2
    assert "targeted_review" in json.loads(calls[1][1]["content"])
    assert outcome.response.validation.judge_calls == 2
    assert outcome.response.validation.complexity_escalated is True
    assert outcome.response.complexity.rung == "linear"
