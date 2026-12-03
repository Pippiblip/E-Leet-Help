from __future__ import annotations

from dataclasses import dataclass

from flask import current_app
from groq import Groq
from openai import OpenAI

from .schema import AnalyzeRequest, AnalyzeResponse
from .scoring import pipeline, provider


class LLMTimeoutError(Exception):
    pass


class LLMFailedError(Exception):
    pass


class LLMInputTooLargeError(Exception):
    pass


@dataclass(frozen=True)
class AnalysisOutcome:
    response: AnalyzeResponse
    input_tokens: int | None
    output_tokens: int | None


def create_client(api_key: str, timeout_s: int, base_url: str = "") -> Groq | OpenAI | None:
    if not api_key:
        return None
    if base_url:
        return OpenAI(api_key=api_key, base_url=base_url, timeout=timeout_s, max_retries=0)
    return Groq(api_key=api_key, timeout=timeout_s, max_retries=0)


def analyze(request: AnalyzeRequest) -> AnalysisOutcome:
    try:
        response, input_tokens, output_tokens = pipeline.analyze(request)
        return AnalysisOutcome(
            response=AnalyzeResponse.model_validate(response),
            input_tokens=input_tokens,
            output_tokens=output_tokens,
        )
    except pipeline.InputTooLargeError as exc:
        current_app.logger.warning("Scoring request rejected reason=input_tokens_over_limit")
        raise LLMInputTooLargeError(str(exc)) from exc
    except provider.ProviderTimeout as exc:
        raise LLMTimeoutError from exc
    except provider.ProviderFailure as exc:
        raise LLMFailedError from exc
