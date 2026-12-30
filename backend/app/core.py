"""Shared Gemini execution controls, persistence, and assessment schemas."""
from __future__ import annotations

import hashlib
import json
import os
import random
import re
import sqlite3
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from pydantic import BaseModel, Field, ValidationError

ROOT = Path(__file__).resolve().parents[1]
_DEFAULT_DB_PATH = Path("/tmp/assessment.db") if os.getenv("VERCEL") else ROOT / "assessment.db"
DB_PATH = Path(os.getenv("ASSESSMENT_DB_PATH", str(_DEFAULT_DB_PATH)))
MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
MAX_HOPS = int(os.getenv("GEMINI_MAX_HOPS", "5"))
MAX_INPUT_CHARS = int(os.getenv("GEMINI_MAX_INPUT_CHARS", "12000"))
MAX_IMAGE_BYTES = int(os.getenv("GEMINI_MAX_IMAGE_BYTES", str(8 * 1024 * 1024)))
CALL_TIMEOUT_MS = int(os.getenv("GEMINI_TIMEOUT_MS", "20000"))
MAX_ATTEMPTS = int(os.getenv("GEMINI_MAX_ATTEMPTS", "3"))
ALLOWED_IMAGE_MIMES = frozenset({"image/png", "image/jpeg", "image/webp", "image/gif"})
_SECRET_PATTERN = re.compile(r"AIza[0-9A-Za-z_-]{20,}")


def redact_secrets(value: Any) -> Any:
    """Recursively scrub Google API key patterns from trace/log payloads."""
    if isinstance(value, str):
        return _SECRET_PATTERN.sub("[REDACTED_API_KEY]", value)
    if isinstance(value, dict):
        return {k: redact_secrets(v) for k, v in value.items()}
    if isinstance(value, list):
        return [redact_secrets(v) for v in value]
    return value


class StructuredAnswer(BaseModel):
    summary: str = Field(min_length=1)
    key_points: list[str]
    confidence: float = Field(ge=0, le=1, allow_inf_nan=False)


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    with connect() as db:
        db.execute("CREATE TABLE IF NOT EXISTS schema_migrations(version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)")
        migrations = ROOT / "migrations"
        for path in sorted(migrations.glob("[0-9]*.sql")):
            version = int(path.name.split("_", 1)[0])
            applied = db.execute("SELECT 1 FROM schema_migrations WHERE version=?", (version,)).fetchone()
            if not applied:
                db.executescript(path.read_text(encoding="utf-8"))
                db.execute("INSERT INTO schema_migrations(version,applied_at) VALUES(?,?)", (version, now()))


class RunRecorder:
    def __init__(self, task: str, prompt_summary: str):
        self.id = str(uuid.uuid4())
        self.task = task
        self.started = time.monotonic()
        self._sequence = 0
        self.usage: dict[str, Any] = {}
        fingerprint = hashlib.sha256(prompt_summary.encode("utf-8")).hexdigest()[:16]
        with connect() as db:
            db.execute("INSERT INTO assessment_runs(id,task_type,status,created_at,model,input_summary) VALUES(?,?,?,?,?,?)",
                       (self.id, task, "running", now(), MODEL, f"sha256:{fingerprint}; chars:{len(prompt_summary)}"))

    def trace(self, event: str, *, attempt: int | None = None, hop: int | None = None, **attrs: Any) -> None:
        self._sequence += 1
        safe_attrs = redact_secrets(attrs)
        with connect() as db:
            db.execute("INSERT INTO trace_events(run_id,sequence,timestamp,event_type,attempt,hop,attributes_json) VALUES(?,?,?,?,?,?,?)",
                       (self.id, self._sequence, now(), event, attempt, hop, json.dumps(safe_attrs, ensure_ascii=False, default=str)))

    def record_usage(self, usage: Any) -> None:
        """Accumulate token usage and model call counts across multi-hop runs."""
        self.usage["model_calls"] = int(self.usage.get("model_calls", 0)) + 1
        if usage is None:
            return
        for key in ("total_token_count", "prompt_token_count", "candidates_token_count"):
            val = getattr(usage, key, None)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                self.usage[key] = int(self.usage.get(key, 0)) + int(val)

    def duration_ms(self) -> int:
        return int((time.monotonic() - self.started) * 1000)

    def finish(self, status: str, result: Any = None, error: str | None = None, usage: Any = None) -> None:
        duration = self.duration_ms()
        usage = usage if usage is not None else (self.usage or None)
        with connect() as db:
            db.execute("UPDATE assessment_runs SET status=?,completed_at=?,result_json=?,error_code=?,duration_ms=?,usage_json=? WHERE id=?",
                       (status, now(), json.dumps(redact_secrets(result), ensure_ascii=False, default=str) if result is not None else None,
                        error, duration, json.dumps(usage, default=str) if usage is not None else None, self.id))


class TaskFailure(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _is_transient(exc: Exception) -> bool:
    status = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    return status in (408, 429, 500, 502, 503, 504) or isinstance(exc, (TimeoutError, ConnectionError))


def create_client():
    """Create the only production Gemini client; credentials are environment-only."""
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise TaskFailure("missing_api_key", "Set GEMINI_API_KEY in the backend process environment.")
    from google import genai
    from google.genai import types
    return genai.Client(api_key=key, http_options=types.HttpOptions(timeout=CALL_TIMEOUT_MS))


def generate(rec: RunRecorder, *, contents: Any, config: Any = None, client: Any = None):
    """Bounded transient retry. SDK-level HTTP timeout plus elapsed deadline guard."""
    client = client or create_client()
    for attempt in range(1, MAX_ATTEMPTS + 1):
        started = time.monotonic()
        rec.trace("model_call_started", attempt=attempt, model=MODEL, timeout_ms=CALL_TIMEOUT_MS)
        try:
            response = client.models.generate_content(model=MODEL, contents=contents, config=config)
            elapsed = int((time.monotonic() - started) * 1000)
            if elapsed > CALL_TIMEOUT_MS + 1000:
                rec.trace("timeout", attempt=attempt, duration_ms=elapsed)
                raise TaskFailure("timeout", "Gemini request exceeded the configured timeout.")
            usage = getattr(response, "usage_metadata", None)
            rec.record_usage(usage)
            rec.trace("model_call_completed", attempt=attempt, duration_ms=elapsed,
                      usage=getattr(usage, "total_token_count", None))
            return response
        except TaskFailure:
            raise
        except Exception as exc:
            if isinstance(exc, TimeoutError) or "timeout" in type(exc).__name__.lower():
                rec.trace("timeout", attempt=attempt, duration_ms=int((time.monotonic() - started) * 1000))
                raise TaskFailure("timeout", "Gemini request exceeded the configured timeout.") from exc
            transient = _is_transient(exc)
            rec.trace("model_call_failed", attempt=attempt, transient=transient, error_type=type(exc).__name__,
                      status_code=getattr(exc, "status_code", None) or getattr(exc, "code", None))
            if not transient:
                raise TaskFailure("provider_error", "Gemini request failed; inspect the redacted trace and backend logs.") from exc
            if attempt >= MAX_ATTEMPTS:
                raise TaskFailure("retry_exhausted", f"Gemini request exhausted {MAX_ATTEMPTS} retry attempts.") from exc
            delay = min(0.25 * (2 ** (attempt - 1)) + random.random() * 0.15, 2.0)
            rec.trace("retry_scheduled", attempt=attempt, delay_ms=int(delay * 1000))
            time.sleep(delay)
    raise TaskFailure("retry_exhausted", "Gemini request attempts were exhausted.")


def budget_check(prompt: str, rec: RunRecorder) -> None:
    estimate = max(1, len(prompt) // 4)
    if len(prompt) > MAX_INPUT_CHARS or estimate > MAX_INPUT_CHARS // 4:
        rec.trace("budget_rejected", estimated_tokens=estimate, max_chars=MAX_INPUT_CHARS)
        raise TaskFailure("budget_rejected", f"Input exceeds the configured {MAX_INPUT_CHARS}-character budget.")


def validate_answer(value: Any, rec: RunRecorder) -> dict[str, Any]:
    try:
        parsed = value if isinstance(value, dict) else json.loads(value)
        return StructuredAnswer.model_validate(parsed).model_dump()
    except (ValueError, TypeError, ValidationError) as exc:
        rec.trace("output_quarantined", error_type=type(exc).__name__)
        raise TaskFailure("schema_invalid", "Gemini output did not pass the required response schema.") from exc


def text_of(response: Any) -> str:
    text = getattr(response, "text", None)
    if isinstance(text, str) and text.strip():
        return text
    raise TaskFailure("empty_response", "Gemini returned no text content.")


_BLOCK_REASONS = ("SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII")


def block_reason(response: Any) -> str | None:
    for candidate in getattr(response, "candidates", None) or []:
        reason = getattr(candidate, "finish_reason", None)
        if reason:
            reason_str = str(reason).upper()
            if any(token in reason_str for token in _BLOCK_REASONS):
                return str(reason)
    feedback = getattr(response, "prompt_feedback", None)
    fb_reason = getattr(feedback, "block_reason", None) if feedback else None
    if fb_reason and "BLOCK" in str(fb_reason).upper():
        return str(fb_reason)
    if fb_reason and any(token in str(fb_reason).upper() for token in _BLOCK_REASONS):
        return str(fb_reason)
    return None


def blocked(response: Any) -> bool:
    return block_reason(response) is not None


def ensure_not_blocked(response: Any, rec: RunRecorder) -> None:
    reason = block_reason(response)
    if reason is not None:
        rec.trace("safety_blocked", provider_reason=reason)
        raise TaskFailure("safety_blocked", "Gemini blocked this response; the run completed safely.")

