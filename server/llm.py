from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from flask import current_app
from groq import APIConnectionError, APITimeoutError, Groq
from pydantic import ValidationError

from .prompts import RUBRIC_VERSION, SYSTEM_PROMPT
from .schema import AnalyzeRequest, AnalyzeResponse


class LLMTimeoutError(Exception):
    pass


class LLMFailedError(Exception):
    pass


_NUMBERED_HINT_STEP = re.compile(r"(?im)^\s*(?:\d+[.)]\s+|step\s+\d+\b)")
_ANALYZE_RESPONSE_FIELDS = frozenset({
    "rubric_version",
    "analysis",
    "scores",
    "quality",
    "readability",
    "concept",
    "complexity",
    "time",
    "space",
    "suggested",
    "approach",
    "concepts",
    "hint",
})


def _log_provider_failure(exc: BaseException) -> None:
    status_code = getattr(exc, "status_code", None)
    if type(status_code) is not int:
        status_code = "none"
    current_app.logger.error(
        "Groq request failed exception_type=%s status_code=%s",
        type(exc).__name__,
        status_code,
    )


def _validation_summary(exc: ValidationError) -> str:
    issues = []
    for error in exc.errors(include_input=False, include_context=False)[:8]:
        location = []
        for part in error.get("loc", ()):
            if isinstance(part, int):
                location.append("index")
            elif isinstance(part, str) and part in _ANALYZE_RESPONSE_FIELDS:
                location.append(part)
            else:
                location.append("other")
        error_type = error.get("type", "unknown")
        if not isinstance(error_type, str) or not re.fullmatch(r"[a-z0-9_]+", error_type):
            error_type = "unknown"
        issues.append(f"{'.'.join(location) or 'root'}:{error_type}")
    return ",".join(issues) or "unknown"


def _response_failure(reason: str, message: str, detail: str | None = None) -> LLMFailedError:
    if detail:
        current_app.logger.error("Groq response rejected reason=%s detail=%s", reason, detail)
    else:
        current_app.logger.error("Groq response rejected reason=%s", reason)
    return LLMFailedError(message)


@dataclass(frozen=True)
class AnalysisOutcome:
    response: AnalyzeResponse
    input_tokens: int | None
    output_tokens: int | None


def create_client(api_key: str, timeout_s: int) -> Groq | None:
    if not api_key:
        return None
    return Groq(api_key=api_key, timeout=timeout_s, max_retries=0)


def analyze(request: AnalyzeRequest) -> AnalysisOutcome:
    client: Groq | None = current_app.extensions.get("groq_client")
    if client is None:
        current_app.logger.error("Groq request failed reason=provider_not_configured")
        raise LLMFailedError("The analysis provider is not configured.")
    data = request.model_dump(mode="json", exclude={"install_id"})
    data["rubric_version"] = RUBRIC_VERSION
    data["low_score_threshold"] = current_app.config["LOW_SCORE_THRESHOLD"]
    try:
        completion = client.chat.completions.create(
            model=current_app.config["LLM_MODEL"],
            max_tokens=current_app.config["LLM_MAX_TOKENS"],
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": json.dumps(data, ensure_ascii=False)},
            ],
            response_format={
                "type": "json_schema",
                "json_schema": {
                    "name": "leetcode_analysis",
                    "strict": True,
                    "schema": AnalyzeResponse.model_json_schema(),
                },
            },
        )
    except APITimeoutError as exc:
        _log_provider_failure(exc)
        raise LLMTimeoutError from exc
    except APIConnectionError as exc:
        _log_provider_failure(exc)
        raise LLMFailedError from exc
    except Exception as exc:
        _log_provider_failure(exc)
        raise LLMFailedError from exc

    choice = completion.choices[0] if getattr(completion, "choices", None) else None
    if choice is None:
        raise _response_failure("no_choice", "The provider returned no analysis choice.")
    finish_reason = getattr(choice, "finish_reason", None)
    if finish_reason == "length":
        raise _response_failure("output_limit", "The model response exceeded its output limit.")

    text = getattr(choice.message, "content", None)
    if not isinstance(text, str):
        raise _response_failure("no_text", "The provider returned no analysis text.")

    try:
        result = AnalyzeResponse.model_validate_json(text)
    except ValidationError as exc:
        raise _response_failure(
            "invalid_schema",
            "The provider returned invalid analysis output.",
            _validation_summary(exc),
        ) from exc

    if result.hint is not None and (
        "```" in result.hint or _NUMBERED_HINT_STEP.search(result.hint)
    ):
        raise _response_failure(
            "hint_constraint",
            "The provider returned a hint with code or numbered steps.",
        )

    if result.rubric_version != RUBRIC_VERSION:
        raise _response_failure("rubric_version", "The provider returned an unsupported rubric version.")
    lowest_score = min(result.scores.quality, result.scores.readability, result.scores.concept)
    threshold = current_app.config["LOW_SCORE_THRESHOLD"]
    if lowest_score <= threshold and result.hint is None:
        raise _response_failure("missing_hint", "The provider omitted a required low-score hint.")
    if lowest_score > threshold and result.hint is not None:
        result = result.model_copy(update={"hint": None})

    usage = getattr(completion, "usage", None)
    return AnalysisOutcome(
        response=result,
        input_tokens=getattr(usage, "prompt_tokens", None),
        output_tokens=getattr(usage, "completion_tokens", None),
    )
