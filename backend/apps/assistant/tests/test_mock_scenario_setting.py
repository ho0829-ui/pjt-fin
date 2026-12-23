"""Django must accept every ai-proxy mock scenario: compose gives both the same ``.env``."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest
from django.core.exceptions import ImproperlyConfigured

import config.settings.base as base_settings


def _load_base_settings_copy() -> ModuleType:
    path = Path(base_settings.__file__)
    spec = importlib.util.spec_from_file_location("_base_settings_probe", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("scenario", ["ok", "slow", "error", "stream_error", "budget_exceeded"])
def test_llm_mock_scenario_accepts_all_ai_proxy_values(
    monkeypatch: pytest.MonkeyPatch, scenario: str
) -> None:
    monkeypatch.setenv("LLM_MOCK_SCENARIO", scenario)
    assert _load_base_settings_copy().LLM_MOCK_SCENARIO == scenario


def test_llm_mock_scenario_rejects_unknown_value(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_MOCK_SCENARIO", "explode")
    with pytest.raises(ImproperlyConfigured, match="LLM_MOCK_SCENARIO"):
        _load_base_settings_copy()
