"""One-command assessment task runner; writes a redacted run artifact."""
from __future__ import annotations

import argparse
import json
import mimetypes
import sys
from pathlib import Path

from .core import ALLOWED_IMAGE_MIMES, MAX_IMAGE_BYTES, MODEL, RunRecorder, TaskFailure, connect, init_db, redact_secrets
from .tasks import TASKS


def _collect_trace(run_id: str) -> list[dict]:
    with connect() as db:
        rows = db.execute(
            "SELECT sequence,timestamp,event_type,attempt,hop,attributes_json FROM trace_events WHERE run_id=? ORDER BY sequence",
            (run_id,),
        ).fetchall()
    return [
        {
            "sequence": r["sequence"],
            "timestamp": r["timestamp"],
            "event_type": r["event_type"],
            "attempt": r["attempt"],
            "hop": r["hop"],
            "attributes": json.loads(r["attributes_json"]),
        }
        for r in rows
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run a Gemini Topic 15 assessment task")
    parser.add_argument("task", choices=TASKS)
    parser.add_argument("--prompt", required=True)
    parser.add_argument("--image", help="Image path for multimodal task")
    args = parser.parse_args(argv)
    if not args.prompt.strip():
        parser.error("prompt must be non-empty")
    init_db()
    extra = {}
    if args.task == "multimodal":
        if not args.image:
            parser.error("multimodal requires --image")
        path = Path(args.image)
        if not path.is_file():
            parser.error(f"image file not found: {path}")
        mime = mimetypes.guess_type(path.name)[0] or ""
        if mime not in ALLOWED_IMAGE_MIMES:
            parser.error("image must be PNG, JPEG, WebP, or GIF")
        file_size = path.stat().st_size
        if file_size == 0:
            parser.error("image file is empty")
        if file_size > MAX_IMAGE_BYTES:
            parser.error(f"image exceeds the {MAX_IMAGE_BYTES}-byte limit")
        extra = {"image_bytes": path.read_bytes(), "mime_type": mime}
    run = RunRecorder(args.task, args.prompt.strip())
    try:
        result = TASKS[args.task](args.prompt.strip(), run, **extra)
        run.finish("succeeded", result=result)
        output = {
            "run_id": run.id,
            "task": args.task,
            "model": MODEL,
            "status": "succeeded",
            "duration_ms": run.duration_ms(),
            "usage": run.usage or None,
            "result": result,
        }
        exit_code = 0
    except TaskFailure as exc:
        run.trace("run_failed", error_code=exc.code)
        status = "blocked" if exc.code == "safety_blocked" else "failed"
        run.finish(status, error=exc.code)
        output = {
            "run_id": run.id,
            "task": args.task,
            "model": MODEL,
            "status": status,
            "duration_ms": run.duration_ms(),
            "usage": run.usage or None,
            "error": {"code": exc.code, "message": str(exc)},
        }
        exit_code = 0 if status == "blocked" else 1
    output["trace_events"] = _collect_trace(run.id)
    output = redact_secrets(output)
    artifact_dir = Path(__file__).resolve().parents[1] / "evidence"
    artifact_dir.mkdir(exist_ok=True)
    artifact = artifact_dir / f"{run.id}.json"
    artifact.write_text(json.dumps(output, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(output, indent=2, ensure_ascii=False))
    print(f"Evidence: {artifact}")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
