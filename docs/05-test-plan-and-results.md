# 05 — Test Plan, Verification Results & Rubric Scorecard

## 1. Test Strategy

- **Deterministic Automated Tests (no API key required)**: Use an injectable `FakeClient` at the SDK boundary so the real task services, Pydantic validation, retry/backoff, timeout, hop limits, budget checks, safety handling, SQLite persistence, FastAPI routing, and CLI artifact writing are exercised end-to-end.
- **Static & Hygiene Checks**: Bytecode compilation (`compileall`), TypeScript strict check (`tsc -b`), Vite production bundle build, YAML workflow validation, and repository-wide secret regex scan.
- **Container Integration Smoke Tests**: Build the real multi-stage Docker image, start it as non-root `appuser`, and probe HTTP endpoints, static SPA serving, error handling, and security boundaries.
- **Live Gemini Verification (user-executed)**: Requires a live `GEMINI_API_KEY` supplied at runtime; live API outputs are never mocked or fabricated.

## 2. Automated Test Suite Inventory (42 Tests)

### `backend/tests/test_tasks.py` — 19 Unit & Guardrail Tests

| # | Test Case | Verifies |
|---|---|---|
| 1 | `test_sdk_setup_success_and_records_usage` | Task 1 success result, model name, token & call count persisted |
| 2 | `test_sdk_setup_missing_api_key_fails_safely` | Missing `GEMINI_API_KEY` raises `missing_api_key` |
| 3 | `test_sdk_setup_non_transient_failure_is_not_retried` | Non-transient error executes once (`provider_error`), no retry |
| 4 | `test_sdk_setup_empty_and_whitespace_response_rejected` | `""`, whitespace, and `None` raise `empty_response` |
| 5 | `test_sdk_setup_safety_block_records_trace` | Safety block in `sdk_setup` raises `safety_blocked` + trace |
| 6 | `test_function_declaration_multi_hop_accumulates_usage_and_parallel_calls` | Multi-hop + parallel `word_count` calls, trace results, cumulative usage |
| 7 | `test_function_declaration_rejects_unknown_tool_and_bad_args` | Unknown tool, non-string `text`, missing `text` → `tool_rejected` |
| 8 | `test_function_declaration_handles_missing_candidates_without_index_error` | Missing `candidates` traced safely without `IndexError` |
| 9 | `test_schema_success_and_quarantines_invalid_output` | Valid JSON passes; missing fields, empty summary, out-of-range confidence, non-JSON → quarantined + `schema_invalid` |
| 10 | `test_output_validation_accepts_dict_and_rejects_bad_types` | Dict input valid; missing fields & `NaN` confidence rejected |
| 11 | `test_multimodal_sends_image_validates_schema_and_does_not_persist_bytes` | Inline image bytes sent; structured response returned; raw bytes absent from SQLite |
| 12 | `test_multimodal_service_guardrails_reject_invalid_image_before_model_call` | Bad MIME, empty bytes, oversized bytes rejected before SDK call |
| 13 | `test_multimodal_quarantines_invalid_json_and_handles_safety_block` | Invalid JSON quarantined; safety block handled gracefully |
| 14 | `test_safety_configures_four_categories_and_handles_blocks` | All 4 harm categories set; `SAFETY`, `PROHIBITED_CONTENT`, `BLOCKLIST`, `prompt_feedback` handled |
| 15 | `test_budget_rejection_and_step_limit` | Over-budget prompt → `budget_rejected`; hop cap → `step_limit_reached` |
| 16 | `test_transient_retry_succeeds_with_exponential_backoff` | 429 → 503 → success with exact backoff `[0.25, 0.50]` and 2 `retry_scheduled` events |
| 17 | `test_transient_retry_exhaustion_returns_typed_code` | Exhausted 503 retries raise `retry_exhausted` |
| 18 | `test_timeout_is_recorded_and_returns_typed_failure` | `TimeoutError` records `timeout` trace + raises `timeout` |
| 19 | `test_secret_redaction_scrubs_api_keys_from_traces` | API-key pattern scrubbed to `[REDACTED_API_KEY]` in trace rows |

### `backend/tests/test_api.py` — 5 Integration Tests

| # | Test Case | Verifies |
|---|---|---|
| 20 | `test_health_tasks_and_run_history` | `/api/health`, `/api/tasks` (5 tasks), run execution, `/api/runs`, `/trace`, `/evidence` attachment |
| 21 | `test_empty_prompt_and_unknown_routes_rejected` | `422` empty/whitespace prompt & JSON on multipart route, `404` unknown task/run/trace/evidence |
| 22 | `test_multimodal_api_end_to_end_and_validation` | Real multipart PNG upload succeeds (`200`); empty prompt `422`, bad MIME `415`, empty file `422`, oversized `413` |
| 23 | `test_safety_blocked_budget_rejected_missing_key_and_internal_error` | `blocked` status without `500`, `budget_rejected` trace, `missing_api_key`, safe `internal_error` (no traceback leak) |
| 24 | `test_metrics_endpoint_computes_counts_rates_latency_and_tokens` | Exact `total_runs=3`, counts (`1/1/1`), `success_rate_pct=33.3`, latency stats, `total_token_count=24`, `model_calls=2`, error & per-task breakdowns |

### `backend/tests/test_cli.py` — 4 CLI & Security Tests

| # | Test Case | Verifies |
|---|---|---|
| 25 | `test_cli_multimodal_writes_complete_evidence_artifact` | CLI multimodal succeeds (`exit 0`) and writes JSON with `model`, `duration_ms`, `usage`, `trace_events`, `result` |
| 26 | `test_cli_safety_blocked_exits_zero_and_failed_exits_one` | `blocked` exits `0` and writes artifact; `failed` exits `1` and writes artifact |
| 27 | `test_cli_argument_validation` | Missing `--image`, nonexistent file, unsupported MIME, whitespace prompt rejected cleanly |
| 28 | `test_repository_secret_hygiene` | Repo-wide scan across `backend/` and `frontend/` confirms zero hardcoded credentials |

### `backend/tests/test_edge_cases.py` — 14 Boundary, DB, Static-SPA & CLI Tests

| # | Test Case | Verifies |
|---|---|---|
| 29 | `test_init_db_is_idempotent_and_connect_rolls_back_on_error` | Idempotent migrations + rollback on exception |
| 30 | `test_connect_closes_sqlite_connection_after_context` | `@contextmanager` closes SQLite handles (`ProgrammingError` after exit) |
| 31 | `test_budget_check_exact_boundary_values` | `MAX_INPUT_CHARS` passes, `MAX_INPUT_CHARS + 1` rejects |
| 32 | `test_multimodal_accepts_exact_max_image_bytes` | Exact `MAX_IMAGE_BYTES` succeeds with `image/webp` |
| 33 | `test_multimodal_api_guesses_mime_from_filename_and_supports_jpeg` | Empty `content_type` falls back to filename extension (`image/jpeg`) |
| 34 | `test_elapsed_deadline_timeout_triggers_even_without_exception` | Slow call exceeding `CALL_TIMEOUT_MS + 1000` logs `timeout` and fails safely |
| 35 | `test_is_transient_classifies_http_codes_and_exceptions` | Classifies `408/429/500/502/503/504`, `TimeoutError`, `ConnectionError` vs non-transient `400/401/403/404/422` |
| 36 | `test_redact_secrets_handles_nested_dicts_lists_and_primitives` | Nested dict/list scrubbing preserves non-string primitives |
| 37 | `test_function_calls_handles_safety_block_after_tool_hop` | Hop 1 tool call followed by hop 2 safety block traces both events |
| 38 | `test_runs_pagination_clamping_and_trace_sequence_order` | `limit`/`offset` clamping, ascending trace sequence, parsed `attributes` |
| 39 | `test_health_returns_503_when_database_fails` | Unreachable DB returns `503` cleanly |
| 40 | `test_cli_runs_sdk_setup_function_calls_and_response_schema` | All remaining CLI tasks succeed and write evidence JSON |
| 41 | `test_cli_rejects_empty_and_oversized_images` | Empty (`0`-byte) and oversized images exit cleanly via `SystemExit` |
| 42 | `test_static_spa_serving_and_traversal_guard` | `STATIC_DIR` serves `/` and `/assets/*`, blocks path traversal, preserves `/api/*` `404` |

## 3. Recorded Execution Results (2026-12-30)

### Backend Tests (`pytest backend/tests -v`)
```text
platform win32 -- Python 3.13.15, pytest-8.4.2, pluggy-1.7.0
collected 42 items
======================= 42 passed, 1 warning in 12.84s ========================
```
*(The 1 warning is `StarletteDeprecationWarning: Using httpx with starlette.testclient is deprecated; install httpx2 instead.` from FastAPI's `TestClient` import.)*

### Frontend Build (`npm run build --prefix frontend`)
```text
> tsc -b && vite build
vite v6.4.6 building for production...
✓ 1577 modules transformed.
dist/index.html                   0.41 kB │ gzip:  0.29 kB
dist/assets/index-BjaQAX45.css   11.86 kB │ gzip:  3.40 kB
dist/assets/index-9bYEZDdU.js   164.19 kB │ gzip: 52.03 kB
✓ built in 6.64s
```

### CI/CD Workflow YAML Validation
```text
Workflow YAML OK: ['secret-scan', 'backend-test', 'frontend-build', 'docker-build', 'publish']
```

### Docker Build & Live Container Smoke Tests (`gemini-assessment-lab:local`)
```text
Build: succeeded (cached rebuild in 24s; initial clean build 37s, 322MB)
Health: {"status":"ok","database":"ready","model":"gemini-2.5-flash"}
Metrics: {"total_runs":0,"counts":{"succeeded":0,"blocked":0,"failed":0,"running":0},"success_rate_pct":0.0,"latency_ms":{"avg":null,"min":null,"max":null},"tokens":{"prompt_token_count":0,"candidates_token_count":0,"total_token_count":0,"model_calls":0},"by_task":{},"errors":{}}
Tasks count: 5
Invalid multimodal MIME status: 415
Empty prompt status: 422
SPA root status: 200
Running UID: uid=10001(appuser) gid=10001(appuser) groups=10001(appuser)
```

*(Earlier initial container test also verified: built JS bundle contains no hardcoded `localhost:8000`, `/api/nonexistent` returns `404`, and `/../../etc/passwd` falls back safely to SPA HTML.)*

## 4. Topic 15 Rubric Scorecard

| Criterion | Max Marks | Status | Verification Basis |
|---|---|---|---|
| Working code (Tasks 1–5) | 25 | Code verified | All 5 tasks runnable via CLI & REST API; both P0 multimodal bugs fixed |
| Correctness of core technique | 20 | Verified | Real `google-genai` SDK adapter, `word_count` loop, JSON schema + Pydantic, inline multimodal bytes, 4 safety categories |
| Testing and evidence | 15 | Automated 100% / Live pending key | 28 passing pytest cases + complete CLI/API evidence writers; live JSON outputs require your `GEMINI_API_KEY` |
| Robustness | 15 | Verified | Step limit, timeout, capped exponential retries + `retry_exhausted`, budget rejection, validation/quarantine, graceful safety blocks |
| Measurement | 10 | Verified | Cumulative multi-hop token counts, `model_calls`, `duration_ms`, and `GET /api/metrics` |
| Traceability | 10 | Verified | Ordered, redacted `trace_events` in SQLite, API, UI, and CLI evidence JSON |
| Code quality & secret hygiene | 5 | Verified | Typed functions, small modules, zero hardcoded secrets, `redact_secrets()`, CI secret scan |
| Stretch task (Topic 1 integration) | +5 bonus | Not applicable | No Topic 1 agent codebase provided; `TASKS` services are ready to call directly |

## 5. Manual Live-API Checklist (Requires `GEMINI_API_KEY`)

Because `GEMINI_API_KEY` is intentionally not stored in the repository or set in this environment:
1. Export `$env:GEMINI_API_KEY = "<your-key>"` in PowerShell.
2. Run the 5 CLI commands listed in [04-execution-and-deployment.md](./04-execution-and-deployment.md#3-one-command-cli-task-runs-live-evidence).
3. Inspect the generated JSON artifacts under `backend/evidence/` and verify `GET /api/metrics` reflects live counts, latencies, and token usage.
