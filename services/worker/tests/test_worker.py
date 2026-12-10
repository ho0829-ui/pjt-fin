import json

import pytest

from app.__main__ import build_startup_payload, main


def test_worker_startup_payload() -> None:
    payload = build_startup_payload()
    assert payload["service"] == "worker"
    assert payload["status"] == "ready"
    assert isinstance(payload["metrics_port"], int)
    assert "jwt_secret" not in payload
    assert "internal_api_token" not in payload


def test_worker_cli_check(capsys: pytest.CaptureFixture[str]) -> None:
    exit_code = main(["--check"])
    assert exit_code == 0
    captured = json.loads(capsys.readouterr().out)
    assert captured["service"] == "worker"
    assert captured["status"] == "ready"
