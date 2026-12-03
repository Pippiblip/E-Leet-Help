# Analysis failure debug trail

Last updated: 2026-11-30

Purpose: keep proven checks and unresolved causes in one place. Read this
before repeating browser or server tests.

## Current finding

The 404 for retired `llama-3.3-70b-versatile` was fixed by setting
`LLM_MODEL=openai/gpt-oss-120b`. The latest attempt now logs
`Groq response rejected reason=invalid_schema detail=complexity:model_type,suggested:model_type`.

Groq is now returning a response. LeetCode lookup, submission metadata, key
authentication, and model availability are not the current failure path. The
`model_type` errors mean Pydantic expected objects for `complexity` and
`suggested`, but received different JSON types. Previous JSON-object mode
guaranteed JSON syntax only; it did not constrain nested field types. Switched
the request to Groq strict JSON Schema mode generated from `AnalyzeResponse`.
The change is not live-verified yet.

## Confirmed paths

| Path | Evidence | Result |
|---|---|---|
| Extension to Flask | User supplied Flask access logs for `POST /api/v1/analyze` | Flask receives the analysis request; localhost connection and extension bundle are not the current 502 cause. |
| Flask request contract | `server/app.py` returns 400/413 for malformed or oversized input before the provider call; 502 `llm_failed` is emitted in the provider/output-validation path. | With the current app version, required request fields passed validation and rubric gate. |
| LeetCode page submission details | User captured page-load `submissionDetails`, variable `$submissionId: ID!`, `submissionIdV2`, HTTP 200, string ID, and `statusCode: 10`. | LeetCode page request works for the captured accepted submission and large ID. This is not a capture of the extension's own GraphQL request. |
| Flask import | From repository root, `python -c "import server.app"` and both Flask `routes` commands succeeded in this environment. | App module can import from repository root here. |
| Extension build | `npm run build` succeeded; generated `extension/dist` files. | Build output exists; it cannot cause Flask's provider-stage 502. |
| Groq model 404 | User supplied `NotFoundError status_code=404`; safe `.env` model-line check showed retired `llama-3.3-70b-versatile`. | Fixed by changing `server/.env` to `openai/gpt-oss-120b`. |
| Groq response shape | User supplied `detail=complexity:model_type,suggested:model_type`. | Two nested fields were not objects. Strict JSON Schema now constrains provider output to the response schema. |
| Groq strict schema support | Groq docs list `openai/gpt-oss-120b` as supporting strict JSON Schema. | Request now uses that mode; a live retry must confirm the complete API path. |
| Version alignment | The system prompt changed and now requests the nested object structure explicitly. | Bumped rubric version to v3 in Flask and extension; old v1/v2 results no longer act as compatible baselines. |

## Paths not yet resolved

- **Strict-schema request acceptance and response:** not yet confirmed live.
- **Extension's own E3 request:** its query and headers were not separately
  captured. The page-load request works; the extension reached a Flask
  provider-stage failure on the reported attempt, but that does not prove every
  E3 detail.
- **Running server version:** not confirmed after the diagnostic code changed.
  An old Flask process will not emit the new diagnostic lines.

## Do not repeat

- Do not rebuild `extension/dist` to investigate this provider-stage 502; the
  previous build succeeded and Flask receives the request.
- Do not retest Flask import unless the startup error returns; import and route
  discovery succeeded from the repository root.
- Do not repeat page-load E3 inspection for this 502; the captured page query
  returned an accepted submission. Capture the extension's own request only if
  an E3-specific failure appears.
- Do not inspect or share `.env`, provider keys, submitted code, complete
  provider responses, cookies, or CSRF token values.

## Next action

Reload the unpacked extension from `extension\dist` because it was rebuilt with
rubric v3. Restart Flask from the repository root to load strict JSON Schema
mode. Click Analyze once. If it fails, share only the matching safe
`Groq request failed` or `Groq response rejected` line.

Do not share access tokens, `.env` values, response bodies, prompts, or source
code. The current content-script console diagnostic includes `submission_id`;
redact that value before sharing the line.
