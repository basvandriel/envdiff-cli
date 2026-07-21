from __future__ import annotations

import pytest

from envdiff.env_collector import collect_env_vars


def test_not_included_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENVDIFF_TEST_PLAIN", "value")
    assert collect_env_vars(include=False) == {}


def test_include_captures_plain_var(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENVDIFF_TEST_PLAIN", "value")
    result = collect_env_vars(include=True, allow={"ENVDIFF_TEST_PLAIN"})
    assert result == {"ENVDIFF_TEST_PLAIN": "value"}


@pytest.mark.parametrize(
    "name",
    ["MY_SECRET", "API_TOKEN", "DB_PASSWORD", "ACCESS_KEY", "SOME_CREDENTIAL"],
)
def test_secret_shaped_names_are_redacted(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    monkeypatch.setenv(name, "super-sensitive-value")
    result = collect_env_vars(include=True, allow={name})
    assert result[name] == "***REDACTED***"


def test_allow_list_restricts_capture(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENVDIFF_ALLOWED", "yes")
    monkeypatch.setenv("ENVDIFF_NOT_ALLOWED", "no")
    result = collect_env_vars(include=True, allow={"ENVDIFF_ALLOWED"})
    assert result == {"ENVDIFF_ALLOWED": "yes"}
