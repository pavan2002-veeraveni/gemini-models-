# 02 — System Design

## High-Level Architecture

The application keeps all Gemini SDK access, credential handling, guardrails, and persistence strictly server-side. Both the web UI and the CLI reuse the exact same task services in `backend/app/tasks.py`.

```mermaid
flowchart LR
    U["User / Examiner"] -->|HTTP / Browser| FE["React + Vite SPA"]
    CLI["CLI (python -m app.cli)"] --> TASKS["Task Services (tasks.py)"]
    FE -->|"REST JSON / Multipart"| API["FastAPI (main.py)"]
    API --> TASKS
    TASKS --> CORE["Execution Controls (core.py)"]
    CORE -->|"google-genai SDK (env key only)"| GM["Google Gemini API"]
    CORE --> DB[("SQLite DB (assessment.db)")]
    CLI --> EV["Evidence JSON (backend/evidence/)"]
    API -->|"GET /api/runs/{id}/evidence"| U
    API -->|"GET /api/metrics"| FE
```

## Request Execution Sequence

```mermaid
sequenceDiagram
    participant Client as UI / CLI
    participant API as FastAPI / CLI Entry
    participant Rec as RunRecorder
    participant Task as Task Service
    participant Core as core.generate()
    participant Gemini as Gemini API
    participant DB as SQLite

    Client->>API: Submit task + prompt (+ optional image)
    API->>Rec: Create run (sha256 prompt fingerprint, status=running)
    Rec->>DB: INSERT assessment_runs
    API->>Task: Invoke TASKS[task](prompt, rec, **extra)
    Task->>Core: budget_check() & image validation (multimodal)
    loop Up to MAX_HOPS (function-calls)
        loop Up to MAX_ATTEMPTS (transient errors)
            Task->>Core: generate(contents, config)
            Core->>Rec: trace(model_call_started)
            Core->>Gemini: models.generate_content(...)
            alt Transient error (429/5xx/ConnectionError)
                Core->>Rec: trace(model_call_failed, retry_scheduled)
                Core->>Core: Exponential backoff + jitter
            else Timeout
                Core->>Rec: trace(timeout)
                Core-->>Task: Raise TaskFailure(timeout)
            else Success
                Core->>Rec: record_usage() (cumulative) + trace(model_call_completed)
            end
        end
        alt Function call returned
            Task->>Task: Check allowlist (word_count) & execute
            Task->>Rec: trace(tool_executed)
        end
    end
    Task->>Core: ensure_not_blocked(response, rec)
    Task->>Core: validate_answer() (schema & multimodal)
    Task-->>API: Validated result dict
    API->>Rec: finish(status, result, error, usage)
    Rec->>DB: UPDATE assessment_runs
    API-->>Client: Consistent JSON envelope
```

## Database Schema

Source: [backend/migrations/001_init.sql](../backend/migrations/001_init.sql).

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
    ASSESSMENT_RUNS ||--o{ TRACE_EVENTS : "has (ON DELETE CASCADE)"
```

- **Indexes**: `idx_runs_created` on `assessment_runs(created_at DESC)` and `idx_trace_run_sequence` on `trace_events(run_id, sequence)`.
- **Privacy**: `input_summary` stores only `sha256:<16-hex>; chars:<n>`. Raw prompts and uploaded image bytes are never stored in SQLite.

## Guardrail Architecture

| Guardrail | Mechanism | Terminal Status / Error Code | Trace Event |
|---|---|---|---|
| **Step limit** | Hard loop cap `for hop in range(1, MAX_HOPS + 1)` | `failed` / `step_limit_reached` | `step_limit_reached` |
| **Timeout** | SDK `HttpOptions(timeout=CALL_TIMEOUT_MS)` + elapsed deadline check + `TimeoutError` catch | `failed` / `timeout` | `timeout` |
| **Retry** | Transient-only (`408/429/500/502/503/504/ConnectionError`), capped at `MAX_ATTEMPTS`, exponential backoff `min(0.25 * 2^(attempt-1) + jitter, 2.0)` | `failed` / `retry_exhausted` (transient) or `provider_error` (non-transient) | `model_call_failed`, `retry_scheduled` |
| **Token budget** | Pre-call check on `len(prompt) > MAX_INPUT_CHARS` and `estimated_tokens > MAX_INPUT_CHARS // 4` | `failed` / `budget_rejected` | `budget_rejected` |
| **Validation** | `StructuredAnswer` Pydantic validation (`summary` non-empty, `confidence` finite in `[0, 1]`); allowlist check for `word_count`; MIME/empty/size check for images | `failed` / `schema_invalid`, `tool_rejected`, `invalid_image` | `output_quarantined`, `tool_rejected`, `image_rejected` |
| **Safety handling** | 4 `BLOCK_MEDIUM_AND_ABOVE` safety categories + checks `finish_reason` (`SAFETY`, `PROHIBITED_CONTENT`, `BLOCKLIST`, `SPII`) and `prompt_feedback.block_reason` | `blocked` / `safety_blocked` (HTTP `200`, CLI exit `0`) | `safety_blocked` |
| **Secret hygiene** | Env-only `GEMINI_API_KEY`; recursive `redact_secrets()` scrubber before SQLite/JSON writes; CI regex scan | `failed` / `missing_api_key` | Redacted as `[REDACTED_API_KEY]` |

## Deployment & CI/CD Topology

```mermaid
flowchart LR
    subgraph Docker["Single Production Container (port 8000, uid 10001)"]
        SPA["Static Vite SPA (/app/static)"]
        UV["Uvicorn + FastAPI (/app/backend)"]
        VOL[("Volume: /app/data/assessment.db")]
        UV --> SPA
        UV --> VOL
    end
    subgraph GHA["GitHub Actions (.github/workflows/ci-cd.yml)"]
        S1["secret-scan"] --> S4["docker-build + smoke test"]
        S2["backend-test (pytest)"] --> S4
        S3["frontend-build (tsc + vite)"] --> S4
        S4 -->|"main push only"| S5["publish to GHCR"]
    end
```

### Container Design Choices

- **Single image, single port (`8000`)**: eliminates a separate reverse proxy / CORS mismatch in production.
- **Non-root execution**: runs as `appuser` (`uid=10001`, `gid=10001`, no login shell, no home directory).
- **Zero frontend toolchain in runtime**: `node:22-alpine` exists only in the `frontend-builder` build stage.
- **Path-traversal protection**: `serve_spa()` resolves candidate paths and verifies `_STATIC_DIR.resolve() in candidate.parents`.
- **Healthcheck**: uses Python stdlib `urllib.request` against `http://127.0.0.1:8000/api/health` (no `curl` needed in slim image).
