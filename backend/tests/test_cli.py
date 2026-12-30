from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from app import cli, core


@pytest.fixture(autouse=True)
def isolated_env(tmp_path, monkeypatch):
    monkeypatch.setattr("app.core.DB_PATH", tmp_path / "cli.sqlite")
    core.init_db()


def _fake_client(text: str = "ok", finish: str = "STOP"):
    return NS(
        models=NS(
            generate_content=lambda **kwargs: NS(
                text=text,
                function_calls=[],
                candidates=[NS(content="c", finish_reason=finish)],
                usage_metadata=NS(prompt_token_count=4, candidates_token_count=6, total_token_count=10),
                prompt_feedback=None,
            )
        )
    )


def test_cli_multimodal_writes_complete_evidence_artifact(tmp_path, monkeypatch, capsys):
    img = tmp_path / "sample.png"
    img.write_bytes(b"\x89PNG\r\n\x1a\nfake")
    monkeypatch.setattr(core, "create_client", lambda: _fake_client('{"summary":"shape","key_points":["blue"],"confidence":0.88}'))

    exit_code = cli.main(["multimodal", "--prompt", "Describe image", "--image", str(img)])
    assert exit_code == 0

    out = capsys.readouterr().out
    evidence_line = [line for line in out.splitlines() if line.startswith("Evidence: ")][0]
    artifact_path = Path(evidence_line.split("Evidence: ", 1)[1].strip())
    assert artifact_path.is_file()
    try:
        artifact = json.loads(artifact_path.read_text(encoding="utf-8"))
        assert artifact["status"] == "succeeded"
        assert artifact["task"] == "multimodal"
        assert artifact["model"] == core.MODEL
        assert artifact["result"]["summary"] == "shape"
        assert artifact["usage"]["total_token_count"] == 10
        assert isinstance(artifact["duration_ms"], int)
        assert any(e["event_type"] == "image_attached" for e in artifact["trace_events"])
    finally:
        artifact_path.unlink(missing_ok=True)


def test_cli_safety_blocked_exits_zero_and_failed_exits_one(monkeypatch, capsys):
    monkeypatch.setattr(core, "create_client", lambda: _fake_client("", finish="SAFETY"))
    code_blocked = cli.main(["safety", "--prompt", "test"])
    assert code_blocked == 0
    out = capsys.readouterr().out
    blocked_path = Path([l for l in out.splitlines() if l.startswith("Evidence: ")][0].split("Evidence: ", 1)[1].strip())
    try:
        assert json.loads(blocked_path.read_text(encoding="utf-8"))["status"] == "blocked"
    finally:
        blocked_path.unlink(missing_ok=True)

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(core, "create_client", lambda: (_ for _ in ()).throw(core.TaskFailure("missing_api_key", "missing key")))
    code_failed = cli.main(["sdk-setup", "--prompt", "hello"])
    assert code_failed == 1
    out = capsys.readouterr().out
    failed_path = Path([l for l in out.splitlines() if l.startswith("Evidence: ")][0].split("Evidence: ", 1)[1].strip())
    try:
        assert json.loads(failed_path.read_text(encoding="utf-8"))["status"] == "failed"
    finally:
        failed_path.unlink(missing_ok=True)


def test_cli_argument_validation(tmp_path):
    with pytest.raises(SystemExit):
        cli.main(["multimodal", "--prompt", "no image provided"])
    with pytest.raises(SystemExit):
        cli.main(["multimodal", "--prompt", "missing", "--image", str(tmp_path / "nope.png")])
    bad = tmp_path / "bad.txt"
    bad.write_text("hi", encoding="utf-8")
    with pytest.raises(SystemExit):
        cli.main(["multimodal", "--prompt", "wrong mime", "--image", str(bad)])
    with pytest.raises(SystemExit):
        cli.main(["sdk-setup", "--prompt", "   "])


def test_repository_secret_hygiene():
    root = Path(__file__).resolve().parents[2]
    pattern = re.compile(r"AIza[0-9A-Za-z_-]{20,}|GEMINI_API_KEY\s*=\s*['\"][^'\"]+['\"]")
    violations = []
    for folder in ("backend", "frontend"):
        base = root / folder
        for path in base.rglob("*"):
            if not path.is_file():
                continue
            if any(part in {"node_modules", ".venv", "__pycache__", "dist", ".pytest_cache", "evidence"} for part in path.parts):
                continue
            if path.name == "package-lock.json" or path.suffix in {".db", ".sqlite", ".png", ".jpg", ".ico"}:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            if pattern.search(text):
                violations.append(str(path.relative_to(root)))
    assert violations == [], f"Potential secrets found in: {violations}"
