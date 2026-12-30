from __future__ import annotations

from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient

from app import core, main
from app.core import TaskFailure, init_db
from app.main import app


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    monkeypatch.setattr("app.core.DB_PATH", tmp_path / "api.sqlite")
    init_db()


def _fake_client(text: str = "mocked", finish: str = "STOP"):
    return NS(
        models=NS(
            generate_content=lambda **kwargs: NS(
                text=text,
                function_calls=[],
                candidates=[NS(content="c", finish_reason=finish)],
                usage_metadata=NS(prompt_token_count=5, candidates_token_count=7, total_token_count=12),
                prompt_feedback=None,
            )
        )
    )


def test_health_tasks_and_run_history(monkeypatch):
    with TestClient(app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        body = health.json()
        assert body["status"] == "ok"
        assert body["database"] == "ready"
        assert "GEMINI_API_KEY" not in str(body)

        tasks_list = client.get("/api/tasks").json()
        assert len(tasks_list) == 5
        assert {t["id"] for t in tasks_list} == {
            "sdk-setup",
            "function-calls",
            "response-schema",
            "multimodal",
            "safety",
        }

        monkeypatch.setitem(main.TASKS, "sdk-setup", lambda prompt, rec: {"text": "mocked"})
        result = client.post("/api/runs/sdk-setup", json={"prompt": "test"}).json()
        assert result["status"] == "succeeded"
        run_id = result["run_id"]
        run_detail = client.get(f"/api/runs/{run_id}").json()
        assert run_detail["result"] == {"text": "mocked"}
        assert "result_json" not in run_detail
        assert "usage_json" not in run_detail
        assert client.get(f"/api/runs/{run_id}/trace").status_code == 200
        assert client.get("/api/runs").json()[0]["id"] == run_id

        evidence = client.get(f"/api/runs/{run_id}/evidence")
        assert evidence.status_code == 200
        assert "attachment" in evidence.headers.get("content-disposition", "")
        ev_json = evidence.json()
        assert ev_json["id"] == run_id
        assert isinstance(ev_json["trace_events"], list)


def test_empty_prompt_and_unknown_routes_rejected():
    with TestClient(app) as client:
        assert client.post("/api/runs/sdk-setup", json={"prompt": ""}).status_code == 422
        assert client.post("/api/runs/sdk-setup", json={"prompt": "   "}).status_code == 422
        assert client.post("/api/runs/unknown-task", json={"prompt": "hi"}).status_code == 404
        assert client.post("/api/runs/multimodal", json={"prompt": "hi"}).status_code == 422
        assert client.get("/api/runs/does-not-exist").status_code == 404
        assert client.get("/api/runs/does-not-exist/trace").status_code == 404
        assert client.get("/api/runs/does-not-exist/evidence").status_code == 404


def test_multimodal_api_end_to_end_and_validation(monkeypatch):
    valid_json = '{"summary":"diagram","key_points":["box"],"confidence":0.95}'
    monkeypatch.setattr(core, "create_client", lambda: _fake_client(valid_json))
    with TestClient(app) as client:
        ok = client.post(
            "/api/runs/multimodal",
            data={"prompt": "Extract fields"},
            files={"image": ("sample.png", b"\x89PNG\r\n\x1a\nfake", "image/png")},
        )
        assert ok.status_code == 200
        payload = ok.json()
        assert payload["status"] == "succeeded"
        assert payload["result"]["summary"] == "diagram"
        assert payload["result"]["confidence"] == 0.95

        assert client.post(
            "/api/runs/multimodal",
            data={"prompt": "   "},
            files={"image": ("sample.png", b"data", "image/png")},
        ).status_code == 422

        assert client.post(
            "/api/runs/multimodal",
            data={"prompt": "desc"},
            files={"image": ("doc.pdf", b"%PDF", "application/pdf")},
        ).status_code == 415

        assert client.post(
            "/api/runs/multimodal",
            data={"prompt": "desc"},
            files={"image": ("empty.png", b"", "image/png")},
        ).status_code == 422

        monkeypatch.setattr(main, "MAX_IMAGE_BYTES", 4)
        assert client.post(
            "/api/runs/multimodal",
            data={"prompt": "desc"},
            files={"image": ("big.png", b"12345", "image/png")},
        ).status_code == 413


def test_safety_blocked_budget_rejected_missing_key_and_internal_error(monkeypatch):
    with TestClient(app) as client:
        monkeypatch.setattr(core, "create_client", lambda: _fake_client("", finish="SAFETY"))
        blocked = client.post("/api/runs/safety", json={"prompt": "test"})
        assert blocked.status_code == 200
        assert blocked.json()["status"] == "blocked"
        assert blocked.json()["error"]["code"] == "safety_blocked"

        over_budget = client.post("/api/runs/sdk-setup", json={"prompt": "a" * (core.MAX_INPUT_CHARS + 10)})
        assert over_budget.status_code == 200
        assert over_budget.json()["status"] == "failed"
        assert over_budget.json()["error"]["code"] == "budget_rejected"
        trace = client.get(f"/api/runs/{over_budget.json()['run_id']}/trace").json()
        assert any(e["event_type"] == "budget_rejected" for e in trace)

        monkeypatch.delenv("GEMINI_API_KEY", raising=False)
        monkeypatch.setattr(core, "create_client", lambda: (_ for _ in ()).throw(TaskFailure("missing_api_key", "Set GEMINI_API_KEY")))
        no_key = client.post("/api/runs/sdk-setup", json={"prompt": "hello"})
        assert no_key.status_code == 200
        assert no_key.json()["error"]["code"] == "missing_api_key"

        def boom(prompt, rec):
            raise RuntimeError("sensitive internal traceback detail")

        monkeypatch.setitem(main.TASKS, "sdk-setup", boom)
        err = client.post("/api/runs/sdk-setup", json={"prompt": "hello"})
        assert err.status_code == 200
        assert err.json()["status"] == "failed"
        assert err.json()["error"]["code"] == "internal_error"
        assert "sensitive internal" not in err.text


def test_metrics_endpoint_computes_counts_rates_latency_and_tokens(monkeypatch):
    monkeypatch.setattr(core, "create_client", lambda: _fake_client("hello"))
    with TestClient(app) as client:
        assert client.post("/api/runs/sdk-setup", json={"prompt": "one"}).json()["status"] == "succeeded"
        monkeypatch.setattr(core, "create_client", lambda: _fake_client("", finish="SAFETY"))
        assert client.post("/api/runs/safety", json={"prompt": "two"}).json()["status"] == "blocked"
        assert client.post("/api/runs/sdk-setup", json={"prompt": "x" * (core.MAX_INPUT_CHARS + 5)}).json()["status"] == "failed"

        metrics = client.get("/api/metrics")
        assert metrics.status_code == 200
        data = metrics.json()
        assert data["total_runs"] == 3
        assert data["counts"]["succeeded"] == 1
        assert data["counts"]["blocked"] == 1
        assert data["counts"]["failed"] == 1
        assert data["success_rate_pct"] == 33.3
        assert data["latency_ms"]["avg"] is not None
        assert data["tokens"]["total_token_count"] == 24
        assert data["tokens"]["model_calls"] == 2
        assert data["errors"]["safety_blocked"] == 1
        assert data["errors"]["budget_rejected"] == 1
        assert data["by_task"]["sdk-setup"]["total"] == 2
        assert data["by_task"]["sdk-setup"]["total_tokens"] == 12
        assert data["by_task"]["sdk-setup"]["model_calls"] == 1
        assert data["by_task"]["safety"]["blocked"] == 1
        assert data["by_task"]["safety"]["total_tokens"] == 12
