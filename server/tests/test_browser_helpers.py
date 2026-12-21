from __future__ import annotations

import asyncio
import json
import logging
import os
from pathlib import Path

import pytest
from invisible_playwright.async_api import Error as PlaywrightError

import pi_invisible_playwright_browser.browser as browser_module
from pi_invisible_playwright_browser.browser import (
    _bounded,
    _read_tab_title,
    encode_eval_result,
    ensure_engine_available,
    ensure_select_probe_succeeded,
    frame_selector_mismatch_message,
    frame_selector_tag_message,
    is_file_input_probe,
    select_option_missing_message,
)
from pi_invisible_playwright_browser.errors import ErrorCode, ServerError
from pi_invisible_playwright_browser.watchdog import SESSION_TOKEN_ENV


def test_encode_eval_result_serializes_json_values() -> None:
    assert encode_eval_result("text") == '"text"'
    assert encode_eval_result(42) == "42"
    assert encode_eval_result({"a": [1, True, None]}) == '{"a": [1, true, null]}'


def test_encode_eval_result_falls_back_to_string_for_unserializable_values() -> None:
    class Unserializable:
        def __str__(self) -> str:
            return "custom"

    assert encode_eval_result(Unserializable()) == '"custom"'


def test_is_file_input_probe_accepts_only_true() -> None:
    assert is_file_input_probe(True) is True
    assert is_file_input_probe(False) is False
    assert is_file_input_probe("true") is False
    assert is_file_input_probe(None) is False


def test_ensure_select_probe_succeeded_accepts_a_matching_select() -> None:
    ensure_select_probe_succeeded("#pick", "Two", {"is_select": True, "matches": True})


def test_ensure_select_probe_succeeded_rejects_non_select_elements() -> None:
    with pytest.raises(ServerError) as excinfo:
        ensure_select_probe_succeeded("#pick", "Two", {"is_select": False, "matches": False})
    assert excinfo.value.code is ErrorCode.INVALID_PARAMS
    assert "not a <select>" in excinfo.value.message


def test_ensure_select_probe_succeeded_rejects_missing_options() -> None:
    with pytest.raises(ServerError) as excinfo:
        ensure_select_probe_succeeded("#pick", "Nope", {"is_select": True, "matches": False})
    assert excinfo.value.code is ErrorCode.INVALID_PARAMS
    assert excinfo.value.message == select_option_missing_message("#pick", "Nope")


@pytest.mark.parametrize("probe", [None, "x", [], {}, {"is_select": True}, {"matches": True}])
def test_ensure_select_probe_succeeded_rejects_malformed_probes(probe: object) -> None:
    with pytest.raises(ServerError) as excinfo:
        ensure_select_probe_succeeded("#pick", "Two", probe)
    assert excinfo.value.code is ErrorCode.BROWSER_FAILURE


def test_select_option_missing_message_names_selector_and_value() -> None:
    message = select_option_missing_message("select[name='x']", "Nope")
    assert "select[name='x']" in message
    assert "'Nope'" in message


def test_frame_selector_messages_describe_the_problem() -> None:
    mismatch = frame_selector_mismatch_message("#frame", 1, 0)
    assert "#frame" in mismatch
    assert "matches 0 elements at depth 1" in mismatch
    tag_error = frame_selector_tag_message("#frame", "DIV")
    assert "#frame" in tag_error
    assert "<div>" in tag_error
    assert "not an <iframe>" in tag_error


def test_ensure_engine_available_accepts_a_ready_engine() -> None:
    ensure_engine_available((True, "firefox-74 159.0"))


def test_ensure_engine_available_rejects_a_missing_engine_with_fetch_guidance() -> None:
    with pytest.raises(ServerError) as excinfo:
        ensure_engine_available((False, "not downloaded"))
    assert excinfo.value.code is ErrorCode.BROWSER_FAILURE
    assert "not downloaded" in excinfo.value.message
    assert "invisible-playwright fetch" in excinfo.value.message


async def _slow_value() -> str:
    await asyncio.sleep(1.0)
    return "slow"


async def _fast_value() -> str:
    return "fast"


def test_bounded_returns_the_result_when_within_the_timeout() -> None:
    assert asyncio.run(_bounded(_fast_value(), "fast operation")) == "fast"


def test_bounded_raises_a_timeout_error_for_a_stalled_call() -> None:
    with pytest.raises(ServerError) as excinfo:
        asyncio.run(_bounded(_slow_value(), "slow operation", timeout_seconds=0.05))
    assert excinfo.value.code is ErrorCode.TIMEOUT
    assert "slow operation" in excinfo.value.message
    assert "0.05 seconds" in excinfo.value.message


def test_encode_eval_result_keeps_non_finite_numbers_valid_json() -> None:
    nested = {"nan": float("nan"), "positive": float("inf"), "negative": float("-inf")}
    encoded_nested = encode_eval_result(nested)
    assert json.loads(encoded_nested) == {
        "nan": "nan",
        "positive": "inf",
        "negative": "-inf",
    }
    assert json.loads(encode_eval_result(float("nan"))) == "nan"
    assert json.loads(encode_eval_result(float("inf"))) == "inf"
    assert json.loads(encode_eval_result([float("-inf")])) == ["-inf"]


class FailingTitlePage:
    def __init__(self, error: Exception) -> None:
        self._error = error

    async def title(self) -> str:
        raise self._error


def test_read_tab_title_degrades_on_playwright_errors(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.WARNING)
    title = asyncio.run(_read_tab_title(FailingTitlePage(PlaywrightError("boom")), "tab_7"))
    assert title == ""
    assert "tab_7" in caplog.text
    assert "boom" in caplog.text


def test_read_tab_title_degrades_on_timeouts(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.WARNING)
    error = ServerError(ErrorCode.TIMEOUT, "reading the page title timed out")
    title = asyncio.run(_read_tab_title(FailingTitlePage(error), "tab_8"))
    assert title == ""
    assert "tab_8" in caplog.text


def test_start_releases_the_watchdog_when_session_construction_fails(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    events: list[str] = []

    class FakeWatchdog:
        pass

    def fake_spawn_watchdog(session_token: str) -> FakeWatchdog:
        events.append(f"spawn:{session_token}")
        return FakeWatchdog()

    def fake_stop_watchdog(watchdog: object, timeout: float = 5.0) -> None:
        events.append("stop")

    def failing_constructor(*arguments: object, **keywords: object) -> object:
        raise RuntimeError("constructor failed")

    monkeypatch.setattr(browser_module, "spawn_watchdog", fake_spawn_watchdog)
    monkeypatch.setattr(browser_module, "stop_watchdog", fake_stop_watchdog)
    monkeypatch.setattr(browser_module, "InvisiblePlaywright", failing_constructor)
    monkeypatch.setattr(browser_module, "ensure_engine_available", lambda status: None)
    monkeypatch.delenv(SESSION_TOKEN_ENV, raising=False)
    session = browser_module.BrowserSession(
        browser_module.BrowserSessionConfig(runtime_dir=tmp_path)
    )
    with pytest.raises(RuntimeError, match="constructor failed"):
        asyncio.run(session.start())
    assert events[0].startswith("spawn:")
    assert events[-1] == "stop"
    assert SESSION_TOKEN_ENV not in os.environ


def test_start_forwards_the_configured_seed(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    captured: dict[str, object] = {}

    class FakeWatchdog:
        pass

    def fake_spawn_watchdog(session_token: str) -> FakeWatchdog:
        return FakeWatchdog()

    def fake_stop_watchdog(watchdog: object, timeout: float = 5.0) -> None:
        return None

    def capturing_constructor(*arguments: object, **keywords: object) -> object:
        captured.update(keywords)
        raise RuntimeError("stop before launch")

    monkeypatch.setattr(browser_module, "spawn_watchdog", fake_spawn_watchdog)
    monkeypatch.setattr(browser_module, "stop_watchdog", fake_stop_watchdog)
    monkeypatch.setattr(browser_module, "InvisiblePlaywright", capturing_constructor)
    monkeypatch.setattr(browser_module, "ensure_engine_available", lambda status: None)
    monkeypatch.delenv(SESSION_TOKEN_ENV, raising=False)
    session = browser_module.BrowserSession(
        browser_module.BrowserSessionConfig(runtime_dir=tmp_path, seed=42)
    )
    with pytest.raises(RuntimeError, match="stop before launch"):
        asyncio.run(session.start())
    assert captured.get("seed") == 42
