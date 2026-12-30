"""Boundary, static-SPA, DB lifecycle, redaction, and CLI edge-case tests."""
from __future__ import annotations

import importlib
import json
import sqlite3
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient

from app import cli, core, main, tasks
from app.core import RunRecorder, TaskFailure, _is_transient, budget_check, connect, init_db, redact_secrets


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    monkeypatch.setattr("app.core.DB_PATH", tmp_path / "edge.sqlite")
    init_db()


def _response(text: str = "ok", calls=None, finish: str = "STOP", usage=None):
    return NS(
        text=text,
        function_calls=calls or [],
        candidates=[NS(content="c", finish_reason=finish)],
        usage_metadata=usage,
        prompt_feedback=None,
    )


def _fake_client(*responses):
    queue = list(responses)
    return NS(
        models=NS(
            generate_content=lambda **kwargs: queue.pop(0)
        )
    )


# --- Database lifecycle & connection cleanup ---

def test_init_db_is_idempotent_and_connect_rolls_back_on_error():
    init_db()
    init_db()
    with connect() as db:
        versions = [r[0] for r in db.execute("SELECT version FROM schema_migrations").fetchall()]
    assert versions == [1]

    rec = RunRecorder("sdk-setup", "rollback check")
    with pytest.raises(RuntimeError):
        with connect() as db:
            db.execute("UPDATE assessment_runs SET status='should_rollback' WHERE id=?", (rec.id,))
            raise RuntimeError("boom")
    with connect() as db:
        row = db.execute("SELECT status FROM assessment_runs WHERE id=?", (rec.id,)).fetchone()
    assert row["status"] == "running"


def test_connect_closes_sqlite_connection_after_context():
    with connect() as db:
        db.execute("SELECT 1")
    with pytest.raises(sqlite3.ProgrammingError):
        db.execute("SELECT 1")


# --- Budget & image boundary values ---

def test_budget_check_exact_boundary_values():
    rec_ok = RunRecorder("sdk-setup", "boundary")
    budget_check("a" * core.MAX_INPUT_CHARS, rec_ok)

    rec_over = RunRecorder("sdk-setup", "over boundary")
    with pytest.raises(TaskFailure) as err:
        budget_check("a" * (core.MAX_INPUT_CHARS + 1), rec_over)
    assert err.value.code == "budget_rejected"


def test_multimodal_accepts_exact_max_image_bytes(monkeypatch):
    monkeypatch.setattr(core, "MAX_IMAGE_BYTES", 16)
    monkeypatch.setattr(tasks, "MAX_IMAGE_BYTES", 16)
    client = _fake_client(_response('{"summary":"tiny","key_points":["ok"],"confidence":0.7}'))
    result = tasks.multimodal("desc", RunRecorder("multimodal", "boundary"), image_bytes=b"x" * 16, mime_type="image/webp", client=client)
    assert result["summary"] == "tiny"


def test_multimodal_api_guesses_mime_from_filename_and_supports_jpeg():
    valid_json = '{"summary":"photo","key_points":["light"],"confidence":0.9}'
    original = core.create_client
    core.create_client = lambda: _fake_client(_response(valid_json))
    try:
        with TestClient(main.app) as client:
            resp = client.post(
                "/api/runs/multimodal",
                data={"prompt": "extract"},
                files={"image": ("photo.jpg", b"\xff\xd8\xff\xe0fakejpeg", "")},
            )
            assert resp.status_code == 200
            assert resp.json()["result"]["summary"] == "photo"
    finally:
        core.create_client = original


# --- Elapsed-deadline timeout & transient error classification ---

def test_elapsed_deadline_timeout_triggers_even_without_exception(monkeypatch):
    clock = iter([0.0, 0.0, (core.CALL_TIMEOUT_MS / 1000.0) + 5.0])
    monkeypatch.setattr("app.core.time.monotonic", lambda: next(clock))
    rec = RunRecorder("sdk-setup", "slow call")
    with pytest.raises(TaskFailure) as err:
        core.generate(rec, contents="hi", client=_fake_client(_response("too late")))
    assert err.value.code == "timeout"
    with connect() as db:
        events = [r[0] for r in db.execute("SELECT event_type FROM trace_events WHERE run_id=?", (rec.id,)).fetchall()]
    assert "timeout" in events


def test_is_transient_classifies_http_codes_and_exceptions():
    for status in (408, 429, 500, 502, 503, 504):
        err_status = type("Err", (Exception,), {"status_code": status})("x")
        err_code = type("Err", (Exception,), {"code": status})("x")
        assert _is_transient(err_status) is True
        assert _is_transient(err_code) is True
    assert _is_transient(TimeoutError("t")) is True
    assert _is_transient(ConnectionError("c")) is True

    for status in (400, 401, 403, 404, 422):
        err = type("Err", (Exception,), {"status_code": status})("x")
        assert _is_transient(err) is False
    assert _is_transient(ValueError("bad")) is False


# --- Secret redaction on nested structures ---

def test_redact_secrets_handles_nested_dicts_lists_and_primitives():
    key = "AIzaSy" + "Z9y8X7w6V5u4T3s2R1q0P9o8N7m6"
    payload = {"outer": [{"msg": f"bad {key}", "count": 3, "empty": None}]}
    cleaned = redact_secrets(payload)
    assert cleaned == {"outer": [{"msg": "bad [REDACTED_API_KEY]", "count": 3, "empty": None}]}


# --- Function-call safety block on hop 2 ---

def test_function_calls_handles_safety_block_after_tool_hop():
    call = NS(name="word_count", args={"text": "alpha beta"})
    client = _fake_client(
        _response(calls=[call]),
        _response("", finish="SAFETY"),
    )
    rec = RunRecorder("function-calls", "count then block")
    with pytest.raises(TaskFailure) as err:
        tasks.function_calls("count words", rec, client)
    assert err.value.code == "safety_blocked"
    with connect() as db:
        events = [r[0] for r in db.execute("SELECT event_type FROM trace_events WHERE run_id=? ORDER BY sequence", (rec.id,)).fetchall()]
    assert "tool_executed" in events
    assert "safety_blocked" in events


# --- API pagination, trace ordering, and health 503 ---

def test_runs_pagination_clamping_and_trace_sequence_order(monkeypatch):
    monkeypatch.setattr(core, "create_client", lambda: _fake_client(_response("one"), _response("two")))
    with TestClient(main.app) as client:
        r1 = client.post("/api/runs/sdk-setup", json={"prompt": "first"}).json()
        r2 = client.post("/api/runs/sdk-setup", json={"prompt": "second"}).json()
        assert len(client.get("/api/runs?limit=1&offset=0").json()) == 1
        assert len(client.get("/api/runs?limit=999&offset=-5").json()) == 2
        assert len(client.get("/api/runs?limit=0").json()) == 1

        trace = client.get(f"/api/runs/{r1['run_id']}/trace").json()
        seqs = [item["sequence"] for item in trace]
        assert seqs == sorted(seqs)
        assert isinstance(trace[0]["attributes"], dict)
        assert r2["status"] == "succeeded"


def test_health_returns_503_when_database_fails(monkeypatch):
    def broken_connect():
        raise RuntimeError("disk offline")

    monkeypatch.setattr(main, "connect", broken_connect)
    with TestClient(main.app) as client:
        resp = client.get("/api/health")
    assert resp.status_code == 503


# --- CLI remaining task paths & image edge cases ---

def test_cli_runs_sdk_setup_function_calls_and_response_schema(monkeypatch, capsys):
    for task_name, prompt, fake_resp in (
        ("sdk-setup", "explain gemini", _response("Gemini is multimodal.")),
        ("function-calls", "count one two", _response("2 words")),
        ("response-schema", "summarize", _response('{"summary":"ok","key_points":["a"],"confidence":0.8}')),
    ):
        monkeypatch.setattr(core, "create_client", lambda r=fake_resp: _fake_client(r))
        assert cli.main([task_name, "--prompt", prompt]) == 0
        out = capsys.readouterr().out
        artifact_line = [line for line in out.splitlines() if line.startswith("Evidence: ")][0]
        artifact_path = Path(artifact_line.split("Evidence: ", 1)[1].strip())
        try:
            data = json.loads(artifact_path.read_text(encoding="utf-8"))
            assert data["status"] == "succeeded"
            assert data["task"] == task_name
        finally:
            artifact_path.unlink(missing_ok=True)


def test_cli_rejects_empty_and_oversized_images(tmp_path, monkeypatch):
    empty_img = tmp_path / "empty.png"
    empty_img.write_bytes(b"")
    with pytest.raises(SystemExit):
        cli.main(["multimodal", "--prompt", "desc", "--image", str(empty_img)])

    monkeypatch.setattr(cli, "MAX_IMAGE_BYTES", 8)
    big_img = tmp_path / "big.png"
    big_img.write_bytes(b"123456789")
    with pytest.raises(SystemExit):
        cli.main(["multimodal", "--prompt", "desc", "--image", str(big_img)])


# --- Static SPA serving & path-traversal protection ---

def test_static_spa_serving_and_traversal_guard(tmp_path, monkeypatch):
    static_dir = tmp_path / "static"
    assets_dir = static_dir / "assets"
    assets_dir.mkdir(parents=True)
    (static_dir / "index.html").write_text('<!doctype html><div id="root"></div>', encoding="utf-8")
    (assets_dir / "app.js").write_text("console.log('ok');", encoding="utf-8")
    secret_file = tmp_path / "outside.txt"
    secret_file.write_text("TOP_SECRET", encoding="utf-8")

    monkeypatch.setenv("STATIC_DIR", str(static_dir))
    reloaded = importlib.reload(main)
    try:
        with TestClient(reloaded.app) as client:
            root = client.get("/")
            assert root.status_code == 200
            assert '<div id="root">' in root.text

            asset = client.get("/assets/app.js")
            assert asset.status_code == 200
            assert "console.log('ok')" in asset.text

            trav = client.get("/../outside.txt")
            assert "TOP_SECRET" not in trav.text

            missing_api = client.get("/api/does-not-exist")
            assert missing_api.status_code == 404
    finally:
        monkeypatch.delenv("STATIC_DIR", raising=False)
        importlib.reload(main)
