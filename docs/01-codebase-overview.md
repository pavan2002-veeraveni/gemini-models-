# 01 — Codebase Overview

This document maps every source, config, test, and automation file in `gemini-assessment-lab`.

## Repository Structure

```text
gemini-assessment-lab/
├── .dockerignore                          # Excludes secrets, venvs, node_modules, DB, evidence from Docker context
├── .env.example                           # Safe configuration template (no real credentials)
├── .gitignore                             # Ignores venv, caches, SQLite DB, evidence JSONs, node_modules, dist
├── .github/
│   └── workflows/
│       └── ci-cd.yml                      # Single end-to-end GitHub Actions CI/CD workflow
├── Dockerfile                             # Multi-stage build: React SPA + Python venv + non-root runtime
├── README.md                              # Root quick-start and CLI reference
├── backend/
│   ├── requirements.txt                   # Backend Python dependency constraints
│   ├── app/
│   │   ├── __init__.py                    # Package marker
│   │   ├── core.py                        # Shared config, SQLite, RunRecorder, retry/timeout/budget/validation/redaction
│   │   ├── tasks.py                       # Five Topic 15 Gemini task implementations + TASKS registry
│   │   ├── main.py                        # FastAPI server, REST API, metrics, evidence download, optional SPA mount
│   │   └── cli.py                         # One-command CLI task runner + redacted evidence artifact writer
│   ├── migrations/
│   │   └── 001_init.sql                   # Relational schema (assessment_runs, trace_events, indexes)
│   ├── scripts/
│   │   └── run_all_live.ps1               # One-command runner to capture all 5 live CLI evidence JSONs
│   └── tests/
│       ├── test_tasks.py                  # 19 unit & guardrail tests (fake Gemini client)
│       ├── test_api.py                    # 5 FastAPI integration tests (incl. multipart multimodal & metrics)
│       ├── test_cli.py                    # 4 CLI & repo-wide secret hygiene tests
│       └── test_edge_cases.py             # 14 boundary, DB lifecycle, static SPA, timeout, & CLI tests
├── frontend/
│   ├── index.html                         # Vite HTML entry point
│   ├── package.json                       # Frontend scripts & dependencies
│   ├── package-lock.json                  # Deterministic lockfile for npm ci (local + Docker + CI)
│   ├── tsconfig.json                      # Strict TS config (typeRoots scoped to ./node_modules/@types)
│   └── src/
│       ├── main.tsx                       # React root mount
│       ├── App.tsx                        # Task selector, runner, multimodal upload, trace viewer, run history
│       ├── style.css                      # Responsive application stylesheet
│       └── vite-env.d.ts                  # Vite client type references
└── docs/                                  # This documentation suite
```

## Module Responsibility Matrix

| File | Responsibility |
|---|---|
| `backend/app/core.py` | Environment configuration, `redact_secrets()`, `RunInput` & `StructuredAnswer` Pydantic models, SQLite connection & migration runner (`init_db()`), `RunRecorder` (hashed prompt summary, redacted trace logging, cumulative token usage), `create_client()`, `generate()` (retries + backoff + timeout), `budget_check()`, `validate_answer()`, `text_of()`, `block_reason()`, `ensure_not_blocked()` |
| `backend/app/tasks.py` | Implements all five assessed techniques (`sdk_setup`, `function_calls`, `response_schema`, `multimodal`, `safety`) sharing a uniform `(prompt, rec, ..., client=None)` signature and exposed via the `TASKS` dictionary |
| `backend/app/main.py` | FastAPI lifecycle (`init_db()`), CORS for local dev (`localhost:5173`), consistent run execution envelope, REST endpoints (`/api/health`, `/api/tasks`, `/api/runs/*`, `/api/metrics`), attachment evidence export, and optional static SPA serving when `STATIC_DIR` is set |
| `backend/app/cli.py` | Argparse CLI invoking the exact same `TASKS` registry as FastAPI, writing full redacted JSON evidence artifacts (including `model`, `duration_ms`, `usage`, and `trace_events`) to `backend/evidence/<run_id>.json`, exiting `0` for `succeeded`/`blocked` and `1` for `failed` |
| `backend/migrations/001_init.sql` | Creates `assessment_runs`, `trace_events` (foreign key `ON DELETE CASCADE`), and indexes `idx_runs_created` and `idx_trace_run_sequence` |
| `frontend/src/App.tsx` | Single-page assessment workspace: polls `/api/health`, `/api/tasks`, and `/api/runs`, executes JSON or multipart runs, supports `Ctrl/Cmd+Enter` submission, shows full trace event sequence, run history replay, and safe error/blocked states |

## Dependencies

### Backend (`backend/requirements.txt`)

| Package | Constraint | Verified Installed Version | Purpose |
|---|---|---|---|
| `fastapi` | `>=0.115,<1` | `0.170.6` | REST API framework, OpenAPI docs, request validation |
| `uvicorn[standard]` | `>=0.34,<1` | `0.58.0` | ASGI server (`uvloop`, `httptools`, `watchfiles`, `pyyaml`) |
| `google-genai` | `>=1.0,<2` | `1.75.0` | Official Google GenAI Python SDK |
| `pydantic` | `>=2.10,<3` | `2.14.4` | Strict input and structured output validation |
| `python-multipart` | `>=0.0.20,<1` | `0.0.37` | Multipart form & image upload parsing |
| `pytest` | `>=8.3,<9` | `8.4.2` | Automated test runner |
| `httpx` | `>=0.28,<1` | `0.29.0` | HTTP client used by FastAPI `TestClient` |

### Frontend (`frontend/package.json`)

| Package | Range | Role |
|---|---|---|
| `react` / `react-dom` | `^18.3.1` | UI rendering |
| `lucide-react` | `^0.468.0` | Icon library |
| `vite` | `^6.0.0` (built with `6.4.6`) | Dev server and production bundler |
| `@vitejs/plugin-react` | `^4.3.4` | React Fast Refresh and JSX transform |
| `typescript` | `^5.7.2` | Static type checking (`tsc -b`) |
| `@types/react` / `@types/react-dom` | `^18.3.12` / `^18.3.1` | TypeScript DOM/React definitions |

## Environment Variables

Source template: [.env.example](../.env.example).

| Variable | Default | Scope | Description |
|---|---|---|---|
| `GEMINI_API_KEY` | *(required for live calls)* | Backend only | Google Gemini API key read strictly from process environment |
| `GEMINI_MODEL` | `gemini-2.5-flash` | Backend | Gemini model identifier passed to `generate_content` |
| `GEMINI_TIMEOUT_MS` | `20000` | Backend | SDK HTTP timeout and elapsed-duration deadline guard (ms) |
| `GEMINI_MAX_ATTEMPTS` | `3` | Backend | Maximum attempts for transient errors (`408`, `429`, `500`, `502`, `503`, `504`, `ConnectionError`) |
| `GEMINI_MAX_HOPS` | `5` | Backend | Hard cap on function-calling loop iterations |
| `GEMINI_MAX_INPUT_CHARS` | `12000` | Backend | Input prompt length/token-estimate budget cap |
| `GEMINI_MAX_IMAGE_BYTES` | `8388608` | Backend | Maximum allowed multimodal image size (8 MB) |
| `ASSESSMENT_DB_PATH` | `backend/assessment.db` (`/app/data/assessment.db` in Docker) | Backend | Path to SQLite database file |
| `STATIC_DIR` | *(unset locally; `/app/static` in Docker)* | Backend | Optional directory containing built Vite SPA bundle |
| `VITE_API_URL` | `http://localhost:8000` (build arg `""` in Docker) | Frontend (build-time) | API base URL; empty string enables same-origin requests |

## REST API Catalog

| Method | Path | Purpose | Status Codes |
|---|---|---|---|
| `GET` | `/api/health` | DB readiness & active model name (never exposes secrets) | `200`, `503` |
| `GET` | `/api/tasks` | Lists the 5 assessment tasks and descriptions | `200` |
| `POST` | `/api/runs/multimodal` | Multipart upload (`prompt`, `image`) for multimodal extraction | `200`, `413`, `415`, `422` |
| `POST` | `/api/runs/{task}` | JSON `{ "prompt": "..." }` for `sdk-setup`, `function-calls`, `response-schema`, `safety` | `200`, `404`, `422` |
| `GET` | `/api/runs` | Paginated run history (`limit` 1–100, `offset` >= 0) | `200` |
| `GET` | `/api/runs/{run_id}` | Run detail with parsed `result` and `usage` JSON | `200`, `404` |
| `GET` | `/api/runs/{run_id}/trace` | Ordered, redacted trace events for a run | `200`, `404` |
| `GET` | `/api/runs/{run_id}/evidence` | Downloadable redacted JSON attachment (`run + trace_events`) | `200`, `404` |
| `GET` | `/api/metrics` | Aggregated counts, success rate %, latency (avg/min/max), token totals, per-task & error breakdowns | `200` |
| `GET` | `/{full_path}` | SPA static file & fallback (enabled only when `STATIC_DIR` exists; `/api/*` excluded) | `200`, `404` |
