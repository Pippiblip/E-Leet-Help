import {
  ANALYZE_TIMEOUT_MS,
  FLASK_BASE_URL,
  INSTALL_ID_STORAGE_KEY,
  MAX_CODE_CHARS,
  MAX_MESSAGE_BYTES,
  MESSAGE_ANALYZE,
} from "../shared/constants";
import type {
  AnalyzeRequest,
  AnalyzeResponse,
  RuntimeAnalyzeMessage,
  RuntimeAnalyzeResponse,
} from "../shared/types";

const uuidPattern = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

chrome.runtime.onInstalled.addListener((details) => {
  if (details.reason === "install") {
    void chrome.storage.local.set({ [INSTALL_ID_STORAGE_KEY]: crypto.randomUUID() });
  }
});

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function isAnalyzeBody(value: unknown): value is RuntimeAnalyzeMessage["body"] {
  if (!isRecord(value) || typeof value.submission_id !== "string"
    || !/^\d+$/.test(value.submission_id) || value.submission_id.length > 32
    || typeof value.slug !== "string" || !/^[a-z0-9-]{1,100}$/.test(value.slug)
    || typeof value.title !== "string" || !value.title.trim() || value.title.length > 200
    || typeof value.difficulty !== "string" || value.difficulty.length > 40
    || typeof value.lang !== "string" || !value.lang || value.lang.length > 80
    || typeof value.code !== "string" || !value.code.trim() || value.code.length > MAX_CODE_CHARS
    || !Array.isArray(value.topic_tags) || value.topic_tags.length > 20
    || !value.topic_tags.every((tag) => typeof tag === "string" && tag.length <= 80)
    || !isRecord(value.verdict) || !Array.isArray(value.history) || value.history.length > 3) {
    return false;
  }
  const allowedBodyFields = new Set([
    "submission_id", "slug", "title", "difficulty", "topic_tags", "lang", "code", "verdict", "history", "keep_code",
  ]);
  if (Object.keys(value).some((key) => !allowedBodyFields.has(key))
    || typeof value.keep_code !== "boolean") return false;
  const verdict = value.verdict;
  const verdictStrings = ["status_runtime", "status_memory"];
  const verdictNumbers = ["runtime_percentile", "memory_percentile", "total_correct", "total_testcases"];
  const allowedVerdictFields = new Set([...verdictStrings, ...verdictNumbers]);
  if (Object.keys(verdict).some((key) => !allowedVerdictFields.has(key))
    || verdictStrings.some((key) => verdict[key] !== undefined && typeof verdict[key] !== "string")
    || verdictNumbers.some((key) => verdict[key] !== undefined
      && (typeof verdict[key] !== "number" || !Number.isFinite(verdict[key])))) return false;

  return value.history.every((item) => {
    if (!isRecord(item) || typeof item.submission_id !== "string"
      || typeof item.time_complexity !== "string" || typeof item.space_complexity !== "string"
      || typeof item.rubric_version !== "string" || !isRecord(item.scores)) return false;
    if (Object.keys(item).some((key) => !new Set([
      "submission_id", "scores", "time_complexity", "space_complexity", "rubric_version",
      "prompt_version", "model", "ladder_version", "dimensions",
    ]).has(key)) || Object.keys(item.scores).some((key) =>
      !["quality", "readability", "concept"].includes(key))) return false;
    const scores = item.scores;
    return ["quality", "readability", "concept"].every((key) =>
      Number.isInteger(scores[key]) && Number(scores[key]) >= 0 && Number(scores[key]) <= 10);
  });
}

function isDimensionScore(value: unknown): boolean {
  if (!isRecord(value) || !Number.isInteger(value.value) || Number(value.value) < 2 || Number(value.value) > 10
    || !Number.isInteger(value.base) || !Array.isArray(value.ledger) || !Array.isArray(value.strengths)
    || !Array.isArray(value.adjustments) || !Array.isArray(value.evidence)
    || typeof value.reason !== "string" || value.reason.length > 140
    || !["high", "low", "provisional", "disputed"].includes(String(value.confidence))) return false;
  return value.ledger.every((entry) => isRecord(entry)
      && typeof entry.check === "string" && Number.isInteger(entry.sev)
      && typeof entry.points === "number" && Array.isArray(entry.lines)
      && typeof entry.why === "string" && typeof entry.fix === "string")
    && value.strengths.every((entry) => isRecord(entry)
      && typeof entry.check === "string" && Array.isArray(entry.lines) && typeof entry.why === "string")
    && value.evidence.every((entry) => isRecord(entry)
      && Array.isArray(entry.lines) && Array.isArray(entry.line_hashes)
      && (entry.quote === null || typeof entry.quote === "string"));
}

function isAnalyzeResponse(value: unknown): value is AnalyzeResponse {
  if (!isRecord(value) || typeof value.rubric_version !== "string"
    || typeof value.prompt_version !== "string" || typeof value.model !== "string"
    || typeof value.ladder_version !== "string" || !/^[a-f0-9]{64}$/.test(value.ladder_version)
    || typeof value.analysis !== "string" || !value.analysis.trim() || value.analysis.length > 1200
    || !isRecord(value.scores) || !isRecord(value.complexity)
    || !isRecord(value.suggested) || !Array.isArray(value.concepts)
    || value.concepts.length < 1 || value.concepts.length > 3
    || !value.concepts.every((concept) => isRecord(concept) && typeof concept.name === "string"
      && typeof concept.why === "string" && typeof concept.patternTag === "string")
    || !Array.isArray(value.recommendations) || value.recommendations.length > 2
    || !value.recommendations.every((item) => typeof item === "string")
    || !isRecord(value.hints) || !isRecord(value.deltas)
    || !isRecord(value.validation) || !Number.isInteger(value.validation.dropped_findings)
    || !Number.isInteger(value.validation.finding_candidates)
    || !Number.isInteger(value.validation.judge_calls)
    || typeof value.validation.complexity_escalated !== "boolean"
    || (value.hint !== null && (typeof value.hint !== "string" || value.hint.length > 300))) return false;
  const scores = value.scores;
  const hints = value.hints;
  const deltas = value.deltas;
  if (!["quality", "readability", "concept"].every((key) =>
    isDimensionScore(scores[key]))) return false;
  const complexity = value.complexity;
  const suggested = value.suggested;
  const complexityClasses = new Set(["O(1)", "O(log n)", "O(n)", "O(n log n)", "O(n^2)", "O(n^3)", "O(2^n)", "O(n!)", "other"]);
  return typeof complexity.time === "string" && complexity.time.length <= 20
    && typeof complexity.space === "string" && complexity.space.length <= 20
    && ["agree", "llm_only", "disputed"].includes(String(complexity.label))
    && ["high", "low", "provisional", "disputed"].includes(String(complexity.confidence))
    && (complexity.rung === null || typeof complexity.rung === "string")
    && typeof suggested.approach === "string" && suggested.approach.length <= 160
    && typeof suggested.time === "string" && suggested.time.length <= 20
    && typeof suggested.space === "string" && suggested.space.length <= 20
    && Object.values(hints).every((hint) => hint === null || typeof hint === "string")
    && Object.values(deltas).every((delta) => typeof delta === "string")
    && complexityClasses.has(complexity.time) && complexityClasses.has(complexity.space)
    && complexityClasses.has(suggested.time) && complexityClasses.has(suggested.space);
}

function failure(code: string, message: string): RuntimeAnalyzeResponse {
  return { ok: false, error: { code, message } };
}

function debugFailure(stage: string, code: string, detail: string): void {
  // Keep diagnostics structured while ensuring submitted source code is never logged.
  if (typeof console !== "undefined") {
    console.warn(`[Hiregram] stage=${stage} error_code=${code} detail=${detail}`);
  }
}

async function analyze(message: RuntimeAnalyzeMessage, sender: chrome.runtime.MessageSender): Promise<RuntimeAnalyzeResponse> {
  if (sender.id !== chrome.runtime.id || !sender.tab?.url?.startsWith("https://leetcode.com/")) {
    debugFailure("sender_validation", "forbidden_sender", "extension_sender_or_leetcode_tab_origin_failed");
    return failure("forbidden_sender", "Analysis requests must come from a LeetCode tab.");
  }
  if (!isAnalyzeBody(message.body)) {
    debugFailure("message_validation", "bad_request", "body_fields_types_or_limits_failed");
    return failure("bad_request", "The analysis request is invalid.");
  }
  const encoded = JSON.stringify(message.body);
  if (new TextEncoder().encode(encoded).byteLength > MAX_MESSAGE_BYTES) {
    debugFailure("message_validation", "payload_too_large", "encoded_message_exceeds_extension_limit");
    return failure("payload_too_large", "The analysis request is too large.");
  }

  const stored = await chrome.storage.local.get(INSTALL_ID_STORAGE_KEY);
  let installId = stored[INSTALL_ID_STORAGE_KEY];
  if (typeof installId !== "string" || !uuidPattern.test(installId)) {
    installId = crypto.randomUUID();
    await chrome.storage.local.set({ [INSTALL_ID_STORAGE_KEY]: installId });
  }

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), ANALYZE_TIMEOUT_MS);
  try {
    const request: AnalyzeRequest = { ...message.body, install_id: installId };
    const response = await fetch(`${FLASK_BASE_URL}/api/v1/analyze`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Install-Id": installId,
      },
      body: JSON.stringify(request),
      signal: controller.signal,
    });
    let responseBody: unknown;
    try {
      responseBody = await response.json();
    } catch {
      debugFailure("server_response", "invalid_server_response", "response_body_was_not_valid_json");
      return failure("invalid_server_response", "The analysis server returned an invalid response.");
    }
    if (!response.ok) {
      const error = isRecord(responseBody) && isRecord(responseBody.error) ? responseBody.error : null;
      const code = typeof error?.code === "string" ? error.code : "server_error";
      const message = typeof error?.message === "string"
        ? error.message
        : `The analysis server returned HTTP ${response.status}.`;
      debugFailure("server_response", code, `http_status=${response.status}`);
      return failure(code, message);
    }
    if (!isRecord(responseBody) || !isAnalyzeResponse(responseBody)) {
      debugFailure("server_response", "invalid_server_response", "response_schema_failed_contract_validation");
      return failure("invalid_server_response", "The analysis server returned an invalid result.");
    }
    return { ok: true, data: responseBody };
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") {
      debugFailure("fetch", "llm_timeout", "abort_controller_timeout_reached");
      return failure("llm_timeout", "Analysis timed out. You can retry.");
    }
    debugFailure("fetch", "server_unavailable", `network_or_fetch_exception=${error instanceof Error ? error.name : typeof error}`);
    return failure("server_unavailable", "Could not reach the analysis server. Check that it is running, then retry.");
  } finally {
    clearTimeout(timer);
  }
}

chrome.runtime.onMessage.addListener((message: unknown, sender, sendResponse) => {
  if (!isRecord(message) || message.type !== MESSAGE_ANALYZE) return undefined;
  if (Object.keys(message).some((key) => !["type", "body"].includes(key))
    || !isAnalyzeBody(message.body)) {
    sendResponse(failure("bad_request", "The analysis request is invalid."));
    return false;
  }
  const requestMessage: RuntimeAnalyzeMessage = { type: MESSAGE_ANALYZE, body: message.body };
  void analyze(requestMessage, sender)
    .then(sendResponse)
    .catch(() => sendResponse(failure("server_error", "The analysis request failed.")));
  return true;
});
