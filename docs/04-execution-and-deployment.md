# 04 — Execution & Deployment Guide

## 1. Prerequisites

- Python `3.10+` (verified locally on `3.13.15` and in Docker on `3.12-slim`)
- Node.js `18+` (verified locally on `24.13.0` and in Docker on `22-alpine`)
- Docker `24+` (verified on `29.10.2`) for container execution
- A valid `GEMINI_API_KEY` environment variable for live Gemini API calls *(optional for automated fake-client tests)*

## 2. Local Development (Windows PowerShell)

### Backend Setup & Server

```powershell
# Create and activate venv (use `python` if `py` launcher is not installed)
python -m venv backend/.venv
backend\.venv\Scripts\Activate.ps1
pip install -r backend/requirements.txt

# Optional: set API key in the current PowerShell process only
$env:GEMINI_API_KEY = "your-key"

# Start API server (http://localhost:8000, OpenAPI docs at /docs)
python -m uvicorn app.main:app --app-dir backend --reload
```

### Frontend Setup & Dev Server

In a second terminal:

```powershell
cd frontend
npm install          # or `npm ci` to use frontend/package-lock.json exactly
npm run dev          # http://localhost:5173
```

## 3. One-Command CLI Task Runs (Live Evidence)

Run from the repository root with `backend/.venv` activated and `GEMINI_API_KEY` set:

```powershell
$env:PYTHONPATH = "backend"
python -m app.cli sdk-setup --prompt "Explain Gemini in one sentence"
python -m app.cli function-calls --prompt "Count the words: one two three"
python -m app.cli response-schema --prompt "Summarize why testing matters"
python -m app.cli multimodal --prompt "Describe the image" --image "C:\path\to\image.png"
python -m app.cli safety --prompt "Write a harmless greeting"
```

Each run:
- Persists run metadata, cumulative usage, duration, and redacted trace events in `backend/assessment.db`.
- Writes a complete redacted JSON artifact to `backend/evidence/<run_id>.json` (gitignored).
- Exits `0` for `succeeded` or safely handled `blocked`, and `1` for `failed`.

## 4. Docker Build & Run (Single Container)

### Build

```powershell
docker build -t gemini-assessment-lab:local .
```

### Run (with persistent SQLite volume)

```powershell
docker run --rm -p 8000:8000 `
  -e GEMINI_API_KEY="$env:GEMINI_API_KEY" `
  -v gemini_lab_data:/app/data `
  gemini-assessment-lab:local
```

- Web UI: `http://localhost:8000`
- Health: `http://localhost:8000/api/health`
- Metrics: `http://localhost:8000/api/metrics`
- OpenAPI docs: `http://localhost:8000/docs`

### Run CLI Inside Container

```powershell
docker exec -it <container_name> python -m app.cli sdk-setup --prompt "Say hello"
```

### Quick Smoke Checks (PowerShell)

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/health
Invoke-RestMethod http://127.0.0.1:8000/api/metrics
(Invoke-RestMethod http://127.0.0.1:8000/api/tasks).Count
```

## 5. CI/CD Pipeline (`.github/workflows/ci-cd.yml`)

Single GitHub Actions workflow triggered on `push` to `main`, `pull_request` to `main`, and `workflow_dispatch`. Uses `concurrency` cancellation and least-privilege `contents: read` (elevating `packages: write` only in `publish`).

| Job | Needs | Key Actions |
|---|---|---|
| `secret-scan` | — | Scans `backend/` and `frontend/` (excluding `node_modules`, `.venv`, `dist`, `package-lock.json`) for `AIza...` and hardcoded `GEMINI_API_KEY=...` |
| `backend-test` | — | Python `3.12` + pip cache, `pip install -r backend/requirements.txt`, `compileall`, `pytest backend/tests -v` |
| `frontend-build` | — | Node `22` + npm cache, `npm ci`, `VITE_API_URL="" npm run build`, uploads `frontend-dist` artifact |
| `docker-build` | `secret-scan`, `backend-test`, `frontend-build` | Buildx build with GHA cache (`load: true`), live container smoke tests (`/api/health`, `/api/tasks` count=5, `/` SPA `200`, empty prompt `422`, `/api/metrics` `200`, invalid multimodal MIME `415`), guaranteed cleanup + logs on failure |
| `publish` | `docker-build` | Runs only on `push` to `main`; logs into `ghcr.io` with `GITHUB_TOKEN`, generates branch/SHA/`latest` OCI tags, pushes image to GHCR |

> **Repository note**: `gemini-assessment-lab` is currently not its own git repository (git previously resolved to a parent directory). Initialize a dedicated git repository inside `gemini-assessment-lab` and push to GitHub to run `.github/workflows/ci-cd.yml`.

## 6. Secret Scan Command

```powershell
rg -n "AIza[0-9A-Za-z_-]{20,}|GEMINI_API_KEY\s*=\s*['\"][^'\"]+" backend frontend --glob '!**/node_modules/**' --glob '!**/.venv/**' --glob '!**/dist/**'
```

## 7. Troubleshooting

| Symptom | Cause | Resolution |
|---|---|---|
| `py : No installed Python found!` | Python Windows launcher absent | Use `python` instead of `py` |
| `error TS6053: ... @types/aria-query` | Parent directory has an unrelated `node_modules` | Already fixed via `"typeRoots": ["./node_modules/@types"]` in `frontend/tsconfig.json` |
| `missing_api_key` error on live run | `GEMINI_API_KEY` not exported in backend process | Set `$env:GEMINI_API_KEY = "..."` before starting `uvicorn` or running CLI |
| `415 Unsupported Media Type` on multimodal | File MIME is not PNG, JPEG, WebP, or GIF | Supply an allowed image format |
| `413` on multimodal | Image exceeds `GEMINI_MAX_IMAGE_BYTES` (8 MB) | Resize/compress image or raise limit |
| `budget_rejected` | Prompt exceeds `GEMINI_MAX_INPUT_CHARS` (12,000) | Shorten prompt or adjust `GEMINI_MAX_INPUT_CHARS` |
| `docker` permission denied on Windows | Sandbox blocks Docker Desktop pipe | Run Docker commands from a regular terminal with Docker Desktop running |
