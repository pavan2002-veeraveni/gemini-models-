# Gemini Assessment Lab — Complete Project Document

> **Assessment**: Topic 15 — Implement Gemini Models in Code (Google GenAI SDK, Multimodality, Function Declarations)
> **Repository**: https://github.com/pavan2002-veeraveni/gemini-models- (`main` @ `5c3dfc5`)
> **Production Deployment**: https://gemini-assessment-lab.vercel.app
> **CI/CD Latest Run**: https://github.com/pavan2002-veeraveni/gemini-models-/actions/runs/52779355064 (`success`)
> **Document Date**: 2026-12-30

All statements below describe the repository **as implemented and verified at commit `5c3dfc5`**. Unverified, incomplete, or externally blocked items are explicitly marked.

---

## 1. Project Overview

### Purpose, Users, and Main Features

**Gemini Assessment Lab** is a full-stack web application and CLI workbench built for **Topic 15 — Implement Gemini Models in Code**. It demonstrates Google's official `google-genai` Python SDK across five required assessment mechanisms while enforcing execution guardrails, persisting redacted run traces and measurements in SQLite, and providing a clean web interface for submission and review.

- **Target users**:
  - **Student / developer**: runs the five tasks via CLI or web UI, inspects traces, downloads JSON evidence, and validates behavior with automated tests.
  - **Assessor / technical reviewer**: inspects real SDK integration, guardrail enforcement, trace logs, measurements, CI/CD checks, and deployed endpoints.
- **Main features implemented**:
  - Five runnable Python task services sharing one execution engine: `sdk-setup`, `function-calls`, `response-schema`, `multimodal`, and `safety`.
  - Uniform CLI runner ([backend/app/cli.py](../backend/app/cli.py)) producing redacted JSON evidence artifacts in `backend/evidence/`.
  - FastAPI REST API ([backend/app/main.py](../backend/app/main.py)) exposing task execution, run history, ordered trace retrieval, downloadable evidence JSON, and aggregated metrics.
  - React + TypeScript + Vite SPA ([frontend/src/App.tsx](../frontend/src/App.tsx)) with live backend status, model badge, task runner, multipart image upload, full trace viewer, 5-card metrics strip, run history replay, and one-click evidence downloads.
  - Multi-stage non-root [Dockerfile](../Dockerfile), 5-job GitHub Actions workflow ([.github/workflows/ci-cd.yml](../.github/workflows/ci-cd.yml)) publishing to GHCR, and atomic [vercel.json](../vercel.json) deployment via Vercel Services (Beta).

### Scope and Key Assumptions

- **In scope**: All five core Topic 15 tasks, all six guardrail controls (step limit, timeout, retry/backoff, input budget, output validation, secret hygiene), structured SQLite tracing, aggregated measurement API/UI, automated tests (42 pytest cases), Docker packaging, GitHub Actions CI/CD, and Vercel deployment.
- **Out of scope / externally blocked**:
  - **Live Gemini API evidence artifacts (`backend/evidence/*.json`)**: `GEMINI_API_KEY` is intentionally not stored in the repository or set in the build/verification environment; live calls return a safe `missing_api_key` error until the operator supplies a real key.
  - **Bonus stretch task (Topic 1 agent-loop integration)**: No Topic 1 codebase was supplied in this workspace; task services are exposed via `TASKS` in [backend/app/tasks.py](../backend/app/tasks.py) as directly callable functions.
  - **Video demo (Loom/YouTube)**: Not created or present in the repository.
- **Key assumptions**:
  - Python 3.10+ (`3.13.15` used locally, `3.12-slim` in Docker) and Node.js 18+ (`24.13.0` locally, `22-alpine` in Docker).
  - Single-user assessment deployment using SQLite (`backend/assessment.db` locally, `/app/data/assessment.db` in Docker, ephemeral `/tmp/assessment.db` on Vercel serverless).

---

## 2. Requirements and Acceptance Criteria

| Assessment Requirement | Implementation Location | Evidence / Status |
|---|---|---|
| **Task 1 — SDK setup (15 marks)**: `google-genai` client, model config, env-only key | `create_client()` in [backend/app/core.py](../backend/app/core.py), `sdk_setup()` in [backend/app/tasks.py](../backend/app/tasks.py) | Tested (5 unit tests in [test_tasks.py](../backend/tests/test_tasks.py) + CLI test in [test_edge_cases.py](../backend/tests/test_edge_cases.py)); live API output **pending `GEMINI_API_KEY`** |
| **Task 2 — Function declarations (20 marks)**: declare `word_count` tool, dispatch loop, parallel calls | `function_calls()` in [backend/app/tasks.py](../backend/app/tasks.py) | Tested (multi-hop + parallel calls, usage accumulation, unknown tool, bad args, missing `candidates`, hop-2 safety block, step limit); live API output **pending `GEMINI_API_KEY`** |
| **Task 3 — Response schema (20 marks)**: JSON schema mode + parsed-object validation | `response_schema()` in [backend/app/tasks.py](../backend/app/tasks.py), `StructuredAnswer` & `validate_answer()` in [backend/app/core.py](../backend/app/core.py) | Tested (valid JSON/dict, missing fields, empty `summary`, out-of-range/`NaN` confidence, malformed JSON, quarantine trace); live API output **pending `GEMINI_API_KEY`** |
| **Task 4 — Multimodal (25 marks)**: image + text input, structured extraction | `multimodal()` in [backend/app/tasks.py](../backend/app/tasks.py), `POST /api/runs/multimodal` in [backend/app/main.py](../backend/app/main.py), CLI `--image` in [backend/app/cli.py](../backend/app/cli.py) | Tested (service, multipart API, filename MIME guessing, `webp`/`jpeg`/`png`, exact size boundary, non-persistence of raw bytes, `413`/`415`/`422`); live API output **pending `GEMINI_API_KEY`** |
| **Task 5 — Safety settings (20 marks)**: 4 categories, non-crashing blocked response | `safety()` in [backend/app/tasks.py](../backend/app/tasks.py), `block_reason()` & `ensure_not_blocked()` in [backend/app/core.py](../backend/app/core.py) | Tested (`SAFETY`, `PROHIBITED_CONTENT`, `BLOCKLIST`, `prompt_feedback`, CLI exit `0` on `blocked`, API `status: "blocked"`); live API output **pending `GEMINI_API_KEY`** |
| **Strict function schema & safe dispatch** | `word_count` declaration (`required: ["text"]`), allowlist check `name != "word_count" or not isinstance(args.get("text"), str)` | Implemented; **partial**: `additionalProperties: false` is not set in declaration and unexpected extra keys in `args` are not explicitly rejected |
| **Recoverable error handling** | `TaskFailure` typed codes (`timeout`, `retry_exhausted`, `provider_error`, `budget_rejected`, `schema_invalid`, `tool_rejected`, `invalid_image`, `safety_blocked`, `missing_api_key`, `empty_response`, `step_limit_reached`) | Tested across all 4 test files; API maps unexpected errors to redacted `internal_error` |
| **Guardrail: Step limit** | `for hop in range(1, MAX_HOPS + 1)` (`GEMINI_MAX_HOPS=5`) | Verified in [test_tasks.py](../backend/tests/test_tasks.py) & [06-guardrail-evidence.md](./06-guardrail-evidence.md) |
| **Guardrail: Timeout** | `types.HttpOptions(timeout=CALL_TIMEOUT_MS)` + elapsed deadline guard + `TimeoutError` catch | Verified in ms against `google-genai 1.75.0`; both exception and elapsed overrun tested |
| **Guardrail: Retry / backoff** | Transient-only (`408/429/500/502/503/504/ConnectionError`), capped `MAX_ATTEMPTS=3`, jittered exponential backoff | Recovery (`[0.25, 0.50]`s with jitter=0) and exhaustion (`retry_exhausted`) tested |
| **Guardrail: Input / output budget** | Pre-call `budget_check()` (`GEMINI_MAX_INPUT_CHARS=12000`) | Input char/estimate check tested; **partial**: no SDK tokenizer count, no `max_output_tokens` cap |
| **Guardrail: Final-output validation** | `StructuredAnswer` Pydantic v2 (`min_length=1`, `0 <= confidence <= 1`, `allow_inf_nan=False`) | Invalid payloads quarantined (`output_quarantined`) and never returned |
| **Guardrail: Secret hygiene** | Env-only `GEMINI_API_KEY`, recursive `redact_secrets()`, CI regex scan, pytest hygiene test | `0` violations across `backend/` and `frontend/` |
| **Traceability** | `RunRecorder` writes ordered rows into SQLite `trace_events` | Verified in unit, API, CLI, and [06-guardrail-evidence.md](./06-guardrail-evidence.md) |
| **Measurement** | `RunRecorder.record_usage()` (cumulative across hops) + `GET /api/metrics` + UI metrics strip | Verified via `test_metrics_endpoint_computes_counts_rates_latency_and_tokens` and live API probes |
| **Submission deliverables** | Source code, tests, docs, CI/CD, GitHub repo, Vercel URL | **Complete** except live `GEMINI_API_KEY` artifacts and optional video demo |

---

## 3. Planning and Design

### Implementation Plan & Major Decisions

1. **Single source of truth for Gemini logic**: Both the HTTP API ([backend/app/main.py](../backend/app/main.py)) and CLI ([backend/app/cli.py](../backend/app/cli.py)) call the exact same `TASKS` functions in [backend/app/tasks.py](../backend/app/tasks.py) to prevent divergent client behavior.
2. **Injectable SDK client**: Every task accepts an optional `client: Any = None`. Production uses `core.create_client()` (real `google-genai` SDK reading `GEMINI_API_KEY` from env); automated tests inject deterministic fake clients without mocking or stubbing the application path.
3. **SQLite with numbered SQL migrations**: Chosen for zero-infrastructure local assessment execution while keeping schema SQL portable ([backend/migrations/001_init.sql](../backend/migrations/001_init.sql)). On Vercel, `DB_PATH` defaults to `/tmp/assessment.db` to work around read-only serverless filesystems.
4. **Synchronous request model**: Each task completes within `GEMINI_TIMEOUT_MS` (`20000` ms default), avoiding unnecessary queue/worker infrastructure.
5. **Dual deployment design**:
   - **Docker**: Single multi-stage [Dockerfile](../Dockerfile) where FastAPI serves both `/api/*` and the compiled Vite SPA from `/app/static` on port `8000` as non-root `appuser` (`uid=10001`).
   - **Vercel**: [vercel.json](../vercel.json) uses Vercel Services (Beta) to build `frontend` (Vite) and `backend` (FastAPI `app.main:app`) as one atomic deployment with same-origin routing.
6. **Alternatives considered (evidenced in repository/docs)**:
   - *SQLAlchemy/SQLModel vs stdlib `sqlite3`*: [gemini-assessment-context-and-master-prompt.md](./gemini-assessment-context-and-master-prompt.md) suggested either; the codebase uses stdlib `sqlite3` with a `@contextmanager` wrapper and explicit SQL migration file for minimal dependencies and full transparency.
   - *Separate nginx container vs FastAPI static serving*: Single-container FastAPI `StaticFiles` + SPA fallback avoided running multiple processes in one container or CORS drift.
   - *Hardcoded `localhost:8000` vs smart same-origin default*: [frontend/src/App.tsx](../frontend/src/App.tsx) defaults to `http://localhost:8000` on `localhost`/`127.0.0.1` and `""` (same-origin) elsewhere, supporting Docker, Vercel preview URLs, and production without extra env config.

### System Architecture Diagram

```mermaid
flowchart LR
    U["Student / Examiner"] -->|HTTPS| FE["React + Vite SPA (frontend/src/App.tsx)"]
    CLI["CLI Runner (backend/app/cli.py)"] --> TASKS["Task Services (backend/app/tasks.py)"]
    FE -->|"REST JSON / Multipart"| API["FastAPI App (backend/app/main.py)"]
    API --> TASKS
    TASKS --> CORE["Execution Controls (backend/app/core.py)"]
    CORE -->|"google-genai SDK (env key only)"| GM["Google Gemini API"]
    CORE --> DB[("SQLite (assessment.db / /tmp/assessment.db)")]
    CLI --> EV["Evidence JSON (backend/evidence/*.json)"]
    API -->|"GET /api/runs/{id}/evidence"| U
    API -->|"GET /api/metrics"| FE
```

### Request & Tool-Call Workflow Diagram

```mermaid
sequenceDiagram
    participant C as UI / CLI
    participant E as main.py / cli.py
    participant R as RunRecorder
    participant T as tasks.py
    participant G as core.generate()
    participant M as Gemini API
    participant DB as SQLite

    C->>E: Submit task + prompt (+ optional image)
    E->>R: __init__(task, prompt) [sha256 fingerprint]
    R->>DB: INSERT assessment_runs (status=running)
    E->>T: TASKS[task](prompt, rec, **extra)
    T->>G: budget_check() (+ image checks for multimodal)
    loop hop 1..MAX_HOPS (function-calls)
        loop attempt 1..MAX_ATTEMPTS
            T->>G: generate(contents, config)
            G->>R: trace(model_call_started)
            G->>M: models.generate_content(...)
            alt Transient error (408/429/5xx/ConnectionError)
                G->>R: trace(model_call_failed, retry_scheduled)
                G->>G: sleep(exponential backoff + jitter)
            else Timeout / Deadline overrun
                G->>R: trace(timeout)
                G-->>T: raise TaskFailure(timeout)
            else Response received
                G->>R: record_usage() + trace(model_call_completed)
            end
        end
        alt Function calls returned
            T->>T: Validate allowlist (word_count) & str(text)
            T->>R: trace(tool_executed)
            T->>T: Append model content + function_response parts
        end
    end
    T->>G: ensure_not_blocked(response, rec)
    T->>G: validate_answer() (schema / multimodal)
    T-->>E: Validated result dict
    E->>R: finish(status, result, error, usage)
    R->>DB: UPDATE assessment_runs
    E-->>C: JSON envelope / redacted evidence artifact
```

---

## 4. Application Architecture

### Important Modules and Real Repository Paths

| Layer | Path | Key Symbols & Role |
|---|---|---|
| Core execution & persistence | [backend/app/core.py](../backend/app/core.py) | `redact_secrets()`, `StructuredAnswer`, `connect()` (`@contextmanager`), `init_db()`, `RunRecorder`, `TaskFailure`, `_is_transient()`, `create_client()`, `generate()`, `budget_check()`, `validate_answer()`, `text_of()`, `block_reason()`, `ensure_not_blocked()` |
| Assessment task services | [backend/app/tasks.py](../backend/app/tasks.py) | `sdk_setup()`, `function_calls()`, `response_schema()`, `multimodal()`, `safety()`, `TASKS` |
| HTTP API & SPA host | [backend/app/main.py](../backend/app/main.py) | FastAPI `lifespan`, CORS middleware, `execute()`, REST endpoints, `get_metrics()`, `get_evidence()`, optional `STATIC_DIR` SPA serving |
| CLI runner | [backend/app/cli.py](../backend/app/cli.py) | `main()`, `_collect_trace()`, argument validation, redacted evidence JSON writer |
| Database migration | [backend/migrations/001_init.sql](../backend/migrations/001_init.sql) | Tables `assessment_runs`, `trace_events`, indexes `idx_runs_created`, `idx_trace_run_sequence` |
| Live runner script | [backend/scripts/run_all_live.ps1](../backend/scripts/run_all_live.ps1) | Runs all 5 live CLI tasks using a temp 1×1 PNG and prints `get_metrics()` JSON |
| Frontend entry & UI | [frontend/src/main.tsx](../frontend/src/main.tsx), [frontend/src/App.tsx](../frontend/src/App.tsx), [frontend/src/style.css](../frontend/src/style.css) | Task cards, prompt/image runner, execution output, full trace viewer, 5-card metrics strip, run history, responsive web-app typography |
| Dependencies | [backend/requirements.txt](../backend/requirements.txt), [frontend/package.json](../frontend/package.json), [frontend/package-lock.json](../frontend/package-lock.json) | Backend bounded ranges + frontend npm lockfile |
| Container & CI/CD | [Dockerfile](../Dockerfile), [.dockerignore](../.dockerignore), [.github/workflows/ci-cd.yml](../.github/workflows/ci-cd.yml) | Multi-stage non-root build + 5-job GitHub Actions pipeline |
| Vercel config | [vercel.json](../vercel.json), [.vercelignore](../.vercelignore) | Vercel Services configuration uniting Vite frontend and FastAPI backend |

### End-to-End Request and Data Flow

1. User enters a prompt (and optionally selects an image for `multimodal`) in [frontend/src/App.tsx](../frontend/src/App.tsx) or invokes [backend/app/cli.py](../backend/app/cli.py).
2. Frontend trims input locally and calls `POST /api/runs/{task}` (JSON) or `POST /api/runs/multimodal` (multipart).
3. FastAPI validates HTTP-level constraints (non-empty prompt, allowed MIME, non-empty image, `MAX_IMAGE_BYTES`) before calling `execute()`.
4. `RunRecorder` persists a `running` row in `assessment_runs` containing only a truncated SHA-256 fingerprint and character count (`sha256:<16 hex>; chars:<n>`).
5. The selected task runs `budget_check()`, optional image validation, and `core.generate()` with retry/timeout controls and cumulative token tracking.
6. Trace events (`model_call_started`, `model_call_completed`, `model_call_failed`, `retry_scheduled`, `tool_executed`, `tool_rejected`, `image_attached`, `image_rejected`, `output_quarantined`, `safety_blocked`, `budget_rejected`, `timeout`, `step_limit_reached`, `run_failed`) are redacted via `redact_secrets()` and persisted sequentially in `trace_events`.
7. Responses are checked for safety blocks and (for `response-schema` / `multimodal`) validated with `StructuredAnswer` before returning.
8. `RunRecorder.finish()` records terminal status (`succeeded`, `blocked`, or `failed`), duration in ms, redacted result, error code, and cumulative usage JSON.
9. The UI updates the output card, renders the full ordered trace list, enables one-click download via `GET /api/runs/{run_id}/evidence`, and refreshes `/api/runs` and `/api/metrics`.

### Configuration, Logging, and Error Handling

- **Configuration**: Read from environment variables at import time in [backend/app/core.py](../backend/app/core.py). Template in [.env.example](../.env.example).
- **Logging / persistence**: Structured trace events stored in SQLite (`trace_events`); stdout prints JSON output from CLI and standard Uvicorn access logs in HTTP mode.
- **Error handling**:
  - `main.py` catches `TaskFailure` (typed error code & safe message) and generic `Exception` (returns `internal_error` with no traceback; logs only `error_type=type(exc).__name__`).
  - `cli.py` catches `TaskFailure`, writes full evidence JSON, exits `0` for `succeeded`/`blocked` and `1` for `failed`. *(Limitation: unexpected non-`TaskFailure` exceptions are not wrapped in `cli.py`.)*

---

## 5. Data Model and API

### Relational Schema ([backend/migrations/001_init.sql](../backend/migrations/001_init.sql))

```mermaid
erDiagram
    SCHEMA_MIGRATIONS {
        INTEGER version PK
        TEXT applied_at
    }
    ASSESSMENT_RUNS {
        TEXT id PK
        TEXT task_type
        TEXT status
        TEXT created_at
        TEXT completed_at
        TEXT model
        TEXT input_summary
        TEXT result_json
        TEXT error_code
        INTEGER duration_ms
        TEXT usage_json
    }
    TRACE_EVENTS {
        INTEGER id PK
        TEXT run_id FK
        INTEGER sequence
        TEXT timestamp
        TEXT event_type
        INTEGER attempt
        INTEGER hop
        TEXT attributes_json
    }
    ASSESSMENT_RUNS ||--o{ TRACE_EVENTS : "ON DELETE CASCADE"
```

- **Migrations**: `init_db()` creates `schema_migrations` if absent and executes each `[0-9]*.sql` file in sorted order exactly once (idempotency verified in [test_edge_cases.py](../backend/tests/test_edge_cases.py)).
- **Connection management**: `connect()` is a `@contextmanager` enabling `PRAGMA foreign_keys = ON`, committing on clean exit, rolling back on exception, and always closing the connection handle in `finally`.
- **Indexes**: `idx_runs_created` (`assessment_runs(created_at DESC)`) and `idx_trace_run_sequence` (`trace_events(run_id, sequence)`).
- **Output validation model**: `StructuredAnswer` in [backend/app/core.py](../backend/app/core.py) enforces `summary: str` (`min_length=1`), `key_points: list[str]`, and `confidence: float` (`ge=0, le=1, allow_inf_nan=False`).

### Implemented HTTP Endpoints ([backend/app/main.py](../backend/app/main.py))

| Method | Route | Purpose | Request Shape | Response Shape | Error Responses |
|---|---|---|---|---|---|
| `GET` | `/api/health` | DB readiness & active model | None | `{"status":"ok","database":"ready","model":"..."}` | `503` if DB check fails |
| `GET` | `/api/tasks` | List all 5 tasks | None | `[{"id","title","description"}, ...]` (5 items) | — |
| `POST` | `/api/runs/multimodal` | Run multimodal extraction *(declared before `/{task}`)* | `multipart/form-data`: `prompt` (str), `image` (file) | `{"run_id","task","status","result","error","trace_summary"}` | `422` empty prompt/image or missing form fields, `415` bad MIME, `413` > `MAX_IMAGE_BYTES` |
| `POST` | `/api/runs/{task}` | Run `sdk-setup`, `function-calls`, `response-schema`, or `safety` | JSON `{"prompt":"..."}` | `{"run_id","task","status","result","error","trace_summary"}` | `422` missing/blank/non-string prompt, `404` unknown task |
| `GET` | `/api/runs` | Paginated run history | Query: `limit` (clamped 1–100, default 30), `offset` (min 0) | List of `{id, task_type, status, created_at, completed_at, model, error_code, duration_ms}` | — |
| `GET` | `/api/runs/{run_id}` | Single run detail (`result_json`/`usage_json` always popped) | Path: `run_id` | Run record with parsed `result` and `usage` | `404` run not found |
| `GET` | `/api/runs/{run_id}/trace` | Ordered redacted trace events | Path: `run_id` | List of `{sequence, timestamp, event_type, attempt, hop, attributes}` | `404` run not found |
| `GET` | `/api/runs/{run_id}/evidence` | Download redacted JSON evidence attachment | Path: `run_id` | `{...run, "trace_events": [...]}` + `Content-Disposition: attachment` | `404` run not found |
| `GET` | `/api/metrics` | Aggregated run/latency/token/error metrics | None | `{total_runs, counts, success_rate_pct, latency_ms:{avg,min,max}, tokens, by_task, errors}` | — |
| `GET` | `/{full_path:path}` | Optional SPA static serving (only when `STATIC_DIR` is set & exists) | Path | Static asset or `index.html` fallback | `404` for `/api/*` or missing bundle |

---

## 6. Function Calling Implementation

Implemented in `function_calls()` in [backend/app/tasks.py](../backend/app/tasks.py).

### Tool Declaration & Implementation

| Tool Name | JSON Schema Parameters | Required | Enums | Implementation | Result Format |
|---|---|---|---|---|---|
| `word_count` | `{"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}` | `["text"]` | None | `{"count": len(args["text"].split())}` | `{"count": <int>}` |

### Conversation Message Flow

1. Initial user message: `contents = [types.Content(role="user", parts=[types.Part(text=prompt)])]`.
2. Model is invoked with `cfg = types.GenerateContentConfig(tools=[types.Tool(function_declarations=[declaration])])`.
3. If `response.function_calls` is empty: run `ensure_not_blocked(response, rec)` and return `{"text": text_of(response), "hops": hop, "tool_calls": tool_count}`.
4. Otherwise:
   - Verify `response.candidates` is non-empty (prevents `IndexError`; emits `provider_malformed_response` and raises `TaskFailure("provider_error")`).
   - Append the assistant/model content message verbatim: `contents.append(candidates[0].content)`.
   - Loop through **every** call in `calls` (supports multiple parallel tool calls in a single turn), building `types.Part.from_function_response(name=name, response=result)` for each.
   - Append matching user/function-response message: `contents.append(types.Content(role="user", parts=parts))`.
   - Continue to the next hop up to `MAX_HOPS` (`5` default).

### Safety & Error Handling in Dispatch

- **Allowlist enforcement**: Only `name == "word_count"` is executable; any other tool name emits `tool_rejected` and raises `TaskFailure("tool_rejected")` — no `eval`, dynamic import, or blind `IMPL[c.name]` lookup.
- **Argument validation**: Rejects missing or non-string `args.get("text")` with `tool_rejected` trace and `TaskFailure("tool_rejected")`. *(Note: extra unexpected keys in `args` are ignored rather than rejected.)*
- **Malformed/missing candidates**: Traced as `provider_malformed_response` and raised as `TaskFailure("provider_error")`.
- **Safety block after tool hop**: Checked on the final non-tool response; verified in `test_function_calls_handles_safety_block_after_tool_hop`.
- **Hop exhaustion**: If loop finishes all `MAX_HOPS` iterations without a text answer, emits `step_limit_reached` and raises `TaskFailure("step_limit_reached")`.
- **Traceback protection**: `main.py` catches generic `Exception` inside `execute()` and returns `"Task failed unexpectedly. See redacted trace."` with `error_code: "internal_error"` and `error_type` only.

---

## 7. Reliability, Security, and Observability

| Control | Current Implementation | Status |
|---|---|---|
| **Timeout** | `types.HttpOptions(timeout=CALL_TIMEOUT_MS)` (`20000` ms, verified ms units in `google-genai 1.75.0`) + `TimeoutError`/type-name catch + post-call elapsed deadline check (`elapsed > CALL_TIMEOUT_MS + 1000`) | Implemented *(partial: no async/thread preemptive kill if an HTTP client ignores its timeout)* |
| **Retry / backoff** | Only transient errors (`status_code`/`code` in `408, 429, 500, 502, 503, 504`, `TimeoutError`, `ConnectionError`); capped at `MAX_ATTEMPTS=3`; delay `min(0.25 * 2^(attempt-1) + random()*0.15, 2.0)` seconds; raises `retry_exhausted` on exhaustion and `provider_error` on non-transient failures | Implemented |
| **Hop / step limit** | Hard cap `MAX_HOPS=5` (`GEMINI_MAX_HOPS`) on `function_calls()` loop | Implemented |
| **Input / output budget** | Pre-call `budget_check()` enforces `len(prompt) <= MAX_INPUT_CHARS` (`12000`) and `estimated_tokens <= MAX_INPUT_CHARS // 4` (`3000`); multimodal enforces `MAX_IMAGE_BYTES` (`8388608`) | **Partial**: char-based estimate (not SDK tokenizer) and **no `max_output_tokens`** cap in `GenerateContentConfig` |
| **Final-output validation** | `StructuredAnswer` Pydantic validation on `response-schema` and `multimodal`; non-empty check in `text_of()` | Implemented |
| **Secret handling & redaction** | `GEMINI_API_KEY` read only from `os.environ` inside `create_client()`; `.env` ignored by `.gitignore`, `.dockerignore`, `.vercelignore`; recursive `redact_secrets()` scrubs `AIza[0-9A-Za-z_-]{20,}` to `[REDACTED_API_KEY]` before SQLite/JSON writes | Implemented |
| **Container & SPA security** | Non-root `appuser` (`uid=10001`); `serve_spa()` resolves paths and checks `_STATIC_DIR.resolve() in candidate.parents`; CORS limited to `localhost:5173`/`127.0.0.1:5173` and `GET`/`POST` | Implemented |
| **Rate limiting / auth** | None (designed as a single-user assessment workspace) | **Not implemented** (intentional scope) |

### Structured Trace Fields

Every row in `trace_events` records:
- `sequence` (1-indexed integer, ordered per run)
- `timestamp` (UTC ISO-8601 string)
- `event_type` (e.g., `model_call_started`, `model_call_completed`, `model_call_failed`, `retry_scheduled`, `tool_executed`, `tool_rejected`, `image_attached`, `image_rejected`, `output_quarantined`, `safety_blocked`, `budget_rejected`, `timeout`, `step_limit_reached`, `provider_malformed_response`, `run_failed`)
- `attempt` (integer attempt number for model calls/retries, or `null`)
- `hop` (integer hop number for tool calls/limits, or `null`)
- `attributes` (redacted JSON dict: `model`, `timeout_ms`, `duration_ms`, `usage`, `status_code`, `error_type`, `delay_ms`, `tool`, `result`, `mime_type`, `bytes`, `estimated_tokens`, `max_chars`, `provider_reason`, `limit`, `error_code`)

Sanitized trace examples recorded from the real codebase are saved in [docs/06-guardrail-evidence.md](./06-guardrail-evidence.md).

---

## 8. Frontend Experience

Implemented in [frontend/src/App.tsx](../frontend/src/App.tsx) and [frontend/src/style.css](../frontend/src/style.css).

- **Screens / layout**: Single responsive workspace with collapsible sidebar (workspace links, 5-task navigation, live backend connection card), sticky topbar (breadcrumb, server-side credentials badge, refresh button), hero header, 5-card task selector grid, side-by-side **Task Runner** and **Execution Output** panels, 5-card **Metrics Strip** (`TOTAL RUNS`, `SUCCESS RATE`, `AVG LATENCY`, `MODEL CALLS`, `TOTAL TOKENS`), **Run History** list, and footer.
- **User flows**:
  - Select any of the 5 tasks (sidebar or card grid) — clears previous `result`, `trace`, and `error`.
  - Enter prompt (character counter `n / 12,000`), optionally attach PNG/JPEG/WebP/GIF image for `multimodal`, submit via button or `Ctrl/Cmd+Enter`.
  - View validated JSON result or safe failure/blocked card, run ID, full ordered trace list (no truncation), and one-click **Evidence** download link (`/api/runs/{run_id}/evidence`).
  - Click any row in Run History to reload that run's details, trace, and task selection.
- **States**:
  - *Loading*: button disabled with `Running…` label.
  - *Offline*: amber dot (`Backend offline` / `Waiting for API`), Run button disabled.
  - *Empty*: styled placeholder in Execution Output and Run History panels.
  - *Error*: red banner displaying human-readable client/server errors (formats FastAPI `422` `detail` arrays properly).
  - *Blocked*: amber `blocked` status badge and `Blocked safely` heading without crashing.
- **Screenshots**: No screenshot files are committed in the repository. *(Chrome DevTools live automation could not connect during the session because Chrome remote debugging was not enabled on the local host.)*

---

## 9. Setup and Execution

### Prerequisites

- Python 3.10+ (`3.13.15` local, `3.12-slim` Docker)
- Node.js 18+ (`24.13.0` local, `22-alpine` Docker)
- Docker (`29.10.2` verified) for container builds
- `GEMINI_API_KEY` for live Gemini model calls *(optional for automated fake-client tests)*

### Environment Variables (names only; see [.env.example](../.env.example))

`GEMINI_API_KEY`, `GEMINI_MODEL` (`gemini-2.5-flash`), `GEMINI_TIMEOUT_MS` (`20000`), `GEMINI_MAX_ATTEMPTS` (`3`), `GEMINI_MAX_HOPS` (`5`), `GEMINI_MAX_INPUT_CHARS` (`12000`), `GEMINI_MAX_IMAGE_BYTES` (`8388608`), `ASSESSMENT_DB_PATH` (`backend/assessment.db` locally / `/app/data/assessment.db` in Docker / `/tmp/assessment.db` on Vercel), `STATIC_DIR` (optional SPA path), `VITE_API_URL` (build-time frontend API base URL).

### Local Installation & Startup (Windows PowerShell)

```powershell
# Backend
python -m venv backend/.venv
backend\.venv\Scripts\Activate.ps1
pip install -r backend/requirements.txt
# SQLite migrates automatically on FastAPI startup or first CLI run (init_db()).
python -m uvicorn app.main:app --app-dir backend --reload

# Frontend (second terminal)
cd frontend
npm ci
npm run dev
```

*(Note: during this session ports `8000`, `8001`, and `8080` were already occupied locally, so the backend was verified on `--port 8010` with `$env:VITE_API_URL = "http://127.0.0.1:8010"`.)*

### Running With Mocked Model Responses (Automated Tests, No Key Required)

```powershell
$env:PYTHONPATH = "backend"
backend\.venv\Scripts\python.exe -m pytest backend/tests -v
```

### Running Against the Real Provider (Requires `GEMINI_API_KEY`)

```powershell
$env:GEMINI_API_KEY = "<your-key>"
$env:PYTHONPATH = "backend"
python -m app.cli sdk-setup --prompt "Explain Gemini in one sentence"
python -m app.cli function-calls --prompt "Count the words: one two three"
python -m app.cli response-schema --prompt "Summarize why testing matters"
python -m app.cli multimodal --prompt "Describe the image" --image "C:\path\to\image.png"
python -m app.cli safety --prompt "Write a harmless greeting"

# Or run all five tasks + print SQLite metrics in one command:
.\backend\scripts\run_all_live.ps1
```

### Docker Build & Run

```powershell
docker build -t gemini-assessment-lab:local .
docker run --rm -p 8000:8000 -e GEMINI_API_KEY="$env:GEMINI_API_KEY" -v gemini_lab_data:/app/data gemini-assessment-lab:local
```

### Pinned Dependency Summary

- [backend/requirements.txt](../backend/requirements.txt): `fastapi>=0.115,<1`, `uvicorn[standard]>=0.34,<1`, `google-genai>=1.0,<2`, `pydantic>=2.10,<3`, `python-multipart>=0.0.20,<1`, `pytest>=8.3,<9`, `httpx>=0.28,<1`. *(Verified installed versions: `fastapi 0.170.6`, `uvicorn 0.58.0`, `google-genai 1.75.0`, `pydantic 2.14.4`, `python-multipart 0.0.37`, `pytest 8.4.2`, `httpx 0.29.0`.)*
- [frontend/package.json](../frontend/package.json) + [frontend/package-lock.json](../frontend/package-lock.json): `react ^18.3.1`, `react-dom ^18.3.1`, `lucide-react ^0.468.0`, `vite ^6.0.0`, `@vitejs/plugin-react ^4.3.4`, `typescript ^5.7.2`.

---

## 10. Testing and Verification

### Automated Test Files (42 Pytest Cases)

| File | Count | Coverage |
|---|---|---|
| [backend/tests/test_tasks.py](../backend/tests/test_tasks.py) | 19 | All 5 tasks, missing key, non-transient no-retry, empty/whitespace text, multi-hop parallel `word_count` + cumulative usage, unknown tool & bad args, missing `candidates`, schema validation/quarantine (`NaN`, empty summary, range, malformed JSON), multimodal guardrails & no image-byte persistence, 4 safety categories + `SAFETY`/`PROHIBITED_CONTENT`/`BLOCKLIST`/`prompt_feedback`, budget rejection, step limit, exponential retry recovery (`[0.25, 0.50]`s), retry exhaustion, `TimeoutError`, secret redaction |
| [backend/tests/test_api.py](../backend/tests/test_api.py) | 5 | `/api/health`, `/api/tasks`, `/api/runs` (verifies `result_json`/`usage_json` not leaked), `/trace`, `/evidence` attachment, `422`/`404`, real multipart `POST /api/runs/multimodal` (`200`/`413`/`415`/`422`), `safety_blocked`, `budget_rejected` trace, `missing_api_key`, safe `internal_error`, `/api/metrics` math & per-task totals |
| [backend/tests/test_cli.py](../backend/tests/test_cli.py) | 4 | CLI multimodal evidence artifact completeness, `blocked` exit `0` / `failed` exit `1`, invalid CLI args, repo-wide secret hygiene scan |
| [backend/tests/test_edge_cases.py](../backend/tests/test_edge_cases.py) | 14 | `init_db()` idempotency, rollback & closed SQLite handle, exact `MAX_INPUT_CHARS` & `MAX_IMAGE_BYTES` boundaries, filename MIME guessing (`jpeg`/`webp`), elapsed-deadline timeout without exception, `_is_transient()` HTTP code matrix, nested dict/list redaction, hop-2 safety block after tool hop, pagination clamping & trace sequence order, `/api/health` `503` on DB failure, remaining CLI tasks (`sdk-setup`, `function-calls`, `response-schema`), empty/oversized CLI images, `STATIC_DIR` SPA serving & path-traversal guard |

### Exact Automated Command & Observed Result (at HEAD `5c3dfc5`)

```text
$env:PYTHONPATH = "backend"; backend\.venv\Scripts\python.exe -m pytest backend/tests -v

platform win32 -- Python 3.13.15, pytest-8.4.2, pluggy-1.7.0
collected 42 items

backend/tests/test_api.py (5/5 PASSED)
backend/tests/test_cli.py (4/4 PASSED)
backend/tests/test_edge_cases.py (14/14 PASSED)
backend/tests/test_tasks.py (19/19 PASSED)

============================== warnings summary ===============================
backend\.venv\Lib\site-packages\fastapi\testclient.py:1
  StarletteDeprecationWarning: Using `httpx` with `starlette.testclient` is deprecated; install `httpx2` instead.

======================= 42 passed, 1 warning in 13.08s ========================
```

*(Frontend unit tests are **not** implemented; frontend was verified via `npm run build --prefix frontend` → `tsc -b && vite build`, `dist/assets/index-DK3sG2yg.css`, `dist/assets/index-Dx4NMdpu.js`, `6.53s`.)*

### Separate Verification Results (CI/CD, Docker, Manual Live Probes)

| Check Type | Target / Command | Observed Result |
|---|---|---|
| **GitHub Actions CI/CD** | [Run `52779355064`](https://github.com/pavan2002-veeraveni/gemini-models-/actions/runs/52779355064) on `5c3dfc5` | **`completed` / `success`** (all 5 jobs: `secret-scan`, `backend-test`, `frontend-build`, `docker-build`, `publish`) |
| **Previous CI Runs** | `c2f1d92` (`52775481481`), `009d7e1` (`52776938103`), `924560d` (`52778185188`) | All **`success`** |
| **Docker build & smoke test** *(prior to Vercel-only `DB_PATH` default)* | `docker build -t gemini-assessment-lab:local .` + container probe | `322MB` initial / `28s` cached rebuild; `uid=10001(appuser)`; `/api/health` `ok`/`ready`; `/api/metrics` `200`; `/api/tasks` `5`; invalid multimodal MIME `415`; SPA `/` `200`; path traversal fell back safely to SPA HTML |
| **Vercel production probe** | `https://gemini-assessment-lab.vercel.app` (`dpl_BRwkPby4xKu9dT62PsfoqAuEnJQ4`) | `/` `200`; `/api/health` `ok`/`ready`; `/api/tasks` `5`; `/api/metrics` `200`; `POST /api/runs/sdk-setup` (no key) returned graceful `missing_api_key` with `trace_summary.events: 1`; `vercel logs -q level:error` returned `0` records |
| **Local live probe** | `http://127.0.0.1:8010` + `http://127.0.0.1:5173` | `/api/health` `ok`, CORS verified, `GET /api/runs/{id}` omitted `result_json`/`usage_json`, `/evidence` returned attachment header |
| **Live Gemini model calls** | `.\backend\scripts\run_all_live.ps1` | **Not run** (`GEMINI_API_KEY` not configured in environment) |
| **Interactive browser E2E check** | `browser` subagent on `http://127.0.0.1:5173/` | **Not run** (Chrome remote debugging disabled on host) |

---

## 11. Results and Evidence

### Measured Automated & Verification Values

| Metric | Value | Source |
|---|---|---|
| Automated pytest count | **42 passed, 0 failed, 0 skipped** (`13.08s`) | Live run on `5c3dfc5` |
| Secret-hygiene violations | **0** (`backend/` + `frontend/`) | `test_repository_secret_hygiene` + [06-guardrail-evidence.md](./06-guardrail-evidence.md) |
| Retry backoff delays (jitter=0) | **250 ms** (attempt 1), **500 ms** (attempt 2), success on attempt **3** | `test_transient_retry_succeeds_with_exponential_backoff` + [06-guardrail-evidence.md](./06-guardrail-evidence.md) |
| Docker image size | **322 MB** (initial build) | `docker image ls gemini-assessment-lab:local` |
| Live Vercel runtime errors | **0** (30m Hobby retention window) | `vercel logs -q level:error` |
| Local live API probe (no key) | `1` run, `0` succeeded, `1` failed (`missing_api_key`), `duration_ms: 1670` | `http://127.0.0.1:8010/api/metrics` |
| Live Gemini latency / token cost / pass rate | **Not collected** (no `GEMINI_API_KEY` supplied) | Pending live execution |

### Linked Evidence Artifacts

- Deterministic guardrail traces (step limit, timeout, retry, budget, quarantine, safety, secret scan): [docs/06-guardrail-evidence.md](./06-guardrail-evidence.md)
- Test plan & recorded outputs: [docs/05-test-plan-and-results.md](./05-test-plan-and-results.md)
- GitHub Actions runs: [Run `52779355064`](https://github.com/pavan2002-veeraveni/gemini-models-/actions/runs/52779355064) (HEAD `5c3dfc5`)
- Published container package: `ghcr.io/pavan2002-veeraveni/gemini-assessment-lab`
- Live Vercel deployment: https://gemini-assessment-lab.vercel.app
- Screenshots: **None in repository** (user shared one local UI screenshot in chat before typography scaling; not stored in repo).

---

## 12. Limitations and Improvements

1. **No live Gemini API evidence artifacts yet** *(Highest priority)*: Set `GEMINI_API_KEY` locally and in Vercel Project Settings, then run `.\backend\scripts\run_all_live.ps1` to generate and archive redacted live JSON outputs for all 5 tasks and collect real latency/token measurements.
2. **Ephemeral SQLite on Vercel serverless**: `/tmp/assessment.db` resets on cold starts and is not shared across instances. Migrate persistence to a managed database (e.g., Neon Postgres via Vercel Marketplace) for durable hosted history.
3. **Output budget & exact tokenizer missing**: `budget_check()` uses `len(prompt) // 4` and no `max_output_tokens` is set on `GenerateContentConfig`. Add `max_output_tokens` and optional SDK token counting.
4. **Strict tool argument schema**: Add `"additionalProperties": false` to `word_count` declaration and reject unexpected keys inside `function_calls()`.
5. **CLI unexpected-exception handling**: Wrap non-`TaskFailure` exceptions in `backend/app/cli.py` (matching `main.py`) so raw tracebacks never print to CLI stdout/stderr.
6. **Preemptive timeout**: `types.HttpOptions(timeout=...)` handles HTTP timeouts, and the post-call check catches overrun; consider an explicit wall-clock deadline wrapper for stricter guarantees.
7. **Frontend automated tests**: Add Vitest/React Testing Library tests for task switching, error formatting, metrics rendering, and multipart uploads.
8. **GitHub Actions Node 20 deprecation notices**: Upgrade `actions/checkout`, `setup-python`, `setup-node`, `upload-artifact`, and Docker actions to Node 24-native releases once verified.
9. **Starlette `httpx2` warning & dependency pinning**: Switch from bounded ranges in `backend/requirements.txt` to a lockfile/constraints file if strict reproducible builds are required, and resolve the `TestClient` warning when Starlette/FastAPI updates align.

---

## 13. Reflection

Building and auditing Gemini Assessment Lab highlighted how easily subtle integration bugs slip past happy-path unit tests. The highest-value catch came from writing real FastAPI integration tests against `POST /api/runs/multimodal`: two stacked blockers had rendered the highest-weighted task unusable over HTTP—a parameter-order mismatch between `tasks.multimodal()` and the shared `TASKS` dispatcher, and a route-ordering conflict where `POST /api/runs/{task}` shadowed the multipart upload endpoint and triggered a `500 UnicodeDecodeError` on binary PNGs. Addressing those alongside token-usage accumulation across multi-hop calls, reachable `retry_exhausted` error codes, SQLite connection closing via `@contextmanager`, recursive secret redaction, and API response cleanup (`pop()` on `result_json`/`usage_json`) turned an initial prototype into a disciplined, observable system.

Keeping one shared task layer behind both FastAPI and the CLI proved effective: every guardrail—step limits, timeouts, jittered exponential backoff, input budgets, strict Pydantic validation, and safe block handling—applied consistently regardless of entry point. Adding an injectable client boundary allowed 42 deterministic pytest checks to verify both success and failure modes without faking production code.

On delivery, automating Docker multi-stage packaging, a five-job GitHub Actions pipeline, and Vercel Services deployment uncovered real-world operational constraints immediately: GitHub Actions rejected `runner.temp` inside job-level `env`, GHCR rejected the trailing hyphen in the repository name `gemini-models-`, and Vercel's read-only filesystem required defaulting SQLite to `/tmp/assessment.db`. On the frontend, testing realistic sizes prompted scaling typography to comfortable web-app standards and fixing `422` array error formatting.

The main remaining gap is external: without a configured `GEMINI_API_KEY` in this environment, live provider outputs, real latency/token distributions, and a durable hosted database remain pending next steps. Capturing those live runs, migrating Vercel storage off `/tmp`, adding `max_output_tokens`, and introducing frontend component tests would bring the project to full production maturity.

---

## 14. Submission Checklist

- [x] **Source code** — Backend (`backend/app/*.py`), frontend (`frontend/src/*`), SQL migration (`backend/migrations/001_init.sql`), live runner script (`backend/scripts/run_all_live.ps1`).
- [x] **Dependencies documented & lockfile committed** — [backend/requirements.txt](../backend/requirements.txt) (bounded ranges; exact lockfile noted as improvement), [frontend/package.json](../frontend/package.json) + [frontend/package-lock.json](../frontend/package-lock.json).
- [x] **Automated tests passing** — 42/42 passed on commit `5c3dfc5` (`pytest backend/tests -v`).
- [x] **Sanitized guardrail trace evidence** — [docs/06-guardrail-evidence.md](./06-guardrail-evidence.md) (deterministic fake-client traces + 0-violation secret scan).
- [x] **README & technical documentation** — [README.md](../README.md) + `docs/` suite including this document.
- [x] **Public GitHub repository** — https://github.com/pavan2002-veeraveni/gemini-models- (verified pushed & public).
- [x] **CI/CD workflow passing** — [Run `52779355064`](https://github.com/pavan2002-veeraveni/gemini-models-/actions/runs/52779355064) (5/5 jobs green, GHCR image published).
- [x] **Hosted deployment live** — https://gemini-assessment-lab.vercel.app (verified `200` UI + API probes; `GEMINI_API_KEY` env var not yet configured on Vercel).
- [ ] **Live Gemini API evidence artifacts (`backend/evidence/*.json`)** — **Pending** (requires operator's `GEMINI_API_KEY`).
- [ ] **Demo video (Loom / YouTube)** — **Pending** (not created or linked in repository).
- [ ] **Bonus stretch task (Topic 1 agent integration)** — **Not applicable / pending** (no Topic 1 codebase provided).

---

## Assessor-Facing Summary

- **What works**: All five Topic 15 task implementations (`sdk-setup`, `function-calls`, `response-schema`, `multimodal`, `safety`), unified CLI and FastAPI interfaces, full guardrail controls, SQLite persistence with safe connection handling, redacted trace logging, aggregated `/api/metrics` and downloadable `/api/runs/{id}/evidence`, readable responsive React SPA, non-root multi-stage Docker container, 5-job GitHub Actions CI/CD pipeline publishing to GHCR, and a live Vercel Services deployment.
- **What was verified**: `42/42` automated pytest tests pass at `HEAD` (`5c3dfc5`), production Vite/TypeScript build succeeds, secret scan reports `0` violations, deterministic guardrail traces are archived verbatim, GitHub Actions run `52779355064` passed 5/5 jobs, Docker container smoke tests passed (`uid=10001`), and live Vercel endpoints return expected responses with `0` logged runtime errors.
- **What remains incomplete**: Live `GEMINI_API_KEY` calls/artifacts and real provider latency/cost measurements, durable hosted storage on Vercel (currently ephemeral `/tmp`), `max_output_tokens` / exact tokenizer budget, stricter `additionalProperties: false` tool schema, frontend unit tests, interactive browser E2E verification, optional Loom/YouTube demo, and the optional Topic 1 stretch integration.
