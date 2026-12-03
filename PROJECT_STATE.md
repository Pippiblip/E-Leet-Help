# Project state and handoff log

Last reviewed: 2026-12-03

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
  approval gate, OpenAI-compatible provider adapter (Groq defaults), normalized
  output validation, safe error responses, and correlated structured INFO
  diagnostics for analysis requests, scoring stages, provider calls, and
  response preparation. Diagnostics omit source, prompts, and model output.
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
- E3 work was done on `feat/validate-leetcode-e3`. Do not change the E3 query,
  ID type, or CSRF behavior without evidence that the extension's own request
  needs a change.
- Live end-to-end checks, production deployment, and product-policy/privacy
  review remain outstanding.

### Scoring specification status

The scoring implementation is on `feat-fix/scoring-spec`; changes remain
uncommitted. `SCORING_SPEC.md` was pre-existing and remains untracked; do not
stage it with implementation changes.

Implemented so far:

- Server scoring core: versioned rubric, static analysis for Python/C++/Java,
  per-slug ladder generation/cache/validation, structured judge, evidence
  verification, score ledger/math, response composition, and result caching.
- API and extension migration to nested per-dimension scores, including schema
  validation, ledger display, recommendations, concepts, hints, quote-retention
  preference, legacy score handling, and review scheduling.
- F5 phase 1/3: extension-local review scheduling follows the explicit score
  threshold and fixed 1/3/7/21-day ladder regardless of score confidence.
  Panel UI and end-to-end/privacy checks are not part of this phase.
- Provider controls: OpenAI-compatible configuration, structured output,
  token/input limits, shared deadline, serialized calls, and rate-limit retry.
- Golden/metamorphic test harness: live-only five-run gates, resumable progress,
  metrics, mutations, and progress fingerprints. Resume rejects results when
  labels, rubric, prompt, model, or provider URL differ.
- Updated `API design.md` to document the Flask scoring contract.

Not complete:

- Ten problem-specific ladder override slugs were not supplied; override files
  have not been invented.
- The 40-sample human gold set is absent. The spec requires 10 problems ×
  `brute`, `acceptable`, `clean`, and `interview_grade`, with labels recorded
  before model output. The agent must not create those labels.
- Golden and metamorphic gates have not run against that gold set. Keep
  `SCORING_GATES_PASSED` false and rubric approval disabled until gates pass.
- Weight fitting after 150 human-labeled samples remains unimplemented.
- Scoring work is not fully complete. Do not commit under the original
  all-steps-before-commit condition.

### Worktree caution at review time

Pre-existing user changes were present and must be preserved:

- Deleted `services/get_code.py`

Do not restore or attribute this deletion to a later task unless the user
explicitly asks.

## Next work

1. Restart Flask and run Analyze once to confirm structured INFO diagnostics
   appear in the server terminal. Logs stop at response preparation; they do
   not confirm extension receipt or UI rendering.
2. Complete F5 phase 2/3 (panel UI), then phase 3/3 (end-to-end and privacy
   checks); phase 1 is complete and verified.
3. Supply intended slugs for the 10 ladder overrides.
4. Create and review the 40 human-labeled gold samples using the schema in
   `server/tests/golden/run.py`; labels must predate model output.
5. Run `python -m server.tests.golden.run --live` with five runs after labels
   and overrides are ready. Fix failures, rerun gates, and only then enable
   rubric approval and scoring gates.
6. Implement weight fitting only after at least 150 human-labeled samples, then
   rerun the gates.
7. Preserve the original commit condition: no commit until all intended spec
   steps are complete and validated.
8. F6 is paused at the user's request. Resume only after the user creates the
   current PR and asks to continue.

## Validation baseline

Latest scoring validation run on 2026-12-02:

- `python -m pytest server\tests -q` — passed, 56 tests. Existing pytest
  asyncio/AnyIO deprecation warnings remain.
- `npm --prefix extension run typecheck` — passed.
- `npm --prefix extension test` — passed, 7 tests; rebuilds the extension.
- `npm test` — passed, 11 tests.
- `git diff --check` — passed.
- No live provider/golden run: labels and override slugs are missing.
- 2026-12-03 logging verification: `server\tests\test_analyze.py` passed 15
  tests; provider diagnostics tests passed 3; Python compile and
  `git diff --check` passed. Full server suite: 70 passed, 2 existing scoring
  expectation failures (`test_pipeline_runs_directly_with_fakes_and_never_sends_comment_text`,
  `test_pipeline_uses_one_targeted_escalation_call`).

## Session log

### 2026-12-03 — F6 paused at user request

- Read the MVP F6 section, UI design, current server/extension contract, and
  project handoff before outlining the work.
- User requested that F6 wait until they commit the current changes and create
  a PR. Removed the unapproved design draft; no implementation plan or product
  code was created.
- Resume only after the user confirms the PR is ready and asks to continue.
- No validation run.

### 2026-12-03 — analysis request diagnostics

- Added correlated JSON INFO events covering request receipt/validation,
  scoring pipeline stages, provider calls, result validation, and response
  preparation. Server logger now emits INFO events by default.
- Logged metadata only. Source code, prompt text, model output, and provider
  secrets remain excluded. Response preparation cannot confirm client receipt.
- Added lifecycle/provider redaction tests and README guidance.
- Validation: focused analysis/provider tests passed; full server suite reported
  70 passed and 2 scoring expectation failures, unchanged scoring logic.

### 2026-12-02 — F5 review scheduling, phase 1/3

- Updated extension review storage so any of the three scores at or below the
  adjustable threshold triggers or resets a review, and all scores above the
  threshold advance an existing review through the fixed 1, 3, 7, and 21-day
  ladder. Removed the confidence gate because F5 defines score values as the
  trigger.
- Added focused storage tests for adjustable-threshold equality, confidence-
  independent scheduling and advancement, all fixed intervals, and low-score
  reset.
- Validation passed: `npm --prefix extension test` (10/10 tests, including
  extension build), `npm --prefix extension run typecheck`, and
  `git diff --check`.
- No panel UI, end-to-end/privacy checks, or commit in this phase.
- Next: complete F5 phase 2/3 (panel UI), followed by phase 3/3
  (end-to-end/privacy checks).

### 2026-12-02 — scoring specification progress update

- Continued implementation on `feat-fix/scoring-spec`; branch remains
  uncommitted. Preserved the pre-existing untracked `SCORING_SPEC.md`.
- Refined static findings for C++ qualified call names/debug output and string
  concatenation hidden costs.
- Hardened golden-harness resume: progress fingerprints include labeled input,
  rubric/prompt versions, model, and provider URL. Existing progress with a
  different fingerprint now fails instead of mixing runs.
- Added resume tests for matching progress and model mismatch.
- Validation passed: server tests 56/56; extension typecheck; extension tests
  7/7; root tests 11/11; `git diff --check`.
- Still blocked from full completion by missing 10 override slugs and 40
  human-labeled gold samples. No gates run, no approval enabled, and no commit
  created. Weight fitting remains gated on 150 labels.
- Next: obtain intended slugs and human labels, run five live golden and
  metamorphic passes, fix any failed gates, then revisit the commit condition.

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

### 2026-12-03 — Git branch and PR readiness review

- GitHub has only the `main` branch and no open or closed PRs were found.
- Local `main` (`4fef627`) is five commits ahead of `origin/main`. The local
  branches `feat/validate-leetcode-e3` and `feat-fix/scoring-spec` both point
  to `8e062f6`; each is six commits ahead of `origin/main`. Only
  `feat-fix/scoring-spec` has a worktree, so its dirty changes are not a
  separate branch-specific diff.
- There is one unique committed PR candidate: the feature tip, 21 files,
  891 insertions, and 89 deletions relative to `origin/main`. It already
  contains the five commits on local `main`; opening two PRs would duplicate
  that history.
- The current worktree has 19 modified tracked files and 23 untracked files.
  These edits are not part of the committed candidate and cannot be pushed
  until intentionally committed.
- Existing readiness blockers remain: the latest full server run logged
  70 passed and 2 scoring expectation failures; the 10 ladder override slugs
  and 40 human-labeled gold samples are still missing. No tests were run for
  this read-only Git review.
- The requested source-diff reviewer did not start because its runtime
  rejected the configured model. This entry records branch/PR readiness, not
  a source-level review of every diff. No branch was pushed and no PR created.
- F6 remains paused until the user finishes the current PR work and asks to
  resume.

### 2026-12-03 — PR decomposition recommendation

- Separate by behavior: E3 extension integration; Groq analysis/schema
  reliability; analysis diagnostics; F5 review scheduling; scoring pipeline.
- These are candidate boundaries, not prepared branches. The two feature refs
  still share one tip, and all uncommitted work remains in one worktree.
- F5 needs its remaining UI/privacy validation. Scoring remains blocked by
  missing ladder slugs and gold labels plus two logged test failures.
- No branches changed, commits made, pushes sent, or PRs created.
- The user provided Flask access logs showing `POST /api/v1/analyze` returning
  HTTP 503. The app's 503 gate is `rubric_review_required` when
  `RUBRIC_APPROVED` is false; `server/config.py` loads `server/.env`. The server
  is running, so `extension/dist` is not the cause. Review `server/prompts.py`,
  approve the rubric, set `RUBRIC_APPROVED=true`, and restart Flask before
  retrying. No `.env` values were read.
- No live browser check or source change was performed. Continue after the user
  reloads the unpacked extension and shares the redacted request shape/result.

### 2026-12-03 — five-PR split guide

- Created [PR_SPLIT_GUIDE.md](./PR_SPLIT_GUIDE.md) with backup, stacked branch,
  selective staging, commit, push, and PR commands.
- Commands do not change branches or publish anything until the user runs them.
- No tests run; documentation only.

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
