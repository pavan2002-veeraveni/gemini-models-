from __future__ import annotations

import json
import mimetypes
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .core import ALLOWED_IMAGE_MIMES, MAX_IMAGE_BYTES, MODEL, RunRecorder, TaskFailure, connect, init_db, redact_secrets
from .tasks import TASKS

@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(title="Gemini Assessment Lab", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_credentials=False, allow_methods=["GET", "POST"], allow_headers=["*"])


def row_dict(row: Any) -> dict[str, Any]:
    return {key: row[key] for key in row.keys()}


def execute(task: str, prompt: str, **extra: Any) -> dict[str, Any]:
    if task not in TASKS:
        raise HTTPException(404, "Unknown assessment task.")
    rec = RunRecorder(task, prompt)
    try:
        result = TASKS[task](prompt, rec, **extra)
        rec.finish("succeeded", result=result)
        return {"run_id": rec.id, "task": task, "status": "succeeded", "result": result,
                "error": None, "trace_summary": {"events": rec._sequence}}
    except TaskFailure as exc:
        rec.trace("run_failed", error_code=exc.code)
        status = "blocked" if exc.code == "safety_blocked" else "failed"
        rec.finish(status, error=exc.code)
        return {"run_id": rec.id, "task": task, "status": status, "result": None,
                "error": {"code": exc.code, "message": str(exc)}, "trace_summary": {"events": rec._sequence}}
    except Exception as exc:
        rec.trace("run_failed", error_code="internal_error", error_type=type(exc).__name__)
        rec.finish("failed", error="internal_error")
        return {"run_id": rec.id, "task": task, "status": "failed", "result": None,
                "error": {"code": "internal_error", "message": "Task failed unexpectedly. See redacted trace."},
                "trace_summary": {"events": rec._sequence}}


@app.get("/api/health")
def health() -> dict[str, Any]:
    try:
        with connect() as db:
            db.execute("SELECT 1")
        return {"status": "ok", "database": "ready", "model": MODEL}
    except Exception:
        raise HTTPException(503, "Database is unavailable.")


@app.get("/api/tasks")
def tasks() -> list[dict[str, str]]:
    names = [
        ("sdk-setup", "SDK setup", "Verify a Gemini request through the configured Python SDK."),
        ("function-calls", "Function declarations", "Let Gemini call the allowlisted word_count tool."),
        ("response-schema", "Response schema", "Require and validate a JSON answer shape."),
        ("multimodal", "Multimodal extraction", "Send an image with a prompt and validate extracted fields."),
        ("safety", "Safety handling", "Observe configured safety behavior and handle blocks gracefully."),
    ]
    return [{"id": i, "title": title, "description": description} for i, title, description in names]


@app.post("/api/runs/multimodal")
async def create_multimodal_run(prompt: str = Form(...), image: UploadFile = File(...)) -> dict[str, Any]:
    if not prompt.strip():
        raise HTTPException(422, "prompt must be non-empty.")
    mime = image.content_type or mimetypes.guess_type(image.filename or "")[0] or ""
    if mime not in ALLOWED_IMAGE_MIMES:
        raise HTTPException(415, "Image must be PNG, JPEG, WebP, or GIF.")
    content = await image.read(MAX_IMAGE_BYTES + 1)
    if len(content) > MAX_IMAGE_BYTES:
        raise HTTPException(413, f"Image exceeds the {MAX_IMAGE_BYTES}-byte limit.")
    if not content:
        raise HTTPException(422, "Image is empty.")
    return execute("multimodal", prompt.strip(), image_bytes=content, mime_type=mime)


@app.post("/api/runs/{task}")
def create_run(task: str, body: dict[str, Any]) -> dict[str, Any]:
    prompt = body.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        raise HTTPException(422, "prompt must be a non-empty string.")
    return execute(task, prompt.strip())


@app.get("/api/runs")
def list_runs(limit: int = 30, offset: int = 0) -> list[dict[str, Any]]:
    limit = max(1, min(limit, 100))
    with connect() as db:
        rows = db.execute("SELECT id,task_type,status,created_at,completed_at,model,error_code,duration_ms FROM assessment_runs ORDER BY created_at DESC LIMIT ? OFFSET ?",
                          (limit, max(0, offset))).fetchall()
    return [row_dict(r) for r in rows]


@app.get("/api/runs/{run_id}")
def get_run(run_id: str) -> dict[str, Any]:
    with connect() as db:
        row = db.execute("SELECT * FROM assessment_runs WHERE id=?", (run_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Run not found.")
    value = row_dict(row)
    raw_result = value.pop("result_json", None)
    raw_usage = value.pop("usage_json", None)
    value["result"] = json.loads(raw_result) if raw_result else None
    value["usage"] = json.loads(raw_usage) if raw_usage else None
    return value


@app.get("/api/metrics")
def get_metrics() -> dict[str, Any]:
    with connect() as db:
        rows = db.execute("SELECT task_type,status,duration_ms,error_code,usage_json FROM assessment_runs").fetchall()
    total = len(rows)
    by_status: dict[str, int] = {"succeeded": 0, "blocked": 0, "failed": 0, "running": 0}
    by_task: dict[str, dict[str, Any]] = {}
    errors: dict[str, int] = {}
    latencies: list[int] = []
    tokens = {"prompt_token_count": 0, "candidates_token_count": 0, "total_token_count": 0, "model_calls": 0}
    for row in rows:
        status = row["status"]
        by_status[status] = by_status.get(status, 0) + 1
        task = row["task_type"]
        bucket = by_task.setdefault(task, {
            "total": 0, "succeeded": 0, "blocked": 0, "failed": 0,
            "avg_latency_ms": None, "total_tokens": 0, "model_calls": 0, "_latencies": [],
        })
        bucket["total"] += 1
        if status in ("succeeded", "blocked", "failed"):
            bucket[status] += 1
        if row["duration_ms"] is not None:
            dur = int(row["duration_ms"])
            latencies.append(dur)
            bucket["_latencies"].append(dur)
        if row["error_code"]:
            errors[row["error_code"]] = errors.get(row["error_code"], 0) + 1
        if row["usage_json"]:
            usage = json.loads(row["usage_json"])
            for key in tokens:
                val = usage.get(key)
                if isinstance(val, (int, float)) and not isinstance(val, bool):
                    tokens[key] += int(val)
            if isinstance(usage.get("total_token_count"), (int, float)) and not isinstance(usage.get("total_token_count"), bool):
                bucket["total_tokens"] += int(usage["total_token_count"])
            if isinstance(usage.get("model_calls"), (int, float)) and not isinstance(usage.get("model_calls"), bool):
                bucket["model_calls"] += int(usage["model_calls"])
    for bucket in by_task.values():
        lats = bucket.pop("_latencies")
        bucket["avg_latency_ms"] = round(sum(lats) / len(lats), 1) if lats else None
    completed = by_status["succeeded"] + by_status["blocked"] + by_status["failed"]
    return {
        "total_runs": total,
        "counts": by_status,
        "success_rate_pct": round((by_status["succeeded"] / completed) * 100, 1) if completed else 0.0,
        "latency_ms": {
            "avg": round(sum(latencies) / len(latencies), 1) if latencies else None,
            "min": min(latencies) if latencies else None,
            "max": max(latencies) if latencies else None,
        },
        "tokens": tokens,
        "by_task": by_task,
        "errors": errors,
    }


@app.get("/api/runs/{run_id}/trace")
def get_trace(run_id: str) -> list[dict[str, Any]]:
    with connect() as db:
        exists = db.execute("SELECT 1 FROM assessment_runs WHERE id=?", (run_id,)).fetchone()
        if not exists:
            raise HTTPException(404, "Run not found.")
        rows = db.execute("SELECT sequence,timestamp,event_type,attempt,hop,attributes_json FROM trace_events WHERE run_id=? ORDER BY sequence", (run_id,)).fetchall()
    return [{**row_dict(r), "attributes": json.loads(r["attributes_json"])} for r in rows]


@app.get("/api/runs/{run_id}/evidence")
def get_evidence(run_id: str) -> JSONResponse:
    run = get_run(run_id)
    trace = get_trace(run_id)
    safe_name = "".join(ch for ch in run_id if ch.isalnum() or ch == "-") or "run"
    payload = redact_secrets({**run, "trace_events": trace})
    return JSONResponse(
        content=payload,
        headers={"Content-Disposition": f'attachment; filename="evidence-{safe_name}.json"'},
    )


_STATIC_DIR = Path(os.getenv("STATIC_DIR", "")) if os.getenv("STATIC_DIR") else None
if _STATIC_DIR and _STATIC_DIR.is_dir():
    _assets = _STATIC_DIR / "assets"
    if _assets.is_dir():
        app.mount("/assets", StaticFiles(directory=_assets), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str):
        if full_path.startswith("api/") or full_path == "api":
            raise HTTPException(404, "Not found.")
        candidate = (_STATIC_DIR / full_path).resolve()
        if full_path and candidate.is_file() and _STATIC_DIR.resolve() in candidate.parents:
            return FileResponse(candidate)
        index = _STATIC_DIR / "index.html"
        if index.is_file():
            return FileResponse(index)
        raise HTTPException(404, "Frontend bundle not found.")

