from __future__ import annotations

import json
from types import SimpleNamespace as NS

import pytest

pytest.importorskip("google.genai", reason="Install backend/requirements.txt to run Gemini task-service tests")

from app import core, tasks
from app.core import RunRecorder, TaskFailure, connect, redact_secrets, validate_answer


class FakeModels:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.configs = []

    def generate_content(self, **kwargs):
        self.configs.append(kwargs)
        value = self.responses.pop(0)
        if isinstance(value, Exception):
            raise value
        return value


class FakeClient:
    def __init__(self, *responses):
        self.models = FakeModels(*responses)


class TransientHTTPError(Exception):
    def __init__(self, message: str, status_code: int):
        super().__init__(message)
        self.status_code = status_code


def response(text="ok", calls=None, finish="STOP", usage=None, candidates=None, prompt_feedback=None):
    cands = [NS(content="model-content", finish_reason=finish)] if candidates is None else candidates
    return NS(
        text=text,
        function_calls=calls or [],
        candidates=cands,
        usage_metadata=usage,
        prompt_feedback=prompt_feedback,
    )


def usage(prompt=10, candidates=20, total=30):
    return NS(prompt_token_count=prompt, candidates_token_count=candidates, total_token_count=total)


def _trace_rows(run_id: str):
    with connect() as db:
        return db.execute(
            "SELECT event_type, attempt, hop, attributes_json FROM trace_events WHERE run_id=? ORDER BY sequence",
            (run_id,),
        ).fetchall()


def _trace_names(run_id: str) -> list[str]:
    return [row[0] for row in _trace_rows(run_id)]


def _run_row(run_id: str):
    with connect() as db:
        return db.execute("SELECT * FROM assessment_runs WHERE id=?", (run_id,)).fetchone()


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    monkeypatch.setattr("app.core.DB_PATH", tmp_path / "test.sqlite")
    from app.core import init_db
    init_db()


def recorder(task="test"):
    return RunRecorder(task, "test prompt")


# --- Task 1: SDK setup ---

def test_sdk_setup_success_and_records_usage():
    rec = recorder("sdk-setup")
    res = tasks.sdk_setup("say hello", rec, FakeClient(response("hello", usage=usage(12, 8, 20))))
    rec.finish("succeeded", result=res)
    assert res == {"text": "hello", "model": core.MODEL}
    stored = json.loads(_run_row(rec.id)["usage_json"])
    assert stored["total_token_count"] == 20
    assert stored["model_calls"] == 1


def test_sdk_setup_missing_api_key_fails_safely(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(TaskFailure) as err:
        core.create_client()
    assert err.value.code == "missing_api_key"


def test_sdk_setup_non_transient_failure_is_not_retried():
    rec = recorder("sdk-setup")
    client = FakeClient(RuntimeError("bad request"), response("should not run"))
    with pytest.raises(TaskFailure) as err:
        tasks.sdk_setup("say hello", rec, client)
    assert err.value.code == "provider_error"
    assert len(client.models.configs) == 1
    assert "retry_scheduled" not in _trace_names(rec.id)


def test_sdk_setup_empty_and_whitespace_response_rejected():
    for empty_text in ("", "   \n\t  ", None):
        with pytest.raises(TaskFailure) as err:
            tasks.sdk_setup("say hello", recorder("sdk-setup"), FakeClient(response(empty_text)))
        assert err.value.code == "empty_response"


def test_sdk_setup_safety_block_records_trace():
    rec = recorder("sdk-setup")
    with pytest.raises(TaskFailure) as err:
        tasks.sdk_setup("prompt", rec, FakeClient(response("", finish="SAFETY")))
    assert err.value.code == "safety_blocked"
    assert "safety_blocked" in _trace_names(rec.id)


# --- Task 2: Function declarations ---

def test_function_declaration_multi_hop_accumulates_usage_and_parallel_calls():
    rec = recorder("function-calls")
    call1 = NS(name="word_count", args={"text": "one two three"})
    call2 = NS(name="word_count", args={"text": "four five"})
    client = FakeClient(
        response(calls=[call1, call2], usage=usage(10, 5, 15)),
        response("Counts are 3 and 2.", usage=usage(18, 7, 25)),
    )
    result = tasks.function_calls("Count both phrases", rec, client)
    rec.finish("succeeded", result=result)
    assert result["hops"] == 2
    assert result["tool_calls"] == 2
    assert "3" in result["text"]
    assert client.models.configs[0]["config"].tools
    stored = json.loads(_run_row(rec.id)["usage_json"])
    assert stored == {
        "model_calls": 2,
        "total_token_count": 40,
        "prompt_token_count": 28,
        "candidates_token_count": 12,
    }
    tool_events = [r for r in _trace_rows(rec.id) if r[0] == "tool_executed"]
    assert len(tool_events) == 2
    assert json.loads(tool_events[0][3])["result"] == {"count": 3}
    assert json.loads(tool_events[1][3])["result"] == {"count": 2}


def test_function_declaration_rejects_unknown_tool_and_bad_args():
    bad_tool = NS(name="unknown_tool", args={"text": "hi"})
    with pytest.raises(TaskFailure) as err:
        tasks.function_calls("run tool", recorder("function-calls"), FakeClient(response(calls=[bad_tool])))
    assert err.value.code == "tool_rejected"

    bad_args = NS(name="word_count", args={"text": 123})
    rec = recorder("function-calls")
    with pytest.raises(TaskFailure) as err:
        tasks.function_calls("run tool", rec, FakeClient(response(calls=[bad_args])))
    assert err.value.code == "tool_rejected"
    assert "tool_rejected" in _trace_names(rec.id)

    missing_arg = NS(name="word_count", args={})
    with pytest.raises(TaskFailure) as err:
        tasks.function_calls("run tool", recorder("function-calls"), FakeClient(response(calls=[missing_arg])))
    assert err.value.code == "tool_rejected"


def test_function_declaration_handles_missing_candidates_without_index_error():
    call = NS(name="word_count", args={"text": "one"})
    rec = recorder("function-calls")
    with pytest.raises(TaskFailure) as err:
        tasks.function_calls("count", rec, FakeClient(response(calls=[call], candidates=[])))
    assert err.value.code == "provider_error"
    assert "provider_malformed_response" in _trace_names(rec.id)


# --- Task 3: Response schema ---

def test_schema_success_and_quarantines_invalid_output():
    valid = '{"summary":"short","key_points":["one"],"confidence":0.8}'
    assert tasks.response_schema("summarize", recorder("response-schema"), FakeClient(response(valid)))["confidence"] == 0.8

    for bad_payload in (
        '{"summary":"missing fields"}',
        '{"summary":"","key_points":["one"],"confidence":0.5}',
        '{"summary":"bad range","key_points":["one"],"confidence":1.5}',
        '{"summary":"bad range","key_points":["one"],"confidence":-0.1}',
        'not-json',
    ):
        rec = recorder("response-schema")
        with pytest.raises(TaskFailure) as err:
            tasks.response_schema("summarize", rec, FakeClient(response(bad_payload)))
        assert err.value.code == "schema_invalid"
        assert "output_quarantined" in _trace_names(rec.id)


def test_output_validation_accepts_dict_and_rejects_bad_types():
    ok = validate_answer({"summary": "ok", "key_points": ["a"], "confidence": 0.5}, recorder())
    assert ok["summary"] == "ok"
    with pytest.raises(TaskFailure) as err:
        validate_answer({"summary": "missing"}, recorder())
    assert err.value.code == "schema_invalid"
    with pytest.raises(TaskFailure) as err:
        validate_answer({"summary": "nan", "key_points": [], "confidence": float("nan")}, recorder())
    assert err.value.code == "schema_invalid"


# --- Task 4: Multimodal ---

def test_multimodal_sends_image_validates_schema_and_does_not_persist_bytes():
    valid = '{"summary":"a cat","key_points":["animal"],"confidence":0.9}'
    raw_bytes = b"SECRET_IMAGE_BYTES_MARKER_12345"
    rec = recorder("multimodal")
    client = FakeClient(response(valid))
    result = tasks.multimodal("describe", rec, image_bytes=raw_bytes, mime_type="image/png", client=client)
    rec.finish("succeeded", result=result)
    assert result["summary"] == "a cat"
    assert client.models.configs[0]["contents"][0].parts[1].inline_data.data == raw_bytes
    with connect() as db:
        dump = json.dumps([dict(r) for r in db.execute("SELECT * FROM assessment_runs").fetchall()])
        trace_dump = json.dumps([dict(r) for r in db.execute("SELECT * FROM trace_events").fetchall()])
    assert "SECRET_IMAGE_BYTES_MARKER_12345" not in dump
    assert "SECRET_IMAGE_BYTES_MARKER_12345" not in trace_dump


def test_multimodal_service_guardrails_reject_invalid_image_before_model_call():
    client = FakeClient(response('{"summary":"should not call","key_points":[],"confidence":0.5}'))

    with pytest.raises(TaskFailure) as err:
        tasks.multimodal("desc", recorder("multimodal"), image_bytes=b"abc", mime_type="application/pdf", client=client)
    assert err.value.code == "invalid_image"

    with pytest.raises(TaskFailure) as err:
        tasks.multimodal("desc", recorder("multimodal"), image_bytes=b"", mime_type="image/png", client=client)
    assert err.value.code == "invalid_image"

    with pytest.raises(TaskFailure) as err:
        tasks.multimodal(
            "desc",
            recorder("multimodal"),
            image_bytes=b"x" * (core.MAX_IMAGE_BYTES + 1),
            mime_type="image/png",
            client=client,
        )
    assert err.value.code == "invalid_image"
    assert len(client.models.configs) == 0


def test_multimodal_quarantines_invalid_json_and_handles_safety_block():
    with pytest.raises(TaskFailure) as err:
        tasks.multimodal("describe", recorder("multimodal"), image_bytes=b"fake", mime_type="image/png", client=FakeClient(response("not-json")))
    assert err.value.code == "schema_invalid"

    with pytest.raises(TaskFailure) as err:
        tasks.multimodal("describe", recorder("multimodal"), image_bytes=b"fake", mime_type="image/png", client=FakeClient(response("", finish="SAFETY")))
    assert err.value.code == "safety_blocked"


# --- Task 5: Safety settings ---

def test_safety_configures_four_categories_and_handles_blocks():
    rec = recorder("safety")
    client = FakeClient(response("safe response"))
    assert tasks.safety("safe prompt", rec, client)["blocked"] is False
    safety_settings = client.models.configs[0]["config"].safety_settings
    assert len(safety_settings) == 4
    categories = {str(s.category) for s in safety_settings}
    assert any("HARASSMENT" in c for c in categories)
    assert any("HATE_SPEECH" in c for c in categories)
    assert any("SEXUALLY_EXPLICIT" in c for c in categories)
    assert any("DANGEROUS_CONTENT" in c for c in categories)

    for reason in ("SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST"):
        blocked_rec = recorder("safety")
        with pytest.raises(TaskFailure) as err:
            tasks.safety("prompt", blocked_rec, FakeClient(response("", finish=reason)))
        assert err.value.code == "safety_blocked"
        assert "safety_blocked" in _trace_names(blocked_rec.id)

    fb_rec = recorder("safety")
    fb_resp = response("", candidates=[], prompt_feedback=NS(block_reason="SAFETY_BLOCK"))
    with pytest.raises(TaskFailure) as err:
        tasks.safety("prompt", fb_rec, FakeClient(fb_resp))
    assert err.value.code == "safety_blocked"


# --- Guardrails: budget, step limit, retry, timeout, secret redaction ---

def test_budget_rejection_and_step_limit(monkeypatch):
    rec = recorder()
    with pytest.raises(TaskFailure) as err:
        tasks.sdk_setup("x" * 13000, rec, FakeClient(response("must not be called")))
    assert err.value.code == "budget_rejected"
    assert "budget_rejected" in _trace_names(rec.id)

    monkeypatch.setattr(tasks, "MAX_HOPS", 1)
    call = NS(name="word_count", args={"text": "one"})
    run = recorder()
    with pytest.raises(TaskFailure) as err:
        tasks.function_calls("count", run, FakeClient(response(calls=[call])))
    assert err.value.code == "step_limit_reached"
    assert "step_limit_reached" in _trace_names(run.id)


def test_transient_retry_succeeds_with_exponential_backoff(monkeypatch):
    delays = []
    monkeypatch.setattr("app.core.time.sleep", lambda d: delays.append(d))
    monkeypatch.setattr("app.core.random.random", lambda: 0.0)
    rec = recorder("sdk-setup")
    client = FakeClient(
        TransientHTTPError("rate limited", 429),
        TransientHTTPError("service unavailable", 503),
        response("recovered"),
    )
    res = tasks.sdk_setup("hello", rec, client)
    assert res["text"] == "recovered"
    assert len(client.models.configs) == 3
    assert delays == pytest.approx([0.25, 0.50])
    assert _trace_names(rec.id).count("retry_scheduled") == 2


def test_transient_retry_exhaustion_returns_typed_code(monkeypatch):
    monkeypatch.setattr("app.core.time.sleep", lambda _: None)
    monkeypatch.setattr(core, "MAX_ATTEMPTS", 2)
    rec = recorder("sdk-setup")
    client = FakeClient(
        TransientHTTPError("busy", 503),
        TransientHTTPError("still busy", 503),
    )
    with pytest.raises(TaskFailure) as err:
        tasks.sdk_setup("hello", rec, client)
    assert err.value.code == "retry_exhausted"
    assert _trace_names(rec.id).count("model_call_failed") == 2


def test_timeout_is_recorded_and_returns_typed_failure(monkeypatch):
    monkeypatch.setattr("app.core.time.sleep", lambda _: None)
    run = recorder()
    with pytest.raises(TaskFailure) as err:
        tasks.sdk_setup("hello", run, FakeClient(TimeoutError("timed out")))
    assert err.value.code == "timeout"
    assert "timeout" in _trace_names(run.id)


def test_secret_redaction_scrubs_api_keys_from_traces():
    fake_key = "AIzaSy" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4"
    assert fake_key not in redact_secrets(f"error with key {fake_key}")
    rec = recorder("sdk-setup")
    rec.trace("diagnostic", note=f"leaked {fake_key}")
    rows = _trace_rows(rec.id)
    assert fake_key not in rows[0][3]
    assert "[REDACTED_API_KEY]" in rows[0][3]
