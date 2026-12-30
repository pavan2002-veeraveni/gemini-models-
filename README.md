# Gemini Assessment Lab

Assessment workspace for Topic 15. The backend contains five runnable Python implementations using the Google `google-genai` SDK; the React frontend submits runs and displays safe results, trace events, and history.

## Requirements

- Python 3.10 or newer
- Node.js 18 or newer
- A Gemini API key for live model calls (optional for the automated fake-client tests)

## Run locally (PowerShell)

```powershell
# Set the key in this PowerShell process; do not paste a real key into a source file.
$env:GEMINI_API_KEY = "your-key"
py -m venv backend/.venv
backend/.venv/Scripts/Activate.ps1
pip install -r backend/requirements.txt
python -m uvicorn app.main:app --app-dir backend --reload
```

In another terminal:

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. The API is `http://localhost:8000`; interactive API docs are at `/docs`. SQLite initializes automatically at `backend/assessment.db` (override with `ASSESSMENT_DB_PATH`).

## One-command task runs

From the repository root, after activating the backend environment and setting `GEMINI_API_KEY`:

```powershell
$env:PYTHONPATH = "backend"
python -m app.cli sdk-setup --prompt "Explain Gemini in one sentence"
python -m app.cli function-calls --prompt "Count the words: one two three"
python -m app.cli response-schema --prompt "Summarize why testing matters"
python -m app.cli multimodal --prompt "Describe the image" --image "C:\path\to\image.png"
python -m app.cli safety --prompt "Write a harmless greeting"
```

Each command writes a JSON result artifact to `backend/evidence/` and records run/trace data in SQLite. Evidence artifacts and the local database are ignored by git. Use a harmless, authorized image for the multimodal check.

## Tests and checks

```powershell
$env:PYTHONPATH = "backend"
pytest backend/tests -q
cd frontend
npm run build
```

Automated tests use deterministic fake SDK responses and do not need a key. Live CLI and UI runs call Gemini. Safety behavior depends on the provider/model; the fake blocked-response test is deterministic, and the live task reports provider finish metadata when a block occurs.

## Guardrails

- SDK credentials are read only from `GEMINI_API_KEY` in the backend process.
- Requests are bounded by configured input/image limits, timeout, retry attempts, and tool hops.
- Only the declared `word_count` function can run.
- Structured responses are validated before successful return or persistence.
- Trace rows contain model/tool metadata and redacted error types, not raw prompts, image bytes, or credentials.
- Images are sent in memory and are not stored in the database.
- Failed validation is recorded as a quarantined trace event; invalid values are not returned as successful results.

## API

- `GET /api/health`, `GET /api/tasks`
- `POST /api/runs/{sdk-setup|function-calls|response-schema|safety}` with `{ "prompt": "..." }`
- `POST /api/runs/multimodal` as multipart fields `prompt` and `image`
- `GET /api/runs`, `GET /api/runs/{run_id}`, `GET /api/runs/{run_id}/trace`

The optional Topic 1 agent integration is not included because no Topic 1 codebase was provided. The task services are exposed as callable functions for that integration.

## Secret scan

```powershell
rg -n "AIza[0-9A-Za-z_-]{20,}|GEMINI_API_KEY\s*=\s*['\"][^'\"]+" backend frontend --glob '!**/node_modules/**'
```

The scan should find variable names and documentation placeholders only, never a real credential.
