from __future__ import annotations

import threading
import time
from typing import Any

from flask import current_app

from ..diagnostics import log_event


_CALL_LOCK = threading.Lock()


class ProviderFailure(Exception):
    pass


class ProviderTimeout(Exception):
    pass


def complete_json(
    messages: list[dict[str, str]],
    schema: dict[str, Any],
    deadline: float,
    *,
    strict_schema: bool,
    purpose: str = "scoring",
) -> dict[str, Any]:
    started = time.monotonic()
    input_chars = sum(len(message.get("content", "")) for message in messages)
    log_event(
        "provider.request_started",
        input_chars=input_chars,
        message_count=len(messages),
        model=current_app.config["LLM_MODEL"],
        purpose=purpose,
        strict_schema=strict_schema,
    )
    client = current_app.extensions.get("groq_client")
    if client is None:
        log_event("provider.request_failed", error="not_configured", purpose=purpose)
        raise ProviderFailure("The analysis provider is not configured.")

    remaining = deadline - time.monotonic()
    if remaining <= 0 or not _CALL_LOCK.acquire(timeout=remaining):
        log_event("provider.request_failed", error="deadline_before_call", purpose=purpose)
        raise ProviderTimeout("The analysis deadline expired before a provider call.")
    try:
        retry_used = False
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                log_event("provider.request_failed", error="deadline_expired", purpose=purpose)
                raise ProviderTimeout("The analysis deadline expired before a provider call.")
            kwargs: dict[str, Any] = {
                "model": current_app.config["LLM_MODEL"],
                "messages": messages,
                "temperature": 0,
                "seed": 0,
                "reasoning_effort": "low",
                "max_tokens": current_app.config["LLM_MAX_TOKENS"],
                "timeout": remaining,
            }
            if strict_schema:
                kwargs["response_format"] = {
                    "type": "json_schema",
                    "json_schema": {
                        "name": "leetcode_scoring",
                        "strict": True,
                        "schema": schema,
                    },
                }
            else:
                kwargs["response_format"] = {"type": "json_object"}
            try:
                response = client.chat.completions.create(**kwargs)
            except Exception as exc:
                status = getattr(exc, "status_code", None)
                if status != 429:
                    log_event(
                        "provider.request_failed",
                        duration_ms=round((time.monotonic() - started) * 1000),
                        error=type(exc).__name__,
                        http_status=status if type(status) is int else None,
                        purpose=purpose,
                    )
                    current_app.logger.error(
                        "Scoring provider failure exception_type=%s status_code=%s",
                        type(exc).__name__,
                        status if type(status) is int else "none",
                    )
                    raise ProviderFailure("The analysis provider request failed.") from exc
                if retry_used:
                    raise ProviderFailure("The provider rate limit remained after one retry.") from exc
                retry_after = _retry_after(exc)
                if retry_after is None or time.monotonic() + retry_after >= deadline:
                    log_event(
                        "provider.request_failed",
                        duration_ms=round((time.monotonic() - started) * 1000),
                        error="rate_limit_deadline",
                        purpose=purpose,
                    )
                    raise ProviderTimeout("The provider rate limit exceeded the analysis deadline.") from exc
                log_event("provider.rate_limited", retry_after_s=retry_after, purpose=purpose)
                current_app.logger.warning("Scoring provider rate limited; retrying after %.3f seconds", retry_after)
                time.sleep(retry_after)
                retry_used = True
                continue
            choice = response.choices[0] if getattr(response, "choices", None) else None
            if choice is None or getattr(choice, "finish_reason", None) == "length":
                log_event("provider.request_failed", error="incomplete_response", purpose=purpose)
                raise ProviderFailure("The provider returned no complete scoring response.")
            content = getattr(choice.message, "content", None)
            if not isinstance(content, str):
                log_event("provider.request_failed", error="missing_response_text", purpose=purpose)
                raise ProviderFailure("The provider returned no scoring response text.")
            usage = getattr(response, "usage", None)
            log_event(
                "provider.response_received",
                duration_ms=round((time.monotonic() - started) * 1000),
                output_chars=len(content),
                purpose=purpose,
                prompt_tokens=getattr(usage, "prompt_tokens", None),
                completion_tokens=getattr(usage, "completion_tokens", None),
            )
            return {"content": content, "usage": usage}
    finally:
        _CALL_LOCK.release()


def _retry_after(error: BaseException) -> float | None:
    response = getattr(error, "response", None)
    headers = getattr(response, "headers", {}) or {}
    value = headers.get("retry-after") if hasattr(headers, "get") else None
    if value is None:
        value = getattr(error, "retry_after", None)
    try:
        delay = float(value)
    except (TypeError, ValueError):
        return None
    return max(0.0, delay)
