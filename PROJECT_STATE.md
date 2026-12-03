# Project state and handoff log

Last reviewed: 2026-11-30

## How to use this file

At the start of a new task, read this file before changing code. Check `git status`
and the relevant source/tests as well; this log is a handoff, not a substitute for
the current worktree. At the end of each task, append a dated entry under
**Session log**, update **Current state** and **Next work**, and record the
validation actually run. Do not mark a feature complete based only on a spec or
an unverified browser/API assumption.

## Project shape

This repository contains two related products:

- The local-first web app in `public/`, served by `server.mjs`, with browser
  `localStorage` persistence and a local analysis HTTP endpoint.
- A separate Manifest V3 LeetCode extension in `extension/` and Flask analysis
  API in `server/`.

The root `README.md` documents both. The local web app does not read LeetCode
pages. Do not conflate its API or storage with the extension's.

## Current state

### Present in the implementation

- Local app: manual code analysis, SHA-256 cache matching, optional future-code
  retention, score/complexity/concept views, history, review queue, layered
  hints, settings, JSON export, delete-all, sample preview, and local persistence.
- Flask API: request/schema and size validation, install/IP rate limits, rubric
  approval gate, Groq provider adapter, normalized output validation, and safe
  error responses.
- Extension: fetch-response hook for submitted/judged submissions, Accepted-only
  allowlisted messages, numeric/string submission-ID handling, current `/v2/check/`
  path support, click-triggered submission-details retrieval, local result/review
  storage, panel/toast/settings flows, service-worker API routing, and a
  code-grounded analysis summary alongside scores and complexity feedback.
- Tests cover the hook, service worker, root HTTP behavior, and Flask analysis
  validation. These are not a substitute for the live LeetCode integration test.

### Documentation and implementation differ

- The original MVP/API design docs describe a no-server, BYOK extension with
  IndexedDB. The implemented live extension instead calls a Flask server; the
  local web app uses `localStorage`. `LEETCODE_ANALYZER_SPEC.md` now documents
  the Groq-backed extension path; the separate MVP/API design docs remain
  proposals for a different BYOK/IndexedDB architecture. Treat current source
  and README as the implementation baseline; resolve this divergence before
  making architectural changes.
- The live extension's LeetCode `submissionDetails` GraphQL request is marked
  **IMPLEMENTED, LIVE QUERY SHAPE UNVERIFIED** in the spec. A live page-load request confirmed the current
  LeetCode query shape (`ID!`, `submissionIdV2`), string ID, HTTP 200, and
  Accepted status 10.
- In a later Analyze flow, the request reached Flask and Groq rejected the
  response schema. The extension's LeetCode fetch advanced in that run, but
  its exact GraphQL request remains uncaptured.
- The current task is on `feat/validate-leetcode-e3`. Do not change the E3
  query, ID type, or CSRF behavior without evidence that the extension's own
  request needs a change.
- Live end-to-end checks, production deployment, and product-policy/privacy
  review remain outstanding.

### Worktree caution at review time

Pre-existing user changes were present and must be preserved:

- Deleted `services/get_code.py`

Do not restore or attribute this deletion to a later task unless the user
explicitly asks.

## Next work

1. Restart Flask and run Analyze once to verify whether strict JSON Schema
   resolves the latest Groq `invalid_schema` rejection. Do not share keys,
   source code, or provider response bodies.
2. If changing E3 later, capture the exact extension-triggered GraphQL request;
   do not infer its shape from LeetCode's page-load query.
3. Open the branch PR after commit; do not claim live Groq validation.

## Validation baseline

Commands run on 2026-11-29:

- `npm test` — passed, 11 tests.
- `npm --prefix extension run typecheck` — passed.
- `npm --prefix extension test` — passed, 7 tests; rebuilds the extension.
- `python -m pytest server\tests -q` — passed, 18 tests. Pytest emitted an
  existing `pytest-asyncio` fixture-loop-scope deprecation warning.

## Session log

### 2026-11-30 — PR review and handoff

- Reviewed the branch diff and found root `.env.example` no longer matched
  `server.mjs`; restored its OpenAI-compatible `LLM_BASE_URL`, `LLM_API_KEY`,
  and `LLM_MODEL` settings with Groq example defaults. This is separate from
  the Flask provider settings in `server/.env.example`.
- Removed a duplicate `analysis` fixture property and updated its stale rubric
  assertion from v2 to v3.
- Updated README and spec to list shipped extension capabilities and accurately
  record the live status: user-run Analyze reached Flask, but Groq rejected
  schema; page-load E3 query was captured, extension's own request was not.
- Kept E3 source unchanged because the extension-triggered query shape is not
  captured. Do not treat the page-load query as proof of the extension's query.
- Validation passed: root tests 11/11, Flask tests 21/21, extension typecheck,
  extension tests 7/7, and `git diff --check`. Pytest emitted existing
  asyncio/AnyIO deprecation warnings. Mocked tests do not verify a live Groq
  response; strict-schema live retry remains pending.
- The PR is not open yet. Next: create it from this reviewed branch; do not
  claim live Groq validation.

### 2026-11-30 — diagnosing Groq analysis 502

- The user confirmed Flask receives `POST /api/v1/analyze` and returns HTTP
  502. The extension's generic message maps to provider request failure or
  invalid model output; the existing server log did not distinguish those
  causes.
- Added server-side diagnostics that log only provider exception type/HTTP
  status or a bounded output-rejection reason. No provider message, response
  body, key, prompt, or submitted code is logged.
- Added a test verifying a simulated 401 status is logged without sensitive
  error or source text. Focused Flask tests passed: 16 tests; existing
  pytest/anyio deprecation warnings remain.
- Preserved pre-existing unstaged edits in `server/app.py` that add API error
  detail mapping and logging; they were not made or overwritten by this task.
- Next: restart Flask from the repository root to load the diagnostics, retry
  Analyze once, then inspect the safe provider diagnostic line in the server
  terminal. Do not share `.env` values or provider response bodies.
- User later reported that the extension still shows the generic 502 error.
  Flask's access log confirms the route is reached, but no provider diagnostic
  line was supplied. Added [ANALYSIS_FAILURE_DEBUG_TRAIL.md](./ANALYSIS_FAILURE_DEBUG_TRAIL.md)
  to record confirmed paths and unresolved causes; do not repeat build/import
  checks. Root cause remains unknown until a retry against the restarted
  instrumented server produces its safe diagnostic line.
- User requested a normal-question Groq API test. Added a local probe to the
  debug trail; it reads `server/.env` without printing the key and sends one
  arithmetic prompt to the configured model. I did not read or transmit the
  credential from this session.
- User supplied `NotFoundError status_code=404` from Groq. Official Groq
  deprecation docs state `llama-3.3-70b-versatile` shut down for free and
  developer accounts on 2026-08-16, with `openai/gpt-oss-120b` recommended as
  a replacement. Updated repository defaults, example config, tests, and docs
  to the supported replacement. Checked only the `LLM_MODEL` line in ignored
  `server/.env` and changed it to `openai/gpt-oss-120b`; did not read or change
  the Groq key. Flask must restart to load the new model.
- User's next attempt logged `Groq response rejected reason=invalid_schema`.
  This confirms Groq returned a response; remaining failure is Pydantic output
  validation, not LeetCode fetch or model lookup. Follow-up diagnostic was
  `complexity:model_type,suggested:model_type`: both nested fields arrived as
  non-objects. Switched Groq to strict JSON Schema generated from the response
  model, clarified the prompt, and bumped rubric version to v3 in server and
  extension. Need one live retry after Flask restart.
- Focused server tests pass: 18 tests. Preserved new unstaged content-script
  diagnostics; its console line contains `submission_id`, so redact that value
  before sharing logs.
- Groq docs confirm strict JSON Schema mode for `openai/gpt-oss-120b`. Changed
  completion requests from JSON-object mode to strict `AnalyzeResponse` JSON
  Schema; clarified nested shapes in the prompt and bumped rubric version to
  v3 in Flask and extension. Server tests: 18 passed; extension typecheck and
  tests: 7 passed. Extension test rebuilt `extension/dist`; reload it in Chrome.
  Live Groq response remains unverified.

### 2026-11-30 — E3 validation handoff

- Created `feat/validate-leetcode-e3` from the clean `main` worktree.
- Reviewed the spec's E3 **TEST FIRST** gate and the current
  `getSubmissionDetails` implementation. The existing `obs.md` capture covers
  submission/check requests but contains no `submissionDetails` request.
- No live browser check or code change was made: the spec requires the user to
  initiate Analyze in an authenticated LeetCode session before any E3
  implementation changes. A prior form response appeared to indicate
  completion, but the user clarified the browser check has not yet been run;
  E3 remains unverified and implementation changes are still gated.
- Next: capture the real `submissionDetails` query/variables, confirm
  large-ID behavior, CSRF requirements, and Accepted status; then make only
  evidence-based changes with focused tests.

### 2026-11-30 — preparing for the E3 browser check

- The user clarified that the live browser check has not yet been performed.
- Provided a step-by-step test procedure, including building the extension for
  the local endpoint and keeping Flask stopped so the clicked Analyze action
  cannot forward solution code to a model provider.
- Confirmed Groq credentials belong in the ignored `server/.env` file under
  `GROQ_API_KEY`; the key is not needed for the E3 browser check while Flask is
  stopped.
- The user reports completing the `server/.env` setup. The key was not shared
  or inspected; the E3 browser check is still pending.
- Built the extension successfully with the default localhost Flask endpoint;
  verified `dist` contains `background.js`, `content.js`, `hook.js`, and
  `manifest.json`.
- Next browser action: inspect LeetCode's own `submissionDetails` request for
  an accepted submission with a large ID before testing the extension's Analyze
  action. Do not share source code, cookies, or tokens.
- The user reports no analysis result while the Flask server was off. This is
  expected; it does not establish whether the E3 LeetCode request succeeded.
  The request's Network status and response are still needed.
- The user has not inspected Network yet. Clarified to look for the
  `POST https://leetcode.com/graphql/` request and record only the operation,
  variable type, HTTP result, and Accepted status—not the response body.
- The user provided a submission-list entry for an accepted Two Sum submission
  with an ID above the signed 32-bit limit. This confirms a large accepted ID,
  but it is not E3 `submissionDetails` evidence; no query, variable declaration,
  HTTP result, or CSRF outcome is present.
- The user then supplied a successful `submissionDetails` capture using
  `$submissionId: ID!` and the `submissionIdV2` argument, with response
  `statusCode: 10`. The captured request origin (LeetCode page vs extension),
  HTTP status, and JSON variable value type were not identified; verify these
  before changing E3. Keep the implementation query limited to required fields.
- The user clarified this was LeetCode's page-load request: HTTP 200, string
  `submissionId`, and response `statusCode: 10`. This confirms the live query
  shape and large-ID representation, but the extension's own request and its
  no-CSRF-header behavior still need verification.
- The user reports that the extension displays an error while Flask is stopped,
  with exact text `Could not reach the analysis server`. This is the expected
  local Flask failure after the extension's LeetCode fetch/parser path; no
  analysis is produced while Flask is off. The extension-triggered query was
  not visible to the user, and the reported `x-csrftoken` header's request
  origin remains uncertain.
- The user then reported Flask CLI could not import `server.app`. From the
  repository root, `python -c "import server.app"`, `python -m flask --app
  server.app:app routes`, and `flask --app server.app:app routes` all succeed
  in this environment. No server was started; rerun the documented command
  after explicitly changing to the repository root.
- The user reports the root-level startup command still does not work and asks
  whether `extension/dist` is responsible. It is not involved in Python's
  `server.app` import; the exact latest terminal output and current failure
  stage are needed to distinguish server startup from extension/API behavior.
- The user provided Flask access logs showing `POST /api/v1/analyze` returning
  HTTP 503. The app's 503 gate is `rubric_review_required` when
  `RUBRIC_APPROVED` is false; `server/config.py` loads `server/.env`. The server
  is running, so `extension/dist` is not the cause. Review `server/prompts.py`,
  approve the rubric, set `RUBRIC_APPROVED=true`, and restart Flask before
  retrying. No `.env` values were read.
- No live browser check or source change was performed. Continue after the user
  reloads the unpacked extension and shares the redacted request shape/result.

### 2026-11-29 — documentation review and handoff

- Read all repository Markdown documents, including product/API specs, UI and
  integration designs, README, and existing `obs.md` notes.
- Compared their requirements with the local app, extension, Flask API, tests,
  and recent commit history.
- Confirmed automated local, extension, and Flask test suites pass as recorded
  above.
- Identified live validation of the click-triggered LeetCode GraphQL request as
  the next gated task. It remains unverified; no LeetCode code was fetched.
- User confirmed they will open an authenticated accepted-submission page with
  the extension loaded and click Analyze after the implementation is ready.
- Preserved the pre-existing worktree changes listed above.

### 2026-11-29 — Groq prompt and analysis summary

- Added prompt, Groq request, Flask context-flow, hint-safety, and extension
  response-contract tests before changing implementation; verified the new
  contracts failed first.
- Expanded the Groq system prompt with a bounded non-agent role, code-as-data
  prompt-injection handling, score anchors, context-use rules, and analysis
  output instructions. Bumped the rubric to v2 so old results are not compared
  against the new prompt.
- Added a required 2–4 sentence analysis summary to the validated response,
  passed it through the extension contract, and rendered it in the result panel.
- Rejects model hints containing fenced code or numbered procedures. The
  extension privacy text now correctly identifies Groq instead of Anthropic.
- Updated the extension spec and README for the Groq provider and analysis
  summary.
- Validation: root tests 11/11; extension typecheck; extension tests 7/7; Flask
  tests 18/18. Tests use mocked provider responses; no real Groq or LeetCode
  request was made. Manual live validation is still for the user to run.
- Clarified that Flask reads Groq settings from `server/.env` and recorded the
  reminder to rotate credentials placed in sample configuration files.
