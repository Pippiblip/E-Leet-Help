from __future__ import annotations

import hashlib
import json
import math
import threading
import time
from collections import OrderedDict
from typing import Any

from flask import current_app

from ..diagnostics import log_event
from ..schema import AnalyzeRequest
from . import judge, ladder, provider, static
from .compose import compose
from .rubric import PROMPT_VERSION, RUBRIC_VERSION
from .verify import invalid_hint_fields, verify, sanitize_free_text


class InputTooLargeError(Exception):
    pass


_RESULT_CACHE: OrderedDict[str, tuple[dict[str, Any], dict[str, Any]]] = OrderedDict()
_CACHE_LOCK = threading.Lock()
_CACHE_LIMIT = 256


def analyze(
    request: AnalyzeRequest,
    *,
    use_cache: bool = True,
) -> tuple[dict[str, Any], int | None, int | None]:
    pipeline_started = time.monotonic()
    log_event("scoring.pipeline_started", code_chars=len(request.code), lang=request.lang, slug=request.slug)
    deadline = time.monotonic() + current_app.config["LLM_TIMEOUT_S"]
    generated_ladder = lambda payload: judge.generate_ladder(payload, deadline)
    ladder_started = time.monotonic()
    ladder_data, ladder_version = ladder.get_ladder(
        request.slug,
        generated_ladder,
        statement=request.statement,
        share_statement_ladder=request.share_statement_ladder,
    )
    log_event(
        "scoring.ladder_ready",
        duration_ms=round((time.monotonic() - ladder_started) * 1000),
        rung_count=len(ladder_data.get("rungs", [])),
        version=ladder_version,
    )
    static_started = time.monotonic()
    static_result = static.analyze_static(request.code, request.lang)
    prepared_code, _line_count = static.prepare_code(request.code, request.lang)
    hits = static_result.hits
    log_event(
        "scoring.static_analysis_completed",
        duration_ms=round((time.monotonic() - static_started) * 1000),
        finding_count=len(hits),
        parse_error=static_result.parse_error,
        supported=static_result.supported,
    )
    messages = judge.make_judge_messages(request.slug, ladder_data, hits, prepared_code)
    prompt_tokens = _tokens(messages, current_app.config["LLM_MODEL"])
    log_event(
        "scoring.prompt_prepared",
        input_chars=sum(len(message["content"]) for message in messages),
        input_tokens=prompt_tokens,
        message_count=len(messages),
    )
    if prompt_tokens > 3000:
        log_event("scoring.prompt_rejected", input_tokens=prompt_tokens, limit=3000)
        raise InputTooLargeError("Scoring prompt exceeds the 3000-token input limit.")

    cache_key = _cache_key(request, ladder_version)
    if use_cache and request.statement is None:
        cached = _get_cache(cache_key)
        log_event("scoring.cache_checked", hit=cached is not None)
        if cached is not None:
            judgment, verified = cached
            response = compose(
                request,
                verified,
                judgment,
                ladder_data,
                ladder_version,
                keep_code=request.keep_code,
                call_confidence="high",
                judge_calls=0,
                complexity_escalated=verified["escalation"],
            )
            log_event(
                "scoring.pipeline_completed",
                cache_hit=True,
                duration_ms=round((time.monotonic() - pipeline_started) * 1000),
                judge_calls=0,
            )
            return response, None, None
    else:
        log_event("scoring.cache_skipped", reason="disabled_or_statement_present")

    strict_schema = current_app.config["LLM_STRICT_SCHEMA"]
    max_calls = 1 if strict_schema else 2
    log_event("scoring.judge_started", max_calls=max_calls, strict_schema=strict_schema)
    judgment_result = judge.evaluate(
        messages,
        deadline,
        strict_schema=strict_schema,
        max_calls=max_calls,
    )
    calls = judgment_result.calls
    log_event("scoring.judge_completed", calls=calls)
    usage = [judgment_result.usage]
    verified = verify(request.code, static_result, ladder_data, judgment_result.data)
    original_judgment = judgment_result.data

    retry_mode = None
    if verified["invalid_hint_fields"] and calls < 2:
        retry_mode = "hint_retry"
    elif verified["escalation"]:
        retry_mode = "escalation"
    elif verified["dropped"] >= 2:
        retry_mode = "evidence_retry"
    if retry_mode and calls < 2:
        log_event("scoring.targeted_retry_started", mode=retry_mode)
        retry_messages = _targeted_messages(messages, retry_mode, verified)
        retry = judge.evaluate(
            retry_messages,
            deadline,
            strict_schema=strict_schema,
            max_calls=1,
        )
        calls += retry.calls
        usage.append(retry.usage)
        judgment_result = retry
        if retry_mode == "hint_retry":
            judgment_result.data["hints"] = merge_hint_retry(
                verified["invalid_hint_fields"],
                original_judgment["hints"],
                judgment_result.data["hints"],
            )
        verified = verify(request.code, static_result, ladder_data, retry.data)
        if retry_mode == "escalation" and verified["escalation"]:
            verified["complexity_label"] = "disputed"
        log_event("scoring.targeted_retry_completed", calls=retry.calls, mode=retry_mode)
    log_event(
        "scoring.evidence_verified",
        dropped_findings=verified["dropped"],
        invalid_hint_fields=len(verified["invalid_hint_fields"]),
        complexity_escalated=verified["escalation"],
    )
    call_confidence = "disputed" if verified["escalation"] and calls >= 2 else "high"
    verified["static_supported"] = static_result.supported and not static_result.parse_error
    if use_cache and request.statement is None:
        _set_cache(cache_key, judgment_result.data, verified)
    response = compose(
        request,
        verified,
        judgment_result.data,
        ladder_data,
        ladder_version,
        keep_code=request.keep_code,
        call_confidence=call_confidence,
        judge_calls=calls,
        complexity_escalated=retry_mode == "escalation",
    )
    input_tokens = _usage_sum(usage, "prompt_tokens")
    output_tokens = _usage_sum(usage, "completion_tokens")
    log_event(
        "scoring.pipeline_completed",
        cache_hit=False,
        duration_ms=round((time.monotonic() - pipeline_started) * 1000),
        input_tokens=input_tokens,
        judge_calls=calls,
        output_tokens=output_tokens,
    )
    return response, input_tokens, output_tokens


def _cache_key(request: AnalyzeRequest, ladder_version: str) -> str:
    parts = (
        hashlib.sha256(request.code.encode("utf-8")).hexdigest(),
        request.lang.strip().lower(),
        RUBRIC_VERSION,
        PROMPT_VERSION,
        ladder_version,
        current_app.config["LLM_MODEL"],
        str(request.keep_code),
    )
    return hashlib.sha256("\0".join(parts).encode("utf-8")).hexdigest()


def _get_cache(key: str):
    with _CACHE_LOCK:
        value = _RESULT_CACHE.get(key)
        if value is not None:
            _RESULT_CACHE.move_to_end(key)
            return value
    return None


def _set_cache(key: str, judgment: dict[str, Any], verified: dict[str, Any]) -> None:
    with _CACHE_LOCK:
        _RESULT_CACHE[key] = (judgment, verified)
        _RESULT_CACHE.move_to_end(key)
        while len(_RESULT_CACHE) > _CACHE_LIMIT:
            _RESULT_CACHE.popitem(last=False)


def _targeted_messages(
    messages: list[dict[str, str]],
    mode: str,
    verified: dict[str, Any],
) -> list[dict[str, str]]:
    result = [dict(message) for message in messages]
    payload = json.loads(result[1]["content"])
    if mode == "escalation":
        request = (
            "Recheck complexity only. State total iterations for each loop and hidden-cost calls. "
            "Cite relevant lines. Reconcile this candidate with your selected rung: "
            f"{verified['rung_id'] or 'none'}."
        )
    elif mode == "hint_retry":
        fields = ", ".join(verified["invalid_hint_fields"])
        request = (
            f"Retry only these hint fields: {fields}. Keep each field at or below 100 characters. "
            "Use no code fences, no numbered procedures, no code tokens, and no implementation steps."
        )
    else:
        request = (
            "Retry evidence verification only. Recheck every finding and strength. "
            "Use cited source lines and exact quotes; remove unsupported claims."
        )
    payload["targeted_review"] = request
    result[1]["content"] = json.dumps(payload, ensure_ascii=False)
    return result


def _tokens(messages: list[dict[str, str]], model: str) -> int:
    text = "\n".join(message["content"] for message in messages)
    try:
        import tiktoken

        try:
            encoding = tiktoken.encoding_for_model(model)
        except KeyError:
            encoding = tiktoken.get_encoding("o200k_base")
        return len(encoding.encode(text))
    except ImportError:
        return math.ceil(len(text.encode("utf-8")) / 3)


def _usage_sum(usages: list[Any], field: str) -> int | None:
    values = [getattr(usage, field, None) for usage in usages if usage is not None]
    if not values or any(type(value) is not int for value in values):
        return None
    return sum(values)


def merge_hint_retry(
    invalid_fields: list[str],
    original_hints: dict[str, Any],
    retry_hints: dict[str, Any],
) -> dict[str, Any]:
    merged = dict(original_hints)
    for key in invalid_fields:
        candidate = retry_hints.get(key)
        if (
            isinstance(candidate, str)
            and len(candidate) <= 100
            and sanitize_free_text(candidate)
        ):
            merged[key] = candidate
        else:
            merged[key] = None
    return merged
