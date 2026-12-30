# 03 — Implementation Details

## Five Topic 15 Tasks (`backend/app/tasks.py`)

All five tasks share a unified calling contract: `(prompt: str, rec: RunRecorder, ..., client: Any = None) -> dict[str, Any]`. Passing `client=None` in production creates the real `google-genai` client via `core.create_client()`; passing a fake client in tests enables deterministic unit testing without weakening live code.

### Task 1 — SDK Setup (`sdk_setup`)
- Calls `budget_check(prompt, rec)` before any SDK call.
- Initializes `genai.Client(api_key=os.environ["GEMINI_API_KEY"], http_options=types.HttpOptions(timeout=CALL_TIMEOUT_MS))`.
- Calls `generate()` with `GenerateContentConfig(temperature=0.2)`.
- Checks `ensure_not_blocked(response, rec)` and validates non-empty text via `text_of(response)`.
- Returns `{"text": ..., "model": MODEL}`.

### Task 2 — Function Declarations (`function_calls`)
- Declares `word_count(text: string)` via `types.FunctionDeclaration`.
- Loops `for hop in range(1, MAX_HOPS + 1)` calling `generate()` with conversation `contents`.
- When no `function_calls` are returned: checks safety block and returns `{"text": ..., "hops": hop, "tool_calls": tool_count}`.
- When `function_calls` are returned:
  - Guards against missing/empty `candidates` (`provider_malformed_response` trace + `TaskFailure("provider_error")`).
  - Strictly validates allowlist (`name == "word_count"`) and argument type (`isinstance(args.get("text"), str)`); rejects anything else with `tool_rejected`.
  - Executes `{"count": len(args["text"].split())}` (handles parallel calls in a single turn), emits `tool_executed` trace event, appends `types.Part.from_function_response(...)`, and continues loop.
- If loop finishes without a final text response: emits `step_limit_reached` trace event and raises `TaskFailure("step_limit_reached")`.

### Task 3 — Response Schema (`response_schema`)
- Enforces JSON schema mode via `GenerateContentConfig(response_mime_type="application/json", response_schema=schema)` with required fields `summary` (`STRING`), `key_points` (`ARRAY<STRING>`), and `confidence` (`NUMBER`).
- Validates parsed output through `StructuredAnswer` (`summary: str = Field(min_length=1)`, `key_points: list[str]`, `confidence: float = Field(ge=0, le=1, allow_inf_nan=False)`).
- Any parse or validation error emits `output_quarantined` and raises `TaskFailure("schema_invalid")` — unvalidated output is never returned.

### Task 4 — Multimodal (`multimodal`)
- Uniform signature: `multimodal(prompt, rec, image_bytes, mime_type, client=None)`.
- Service-layer validation before any model call:
  - `mime_type` must be in `{"image/png", "image/jpeg", "image/webp", "image/gif"}`.
  - `image_bytes` must be non-empty and `<= MAX_IMAGE_BYTES` (default 8 MB).
  - Failures trace `image_rejected` and raise `TaskFailure("invalid_image")`.
- Sends `types.Part.from_bytes(data=image_bytes, mime_type=mime_type)` inline in memory (never written to SQLite).
- Records safe metadata only (`image_attached` with `mime_type` and `bytes`).
- Enforces the same JSON response schema, `ensure_not_blocked()`, and `validate_answer()` pipeline as Task 3.

### Task 5 — Safety Settings (`safety`)
- Configures all four Gemini harm categories with `BLOCK_MEDIUM_AND_ABOVE`:
  - `HARM_CATEGORY_HARASSMENT`
  - `HARM_CATEGORY_HATE_SPEECH`
  - `HARM_CATEGORY_SEXUALLY_EXPLICIT`
  - `HARM_CATEGORY_DANGEROUS_CONTENT`
- `block_reason()` checks candidate `finish_reason` (`SAFETY`, `PROHIBITED_CONTENT`, `BLOCKLIST`, `SPII`) and `prompt_feedback.block_reason` (even when `candidates` is empty).
- Blocked responses emit `safety_blocked` trace event with `provider_reason` and return structured `status: "blocked"` (HTTP `200`, CLI exit code `0`) without crashing.

## Shared Execution Engine (`backend/app/core.py`)

- **Cumulative Usage Measurement**: `RunRecorder.record_usage(usage)` increments `model_calls` and sums `prompt_token_count`, `candidates_token_count`, and `total_token_count` across all hops of a run.
- **Retry & Timeout Logic**: `generate()` catches timeout exceptions immediately (`timeout` trace + `TaskFailure("timeout")`), refuses to retry non-transient errors (`provider_error`), retries transient errors (`408`, `429`, `500`, `502`, `503`, `504`, `ConnectionError`) with jittered exponential backoff `min(0.25 * 2^(attempt-1) + random()*0.15, 2.0)`, and raises `retry_exhausted` if all `MAX_ATTEMPTS` fail.
- **Secret Redaction**: `redact_secrets()` recursively replaces `AIza[0-9A-Za-z_-]{20,}` patterns with `[REDACTED_API_KEY]` across trace events, stored results, CLI artifacts, and evidence downloads.
- **Database Migrations**: `init_db()` tracks applied versions in `schema_migrations` and executes numbered `[0-9]*.sql` files under `backend/migrations/`.

## FastAPI Layer (`backend/app/main.py`)

- **Route Ordering**: `POST /api/runs/multimodal` is registered **before** `POST /api/runs/{task}` so multipart binary uploads are never shadowed by the JSON task route.
- **Error Envelope**: `execute()` maps `TaskFailure` to `{run_id, task, status, result, error, trace_summary}` with `status="blocked"` for `safety_blocked` and `"failed"` otherwise. Unexpected exceptions return a redacted `internal_error` envelope with no raw stack trace.
- **Metrics (`GET /api/metrics`)**: Computes `total_runs`, status `counts`, `success_rate_pct`, `latency_ms` (`avg`, `min`, `max`), aggregated `tokens`, `by_task`, and `errors` directly from SQLite.
- **Evidence Download (`GET /api/runs/{run_id}/evidence`)**: Returns redacted `{run + trace_events}` with `Content-Disposition: attachment; filename="evidence-<id>.json"`.
- **Same-Origin SPA Serving**: When `STATIC_DIR` points to an existing build directory, mounts `/assets` and serves `index.html` fallback for non-API routes with path-traversal protection.

## Frontend (`frontend/src/App.tsx`)

- Polls `/api/health`, `/api/tasks`, `/api/runs?limit=12`, and `/api/metrics` every 12 seconds and displays the live backend model name.
- Renders a 5-card **Metrics strip** (`TOTAL RUNS`, `SUCCESS RATE`, `AVG LATENCY`, `MODEL CALLS`, `TOTAL TOKENS`) fed directly by `/api/metrics`, plus a one-click **Evidence** download link (`/api/runs/{run_id}/evidence`) inside the Execution Output panel.
- Uses `import.meta.env.VITE_API_URL ?? 'http://localhost:8000'` so Docker builds with `VITE_API_URL=""` use same-origin API calls while local dev defaults to `http://localhost:8000`.
- Supports `Ctrl+Enter` / `Cmd+Enter` prompt submission, multipart image selection for multimodal runs, full ordered trace event display, and run history inspection.
- `frontend/tsconfig.json` pins `"typeRoots": ["./node_modules/@types"]` to prevent parent-directory `@types` resolution issues.

## Key QA Defects Resolved

1. **Multimodal signature mismatch (P0)**: `multimodal()` had `rec` as arg 4 while `main.py` and `cli.py` passed `rec` as arg 2 + `image_bytes` as kwarg (`TypeError`). Fixed to uniform `(prompt, rec, image_bytes, mime_type, client=None)`.
2. **Shadowed FastAPI route (P0)**: `/api/runs/{task}` was registered before `/api/runs/multimodal`, causing `500 UnicodeDecodeError` on binary PNG uploads. Fixed route order.
3. **Token overwrite bug (P1)**: `rec.usage` overwrote instead of accumulating across multi-hop calls. Fixed with `record_usage()`.
4. **Dead `retry_exhausted` code path (P1)**: Transient exhaustion previously raised `provider_error`. Now raises `retry_exhausted`.
5. **Missing service-layer multimodal checks (P1)**: Added MIME/size/empty validation inside `tasks.multimodal()`.
6. **Incomplete safety/redaction checks (P1/P2)**: Added `block_reason()`/`ensure_not_blocked()`, `redact_secrets()`, empty `candidates` guard, strict `StructuredAnswer` constraints, `GET /api/metrics`, and `GET /api/runs/{id}/evidence`.
7. **Frontend polish fixes (P2)**: Moved Refresh `onClick` from `<RefreshCw>` SVG to `<button>`, removed `.slice(-6)` trace truncation, wired `Ctrl/Cmd+Enter`, and displayed live model name.
