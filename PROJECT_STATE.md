# Project state and handoff log

Last reviewed: 2026-11-29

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
- The live extension's LeetCode `submissionDetails` GraphQL request is explicitly
  marked **TEST FIRST** in the spec. Its `Int!` ID type, CSRF behavior, query
  shape, and Accepted status have not been verified in a real authenticated
  browser session in this review.
- Live end-to-end checks, production deployment, and product-policy/privacy
  review remain outstanding.

### Worktree caution at review time

Pre-existing user changes were present and must be preserved:

- Modified `.env.example`
- Deleted `services/get_code.py`

Do not restore, overwrite, or attribute these to a later task unless the user
explicitly asks.

## Next work

1. Configure the extension's Flask service through `server/.env` (copied from
   `server/.env.example`), not the root `.env.example`. Keep the Groq key
   server-side; rotate any key that was placed in a sample file. Review the
   rubric before setting `RUBRIC_APPROVED=true`.
2. **Unblock and complete the live E3 browser check before relying on the
   LeetCode code-fetch integration.** Use an authenticated LeetCode session with
   the extension loaded. The user must initiate the extension's Analyze action
   for an accepted submission; do not independently fetch or transmit solution
   code. Verify the actual GraphQL query/variables, large submission-ID handling,
   CSRF requirement, and returned status. Record observed results here.
3. Make only the code changes justified by that observation, with focused tests.
   If the live request fails or differs, stop and report the evidence rather
   than guessing.
4. Then continue the extension manual-test checklist and the remaining product
   launch gates in the specs.

At this review, Chrome had only a YouTube window open and no LeetCode tab, so
step 1 could not be performed. The user will test the full flow after this
implementation; resume the live check only when they provide the authenticated
browser state and initiate Analyze. No live LeetCode or Groq request was made
during this review.

## Validation baseline

Commands run on 2026-11-29:

- `npm test` — passed, 11 tests.
- `npm --prefix extension run typecheck` — passed.
- `npm --prefix extension test` — passed, 7 tests; rebuilds the extension.
- `python -m pytest server\tests -q` — passed, 18 tests. Pytest emitted an
  existing `pytest-asyncio` fixture-loop-scope deprecation warning.

## Session log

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
