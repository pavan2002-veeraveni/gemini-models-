# Gemini Models Assessment — Context, Architecture, Workflow, and Agent Prompt

## 1. Project context

Build an assessment-ready web application for **Topic 15 — Implement Gemini Models in Code**. It must demonstrate real calls through Google's `google-genai` SDK and make the five assessed mechanisms visible and repeatable:

1. SDK setup and environment-only credentials.
2. Gemini function declarations with a bounded tool execution loop.
3. JSON response schema enforcement and parsed-object validation.
4. Image-plus-text multimodal input with structured extraction.
5. Safety settings and graceful handling of blocked responses.

Every task must have runnable backend code, an automated success and failure test, and saved evidence. Include step/hop limits, request timeouts, capped exponential retries for transient errors, token/request budgeting, output validation, and structured traces. Never put API keys in source, browser code, logs, database rows, or committed fixtures. The bonus path may connect a Topic 1 agent loop if that codebase is supplied; do not invent or simulate it.

The supplied starter is a Python `google-genai` example with a `word_count` function and a maximum of five hops. Extend its actual mechanism rather than replacing it with mocks in the application path. Mocks are appropriate for deterministic automated tests; a documented live mode must make real Gemini calls.

## 2. Product scope and default technical choices

Unless an existing repository establishes different choices, implement:

- **Frontend:** React + TypeScript + Vite, responsive dashboard, task-specific forms, run history, trace/evidence viewer.
- **Backend:** Python 3.10+ with FastAPI, Pydantic models, `google-genai`, and pytest.
- **Database:** SQLite for local, single-user assessment runs, using SQLAlchemy or SQLModel and migrations. Keep the schema PostgreSQL-compatible for a later hosted deployment. Store metadata and results, not API keys or raw image bytes.
- **Image handling:** validate type and size, process in memory or in a temporary location, and remove temporary files after the request. Persist only safe metadata and structured extracted fields by default.
- **Configuration:** `.env.example` with variable names and safe defaults only; actual `GEMINI_API_KEY` is read from the process environment. Never expose it through a frontend environment variable or API response.
- **Run model:** each task execution gets a run ID and status. Keep the user-facing request synchronous if it completes within the configured timeout; do not add a queue or extra infrastructure unless the repository or measured workload requires it.

Keep each assessment task independently runnable through a documented CLI command, in addition to being callable through the API. The web interface is an orchestration and evidence surface; the Python modules remain the source of truth for the assessed Gemini behavior.

## 3. System architecture

```mermaid
flowchart LR
    U[Student / Examiner] -->|HTTPS| FE[React assessment UI]
    FE -->|REST JSON; multipart for image| API[FastAPI backend]
    API --> AUTH[Config and request validation]
    AUTH --> SVC[Task services]
    SVC --> SDK[google-genai client]
    SDK --> GM[Gemini API]
    SVC --> DB[(SQLite / PostgreSQL)]
    SVC --> OBS[Structured logs and traces]
    DB --> API
    OBS --> API
    API --> FE
```

### Component boundaries

- **Frontend** renders task instructions, input controls, run status, validated result, safety/block status, trace events, and evidence download links. It never calls Gemini directly.
- **API layer** validates input, checks size/budget, creates run records, invokes task services, and returns typed results. It maps expected provider failures to safe error responses.
- **Task services** own the five techniques and share a Gemini client wrapper for config, retry, timeout, trace, and output hygiene.
- **Persistence layer** stores run metadata, status, timestamps, task type, safe input summary/hash, validated output, error category, and trace/evidence references. Apply retention limits and avoid persisting sensitive image content.
- **Gemini adapter** is the only layer that constructs SDK requests. It uses environment-only credentials and an injectable client interface so tests can use a fake client without weakening live execution.

### Suggested repository layout

```text
frontend/
  src/{components,pages,api,types}/
backend/
  app/{api,core,db,models,schemas,services,tasks}/
  tests/
  scripts/
  evidence/
  pyproject.toml
  README.md
.env.example
compose.yaml                 # optional local convenience only
```

Do not create a second overlapping client implementation for the CLI. CLI commands and HTTP endpoints should call the same task services.

## 4. Functional requirements mapped to UI and backend

| Assessment task | User workflow | Backend behavior | Required proof |
|---|---|---|---|
| SDK setup | Submit a short prompt and inspect model/config result | Initialize `google-genai` from env; use documented model/config; enforce timeout, retry cap, request budget, and safe error conversion | Live CLI output, API run, success/failure test |
| Function declarations | Submit a goal that requires a tool, such as counting words | Declare `word_count`; inspect returned calls; dispatch only allowlisted tools; append tool result and continue for no more than configured hops | Trace showing model call, tool call/result, final response or hop-limit termination; success/failure tests |
| Response schema | Submit a prompt for a typed object | Request JSON/schema mode and validate parsed output with Pydantic/JSON Schema before returning it | Valid result and quarantined invalid-result example; success/failure tests |
| Multimodal | Upload an allowed image and ask for named fields | Send image plus text to Gemini; validate extracted fields; enforce MIME/size/budget limits; clean temporary content | Saved structured result and run trace; success/failure tests |
| Safety settings | Submit a controlled input that exercises provider safety handling | Set documented safety configuration; check finish/block metadata before reading text; return a typed blocked status without crashing | Blocked-response evidence and safe UI state; success/failure tests |

Do not promise a specific prompt will be blocked across model versions. For deterministic tests, use a fake SDK response that represents a blocked result; provide a clearly labeled optional live demonstration and record the observed provider metadata.

### Shared guardrails

- **Step limit:** hard cap on model/tool hops; record a terminal `step_limit_reached` event.
- **Timeout:** configure a per-call deadline; record `timeout` with duration and return a safe failure status.
- **Retry:** retry only classified transient failures, with exponential backoff and jitter, capped attempts, and trace entries. Do not retry validation, safety, or ordinary client errors.
- **Budget:** cap request size and estimated input tokens before calling Gemini. If the SDK exposes usage metadata, record actual usage after the call. Reject over-budget work before provider invocation and log a reason code, not raw sensitive content.
- **Validation:** validate every model-produced structured value before returning or persisting it as a successful result. Store invalid output only as a redacted/quarantined diagnostic if policy allows; never present it as trusted result.
- **Traceability:** structured events include run ID, task, attempt, hop, model, elapsed time, outcome, usage if available, and tool name. Do not log secrets, full sensitive prompts, image bytes, or unredacted provider headers.
- **Secret hygiene:** credentials only from process environment; `.env` ignored by git; redact secret-shaped values in error logging. Include a source scan command in the README/evidence checklist.

## 5. Data model and API outline

### Minimal relational model

- `assessment_runs`: `id`, `task_type`, `status`, `created_at`, `completed_at`, `model`, safe input summary/hash, validated result JSON, error code, duration, usage metadata.
- `trace_events`: `id`, `run_id`, sequence, timestamp, event type, attempt/hop, safe structured attributes. Foreign key to `assessment_runs` with cascade cleanup.
- `evidence_artifacts`: `id`, `run_id`, artifact kind, relative storage key, MIME type, size, created time. No key material. Keep artifact storage local for assessment unless deployment needs object storage.

Use migrations, indexes for run list/filter and trace ordering, and explicit retention/cleanup behavior. Do not store unbounded traces or uploaded originals.

### REST endpoints

- `GET /api/health` — backend and database readiness; never disclose secrets.
- `GET /api/tasks` — task descriptions and input constraints.
- `POST /api/runs/sdk-setup`
- `POST /api/runs/function-calls`
- `POST /api/runs/response-schema`
- `POST /api/runs/multimodal` — multipart image + text.
- `POST /api/runs/safety`
- `GET /api/runs` — paginated run history with safe summaries.
- `GET /api/runs/{run_id}` — status and validated result.
- `GET /api/runs/{run_id}/trace` — ordered, redacted trace events.
- `GET /api/runs/{run_id}/evidence` — generated text/JSON evidence downloads with safe content disposition.

Return a consistent envelope, for example `{run_id, task, status, result, error, trace_summary}`. Use appropriate 4xx responses for invalid input/budget rejection and typed run statuses for provider timeout, safety block, exhausted retries, and schema failure. Do not return raw stack traces to the browser.

## 6. Workflow pipeline

```mermaid
flowchart TD
    A[User selects task and enters input] --> B[Frontend client validation]
    B --> C[API validates schema, file, and size]
    C --> D[Create run record]
    D --> E[Budget and safety preflight]
    E -->|Rejected| Z[Persist reason and show safe failure]
    E -->|Accepted| F[Task service constructs Gemini request]
    F --> G[Gemini adapter: timeout + capped transient retry]
    G --> H{Provider outcome}
    H -->|Transient error| G
    H -->|Timeout / blocked / provider error| I[Normalize outcome and trace]
    H -->|Function calls| J[Allowlist and execute tools]
    J --> K{Hop cap reached?}
    K -->|No| F
    K -->|Yes| I
    H -->|Candidate output| L[Parse and validate schema / safety metadata]
    L -->|Invalid| I
    L -->|Valid| M[Persist validated result and evidence]
    I --> N[Persist failure status and evidence]
    M --> O[Return result to UI]
    N --> O
    O --> P[Render result, trace, and reproducible command]
```

1. **Select and validate:** UI collects task-specific input and provides visible limits. Backend repeats all validation; frontend validation is only a convenience.
2. **Create traceable run:** assign a run ID and persist `queued`/`running` state before external calls.
3. **Preflight:** estimate request budget, validate uploaded image metadata, and reject invalid/oversized requests before Gemini.
4. **Execute:** call the task module through the shared adapter with timeout and capped retry. For function calls, execute only declared local implementations and enforce hop limits.
5. **Interpret:** inspect provider finish/block metadata, parse the response, and validate the result. A safety block is a normal typed outcome, not an unhandled exception.
6. **Persist:** save validated outputs, safe diagnostics, usage, trace events, and evidence. Quarantine invalid output from normal result display.
7. **Present:** show status, output, timing/usage where available, trace, CLI command, and evidence artifact. Make failure reason and next action understandable.

## 7. Implementation workflow for the coding agent

1. Read repository instructions (`AGENTS.md`), README, manifests, existing tests, and git status. Report what exists before changing architecture.
2. Translate supplied requirements into a checklist and record any conflicts with the existing codebase. Prefer existing conventions and dependencies; do not rewrite an established app without need.
3. Propose/record the smallest coherent architecture and data model. Keep assessment task modules independently runnable and share cross-cutting behavior through one adapter.
4. Implement incrementally in this order: configuration/client; common schemas/logging/budget/timeout/retry; one task vertical slice; remaining task modules; persistence/API; frontend; evidence/README.
5. Add or update automated tests for each task's success and failure, shared guardrails, API validation, persistence, and UI states. Use deterministic fake clients for automated tests and a separate opt-in live integration mode.
6. Run the requested checks, capture reproducible command output, verify migrations and frontend/backend startup, and scan source for accidental credentials. Do not claim live model proof if no key/network is available; clearly mark that evidence as pending and leave a runnable command.
7. Update documentation with setup, environment variables, database migration, run commands, test commands, evidence locations, limitations, and the optional Topic 1 integration point.
8. Keep changes scoped, inspect the final diff, and summarize files, architecture, commands run, results, and any blocker.

## 8. Copy/paste master prompt for an implementation agent

```text
You are the implementation agent for “Topic 15 — Implement Gemini Models in Code”. Build a complete, runnable, assessment-ready full stack application in the repository I provide.

FIRST: inspect the full codebase, AGENTS.md files, README, manifests, existing tests, and git status. Treat the existing codebase and user-provided requirement text as authoritative. Reuse established language/framework/style and preserve working behavior. If no app exists, use React + TypeScript + Vite for the frontend, Python 3.10+ + FastAPI for the backend, google-genai for Gemini, Pydantic for validation, pytest for backend tests, and SQLite with migrations for local persistence. State assumptions in README. Do not ask me to choose routine implementation details; make a sound, reversible choice and proceed.

GOAL: deliver a full stack application that proves all five assessment tasks using real Google Gemini SDK mechanisms:
1. SDK client/configuration with GEMINI_API_KEY from process environment only.
2. Function declarations and an actual returned-function-call execution loop using an allowlist, with a hard maximum of five hops by default.
3. Enforced JSON response schema and validation of parsed output before returning it.
4. Image plus text sent to Gemini and validated structured field extraction.
5. Configured safety settings, detection of a blocked response, and graceful non-crashing handling.

Implement the core task services in Python so each can run from one documented CLI command and the API calls the same service code. The frontend must not call Gemini directly. Build a clear task dashboard with input forms, status, result, error state, run history, trace viewer, and evidence access. Make multimodal upload validation and safety-block status clear.

ARCHITECTURE: keep frontend and backend separately runnable. Use a typed REST API. Add a persistent database for run metadata, statuses, validated results, usage metadata, and ordered trace events. Use migrations, indexes, and retention/cleanup. Do not persist API keys or image bytes. Avoid additional infrastructure unless the repository or evidence demonstrates it is needed. Define clean boundaries for frontend, API, task services, Gemini adapter, persistence, and traces.

SHARED GUARDRAILS IN EVERY TASK:
- Per-call timeout and a bounded overall execution.
- Capped exponential backoff with jitter only for transient errors; do not retry validation, safety, or ordinary client errors.
- Request/token budget check before provider invocation; log budget rejection without logging sensitive input.
- Strict output validation; never return unvalidated model output as a successful result.
- Structured, redacted trace for every model/tool call with run ID, attempt/hop, model, duration, outcome, and usage if available.
- Secrets only from environment variables; never expose them to the browser, logs, API responses, database, or source control.
- Allowlisted local tool dispatch and bounded tool loops.
- Safe typed handling of timeout, exhausted retries, provider errors, invalid schema, and safety-block outcomes.

ASSESSMENT EVIDENCE: for each of the five tasks, provide runnable source, a documented single command, an automated success test and failure test, and saved reproducible output/artifact. Include a retry excerpt, timeout example, budget rejection, step-limit ending, invalid output quarantine, and a source secret-scan command/output. Automated tests must be deterministic with an injected fake SDK client; also provide an opt-in live command that uses the real SDK and environment key. Never fake the central mechanism in the production execution path. Do not claim live evidence unless a real call ran successfully. A safety block can be tested with a deterministic fake provider response; label any live safety demonstration as model-dependent. If Topic 1 agent code is present, inspect it and implement the bonus integration as a real goal path with a trace. If absent, document the integration seam rather than inventing Topic 1 code.

WORK ORDER: inspect and plan; implement configuration and common adapter; implement/test each task service; add persistence and migrations; add API; add frontend; document startup and evidence; run checks; inspect final diff. Keep changes incremental and avoid unnecessary dependencies or rewrites. Use clear names, small functions, type hints, and maintainable error handling.

Before finishing, verify and report:
- exact commands to install, migrate, run backend, run frontend, run tests, run each CLI task, and run live mode;
- which checks actually passed and their output/evidence paths;
- whether a live Gemini key/call was available;
- database tables and API endpoints;
- any remaining limitation or blocked evidence;
- concise summary of files and behavior changed.

Do not stop after producing a plan. Implement the application in the supplied repository and leave it in a reviewable, runnable state. Never place real secrets in files. Do not silently omit assessment guardrails or mark a task complete without code and evidence.
```

## 9. Acceptance checklist

- [ ] Existing repository conventions were inspected and followed.
- [ ] Frontend and backend start with documented commands.
- [ ] Database migration and run history work.
- [ ] All five task modules are real, independently runnable SDK implementations.
- [ ] Each task has automated success and failure coverage.
- [ ] Shared timeout, retry, budget, validation, trace, and secret-handling guardrails are implemented and evidenced.
- [ ] Tool calls are allowlisted and hop-bounded.
- [ ] Image content is validated and not unnecessarily persisted.
- [ ] Safety blocks render as controlled results.
- [ ] Evidence is reproducible and distinguishes mocked tests from live calls.
- [ ] No credential is present in source, frontend bundle, trace, or saved artifacts.
- [ ] Optional Topic 1 integration is real if the Topic 1 codebase is available.
