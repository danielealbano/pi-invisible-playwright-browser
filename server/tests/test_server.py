from __future__ import annotations

import asyncio
import contextlib
import json
import os
import shutil
import signal
import stat
import tempfile
from pathlib import Path

import pytest
from invisible_playwright.async_api import Error as PlaywrightError
from invisible_playwright.async_api import TargetClosedError
from invisible_playwright.async_api import TimeoutError as PlaywrightTimeoutError

from fake_service import FakeService
from pi_invisible_playwright_browser.errors import ErrorCode, ServerError
from pi_invisible_playwright_browser.protocol import ViewportSize
from pi_invisible_playwright_browser.server import (
    ResponseCache,
    ServerConfig,
    process_request,
    serve,
    unlink_own_socket,
)


async def start_server(
    tmp_path: Path,
    service: FakeService,
    *,
    idle_timeout_seconds: float = 60.0,
    tab_gc_interval_seconds: float = 3600.0,
    max_request_line_bytes: int = 16 * 1024 * 1024,
    request_timeout_seconds: float = 90.0,
) -> tuple[Path, Path, asyncio.Task[None]]:
    socket_path = tmp_path / "browser.sock"
    runtime_dir = tmp_path / "runtime"
    config = ServerConfig(
        socket_path=socket_path,
        runtime_dir=runtime_dir,
        idle_timeout_seconds=idle_timeout_seconds,
        tab_gc_interval_seconds=tab_gc_interval_seconds,
        max_request_line_bytes=max_request_line_bytes,
        request_timeout_seconds=request_timeout_seconds,
    )
    task = asyncio.create_task(serve(config, service))
    ready = False
    for _ in range(200):
        if socket_path.exists():
            try:
                _, probe_writer = await asyncio.open_unix_connection(str(socket_path))
            except OSError:
                pass
            else:
                probe_writer.close()
                await probe_writer.wait_closed()
                ready = True
                break
        await asyncio.sleep(0.01)
    assert ready, "server did not start listening"
    return socket_path, runtime_dir, task


async def request(
    socket_path: Path,
    method: str,
    params: dict[str, object] | None = None,
    request_id: str = "1",
) -> dict[str, object]:
    reader, writer = await asyncio.open_unix_connection(str(socket_path))
    payload = {"id": request_id, "method": method, "params": params or {}}
    writer.write((json.dumps(payload) + "\n").encode("utf-8"))
    await writer.drain()
    line = await asyncio.wait_for(reader.readline(), timeout=5)
    writer.close()
    with contextlib.suppress(OSError):
        await writer.wait_closed()
    parsed: object = json.loads(line)
    assert isinstance(parsed, dict)
    return parsed


async def raw_request(socket_path: Path, line: str) -> dict[str, object]:
    reader, writer = await asyncio.open_unix_connection(str(socket_path))
    writer.write((line + "\n").encode("utf-8"))
    await writer.drain()
    response = await asyncio.wait_for(reader.readline(), timeout=5)
    writer.close()
    with contextlib.suppress(OSError):
        await writer.wait_closed()
    parsed: object = json.loads(response)
    assert isinstance(parsed, dict)
    return parsed


async def shutdown(socket_path: Path, task: asyncio.Task[None]) -> None:
    os.kill(os.getpid(), signal.SIGTERM)
    await asyncio.wait_for(task, timeout=5)
    assert not socket_path.exists()


@pytest.mark.parametrize(
    ("method", "params", "expected_result"),
    [
        ("list_tabs", {}, {"list": True}),
        (
            "open_tab",
            {
                "url": "https://example.com",
                "capture_closed_shadow_roots": True,
                "viewport_size": "1280x720",
            },
            {"tab_id": "tab_2", "reservation": "res_2"},
        ),
        (
            "open_tab",
            {"url": "https://example.com"},
            {"tab_id": "tab_2", "reservation": "res_2"},
        ),
        ("reserve_tab", {"tab_id": "tab_1"}, {"reservation": "res_3"}),
        ("unreserve_tab", {"reservation": "res_1"}, {}),
        ("close_tab", {"reservation": "res_1"}, {}),
        ("resize_tab", {"reservation": "res_1", "viewport_size": "800x600"}, {}),
        (
            "navigate",
            {"reservation": "res_1", "url": "https://example.com", "wait_until": "load"},
            {"url": "https://example.com/landed", "title": "Landed"},
        ),
        (
            "get_markdown",
            {"reservation": "res_1", "selector": "#main", "frame": ["#outer"]},
            {"content": "# Landed"},
        ),
        (
            "get_html",
            {"reservation": "res_1"},
            {"content": "<html></html>"},
        ),
        (
            "eval_js",
            {"reservation": "res_1", "expression": "1 + 1"},
            {"content": "42"},
        ),
        (
            "screenshot_selector",
            {"reservation": "res_1", "selector": "#main", "screenshot_name": "Main card"},
            {"path": "/tmp/shot-selector.png"},
        ),
        (
            "screenshot_full",
            {"reservation": "res_1", "screenshot_name": "Full page"},
            {"path": "/tmp/shot-full.png"},
        ),
        (
            "watch",
            {"reservation": "res_1", "screenshot_name": "Viewport"},
            {"path": "/tmp/shot-viewport.png"},
        ),
        ("click", {"reservation": "res_1", "selector": "#go"}, {}),
        (
            "click_at",
            {"reservation": "res_1", "x": 10, "y": 20, "hold_seconds": 0.5},
            {},
        ),
        (
            "drag",
            {"reservation": "res_1", "strokes": [[[1, 2], [3, 4]]]},
            {},
        ),
        (
            "type",
            {"reservation": "res_1", "selector": "#name", "text": "hi"},
            {},
        ),
        (
            "select_option",
            {"reservation": "res_1", "selector": "#pick", "option_value": "eu"},
            {},
        ),
        ("press_key", {"reservation": "res_1", "key": "Enter"}, {}),
        (
            "upload_files",
            {"reservation": "res_1", "selector": "#file", "paths": ["/tmp/a.txt"]},
            {},
        ),
        (
            "snapshot",
            {"reservation": "res_1", "frame": ["#f"]},
            {"content": '{"title": "Example"}'},
        ),
    ],
)
def test_every_method_round_trips_over_the_unix_socket(
    tmp_path: Path,
    method: str,
    params: dict[str, object],
    expected_result: dict[str, object],
) -> None:
    async def scenario() -> None:
        service = FakeService()
        socket_path, _, task = await start_server(tmp_path, service)
        try:
            response = await request(socket_path, method, params)
            assert response["ok"] is True, response
            if expected_result == {"list": True}:
                assert response["payload"] == [
                    {
                        "tab_id": "tab_1",
                        "url": "https://example.com/",
                        "title": "Example",
                        "reserved": True,
                    }
                ]
            else:
                assert response["payload"] == expected_result
            assert service.calls[-1][0] == method
        finally:
            await shutdown(socket_path, task)

    asyncio.run(scenario())


def test_dispatch_passes_typed_parameters_to_the_service(tmp_path: Path) -> None:
    async def scenario() -> None:
        service = FakeService()
        socket_path, _, task = await start_server(tmp_path, service)
        try:
            await request(
                socket_path,
                "drag",
                {"reservation": "res_1", "strokes": [[[1, 2], [3.5, 4]]]},
                request_id="drag-1",
            )
            await request(
                socket_path,
                "navigate",
                {"reservation": "res_1", "url": "https://example.com"},
                request_id="navigate-2",
            )
            await request(
                socket_path,
                "get_markdown",
                {"reservation": "res_1", "selector": "#main", "frame": ["#outer"]},
                request_id="markdown-3",
            )
            await request(
                socket_path,
                "resize_tab",
                {"reservation": "res_1", "viewport_size": "800x600"},
                request_id="resize-4",
            )
            await request(
                socket_path,
                "open_tab",
                {"viewport_size": "1280x720"},
                request_id="open-5",
            )
            calls = dict(service.calls)
            assert calls["drag"]["strokes"] == [[(1.0, 2.0), (3.5, 4.0)]]
            assert calls["navigate"]["wait_until"] == "domcontentloaded"
            assert calls["get_markdown"]["frame"] == ("#outer",)
            assert calls["resize_tab"]["viewport_size"] == ViewportSize(width=800, height=600)
            assert calls["open_tab"]["viewport_size"] == ViewportSize(width=1280, height=720)
            assert calls["open_tab"]["url"] is None
        finally:
            await shutdown(socket_path, task)

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("method", "params", "expected_code"),
    [
        ("nope", {}, "unknown_method"),
        ("list_tabs", {"extra": 1}, "invalid_params"),
        ("open_tab", {"url": ""}, "invalid_params"),
        ("open_tab", {"viewport_size": "0x600"}, "invalid_params"),
        ("open_tab", {"viewport_size": "800X600"}, "invalid_params"),
        ("open_tab", {"viewport_size": 800}, "invalid_params"),
        ("resize_tab", {"reservation": "r"}, "invalid_params"),
        ("resize_tab", {"reservation": "r", "viewport_size": "800x"}, "invalid_params"),
        ("resize_tab", {"reservation": "r", "viewport_size": " 800x600"}, "invalid_params"),
        ("reserve_tab", {}, "invalid_params"),
        ("navigate", {"reservation": "r", "url": "u", "wait_until": "soon"}, "invalid_params"),
        ("navigate", {"reservation": "r", "url": "u", "wait_until": ""}, "invalid_params"),
        ("get_markdown", {"reservation": "r", "selector": "  "}, "invalid_params"),
        ("eval_js", {"reservation": "r", "expression": ""}, "invalid_params"),
        ("click_at", {"reservation": "r", "x": 1, "y": 2, "hold_seconds": -1}, "invalid_params"),
        ("click_at", {"reservation": "r", "x": 1, "y": 2, "hold_seconds": 61}, "invalid_params"),
        ("drag", {"reservation": "r", "strokes": [[[1, 2]]]}, "invalid_params"),
        ("get_html", {"reservation": "r", "frame": "not-a-list"}, "invalid_params"),
        ("screenshot_selector", {"reservation": "r", "selector": "#x"}, "invalid_params"),
        (
            "screenshot_selector",
            {"reservation": "r", "selector": "#x", "screenshot_name": "!!!"},
            "invalid_params",
        ),
        ("screenshot_full", {"reservation": "r"}, "invalid_params"),
        ("screenshot_full", {"reservation": "r", "screenshot_name": "  "}, "invalid_params"),
        ("watch", {"reservation": "r", "screenshot_name": "!!!"}, "invalid_params"),
    ],
)
def test_invalid_requests_return_typed_errors(
    tmp_path: Path,
    method: str,
    params: dict[str, object],
    expected_code: str,
) -> None:
    async def scenario() -> None:
        service = FakeService()
        socket_path, _, task = await start_server(tmp_path, service)
        try:
            response = await request(socket_path, method, params)
            assert response["ok"] is False
            error = response["error"]
            assert isinstance(error, dict)
            assert error["code"] == expected_code
            assert error["message"]
        finally:
            await shutdown(socket_path, task)

    asyncio.run(scenario())


def test_service_errors_are_returned_with_their_code(tmp_path: Path) -> None:
    async def scenario() -> None:
        service = FakeService()
        service.error_to_raise = ServerError(ErrorCode.INVALID_RESERVATION, "broken token")
        socket_path, _, task = await start_server(tmp_path, service)
        try:
            response = await request(socket_path, "get_html", {"reservation": "r"})
            error = response["error"]
            assert isinstance(error, dict)
            assert error["code"] == "invalid_reservation"
            assert error["message"] == "broken token"
        finally:
            await shutdown(socket_path, task)

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("exception", "expected_code"),
    [
        (TargetClosedError("gone"), "browser_closed"),
        (PlaywrightTimeoutError("slow"), "timeout"),
        (PlaywrightError("boom"), "browser_failure"),
        (RuntimeError("surprise"), "internal"),
    ],
)
def test_browser_exceptions_are_mapped_to_error_codes(
    tmp_path: Path,
    exception: Exception,
    expected_code: str,
) -> None:
    async def scenario() -> None:
        service = FakeService()
        service.error_to_raise = exception
        socket_path, _, task = await start_server(tmp_path, service)
        try:
            response = await request(
                socket_path,
                "watch",
                {"reservation": "r", "screenshot_name": "Test"},
            )
            assert response["ok"] is False
            error = response["error"]
            assert isinstance(error, dict)
            assert error["code"] == expected_code
        finally:
            await shutdown(socket_path, task)

    asyncio.run(scenario())


def test_malformed_json_gets_an_error_and_the_connection_stays_usable(tmp_path: Path) -> None:
    async def scenario() -> None:
        service = FakeService()
        socket_path, _, task = await start_server(tmp_path, service)
        try:
            reader, writer = await asyncio.open_unix_connection(str(socket_path))
            writer.write(b"not json\n")
            await writer.drain()
            first = json.loads(await asyncio.wait_for(reader.readline(), timeout=5))
            assert first["ok"] is False
            assert first["error"]["code"] == "invalid_request"
            writer.write((json.dumps({"id": "2", "method": "list_tabs"}) + "\n").encode("utf-8"))
            await writer.drain()
            second = json.loads(await asyncio.wait_for(reader.readline(), timeout=5))
            assert second["ok"] is True
            assert second["id"] == "2"
            writer.close()
            await writer.wait_closed()
        finally:
            await shutdown(socket_path, task)

    asyncio.run(scenario())


def test_idle_timeout_stops_the_server_and_removes_the_socket(tmp_path: Path) -> None:
    async def scenario() -> None:
        service = FakeService()
        socket_path, _, task = await start_server(
            tmp_path,
            service,
            idle_timeout_seconds=0.2,
        )
        await asyncio.wait_for(task, timeout=5)
        assert service.started is True
        assert service.stopped is True
        assert not socket_path.exists()

    asyncio.run(scenario())


def test_requests_reset_the_idle_timer(tmp_path: Path) -> None:
    async def scenario() -> None:
        service = FakeService()
        socket_path, _, task = await start_server(
            tmp_path,
            service,
            idle_timeout_seconds=0.4,
        )
        try:
            await asyncio.sleep(0.2)
            response = await request(socket_path, "list_tabs")
            assert response["ok"] is True
            await asyncio.sleep(0.2)
            assert not task.done()
        finally:
            await shutdown(socket_path, task)

    asyncio.run(scenario())


def test_garbage_collector_runs_periodically(tmp_path: Path) -> None:
    async def scenario() -> None:
        service = FakeService()
        service.idle_tabs = ["tab_9"]
        socket_path, _, task = await start_server(
            tmp_path,
            service,
            tab_gc_interval_seconds=0.1,
        )
        try:
            for _ in range(100):
                if service.garbage_collections >= 2:
                    break
                await asyncio.sleep(0.02)
            assert service.garbage_collections >= 2
        finally:
            await shutdown(socket_path, task)

    asyncio.run(scenario())


def test_server_writes_socket_and_runtime_directory_permissions(tmp_path: Path) -> None:
    async def scenario() -> None:
        service = FakeService()
        socket_path, runtime_dir, task = await start_server(tmp_path, service)
        try:
            socket_mode = stat.S_IMODE(socket_path.stat().st_mode)
            dir_mode = stat.S_IMODE(runtime_dir.stat().st_mode)
            assert socket_mode == 0o600
            assert dir_mode == 0o700
        finally:
            await shutdown(socket_path, task)

    asyncio.run(scenario())


def test_stale_socket_file_is_replaced(tmp_path: Path) -> None:
    async def scenario() -> None:
        socket_path = tmp_path / "browser.sock"
        socket_path.write_text("stale")
        service = FakeService()
        _, _, task = await start_server(tmp_path, service)
        try:
            response = await request(socket_path, "list_tabs")
            assert response["ok"] is True
        finally:
            await shutdown(socket_path, task)

    asyncio.run(scenario())


def test_second_server_on_a_live_socket_does_not_disturb_it(tmp_path: Path) -> None:
    async def scenario() -> None:
        first_service = FakeService()
        socket_path, _, first_task = await start_server(tmp_path, first_service)
        second_service = FakeService()
        config = ServerConfig(
            socket_path=socket_path,
            runtime_dir=tmp_path / "runtime",
            idle_timeout_seconds=60.0,
        )
        try:
            await asyncio.wait_for(serve(config, second_service), timeout=5)
            assert second_service.started is False
            response = await request(socket_path, "list_tabs")
            assert response["ok"] is True
        finally:
            await shutdown(socket_path, first_task)

    asyncio.run(scenario())


def test_concurrent_requests_are_serialized(tmp_path: Path) -> None:
    async def scenario() -> None:
        service = FakeService()
        socket_path, _, task = await start_server(tmp_path, service)
        try:
            responses = await asyncio.gather(
                request(socket_path, "list_tabs", request_id="a"),
                request(
                    socket_path,
                    "watch",
                    {"reservation": "r", "screenshot_name": "Test"},
                    request_id="b",
                ),
                request(socket_path, "snapshot", {"reservation": "r"}, request_id="c"),
            )
            assert [response["id"] for response in responses] == ["a", "b", "c"]
            assert all(response["ok"] is True for response in responses)
        finally:
            await shutdown(socket_path, task)

    asyncio.run(scenario())


def test_repeated_request_id_is_executed_once(tmp_path: Path) -> None:
    async def scenario() -> None:
        service = FakeService()
        socket_path, _, task = await start_server(tmp_path, service)
        try:
            first = await request(socket_path, "list_tabs", {}, request_id="same-id")
            second = await request(socket_path, "list_tabs", {}, request_id="same-id")
            assert first["ok"] is True
            assert second == first
            list_calls = [call for call in service.calls if call[0] == "list_tabs"]
            assert len(list_calls) == 1
        finally:
            await shutdown(socket_path, task)

    asyncio.run(scenario())


def test_oversized_request_line_returns_a_typed_error(tmp_path: Path) -> None:
    async def scenario() -> None:
        service = FakeService()
        socket_path, _, task = await start_server(
            tmp_path,
            service,
            max_request_line_bytes=128,
        )
        try:
            oversized = json.dumps(
                {"id": "1", "method": "list_tabs", "params": {"padding": "x" * 500}}
            )
            response = await raw_request(socket_path, oversized)
            assert response["ok"] is False
            error = response["error"]
            assert isinstance(error, dict)
            assert error["code"] == "invalid_request"
            assert error["message"] == "request line is too long"
        finally:
            await shutdown(socket_path, task)

    asyncio.run(scenario())


def test_fallback_socket_directory_uses_restrictive_permissions() -> None:
    async def scenario() -> None:
        service = FakeService()
        short_root = Path(tempfile.mkdtemp(prefix="pbc-fb-"))
        try:
            runtime_dir = short_root / "rt"
            socket_path = short_root / "pi-invisible-playwright-browser" / "browser.sock"
            config = ServerConfig(
                socket_path=socket_path,
                runtime_dir=runtime_dir,
                idle_timeout_seconds=60.0,
            )
            task = asyncio.create_task(serve(config, service))
            try:
                for _ in range(200):
                    if socket_path.exists():
                        break
                    await asyncio.sleep(0.01)
                assert socket_path.exists()
                assert stat.S_IMODE(socket_path.parent.stat().st_mode) == 0o700
                assert stat.S_IMODE(socket_path.stat().st_mode) == 0o600
            finally:
                await shutdown(socket_path, task)
        finally:
            shutil.rmtree(short_root, ignore_errors=True)

    asyncio.run(scenario())


def test_shutdown_completes_with_an_open_idle_connection(tmp_path: Path) -> None:
    async def scenario() -> None:
        service = FakeService()
        socket_path, _, task = await start_server(tmp_path, service)
        reader, writer = await asyncio.open_unix_connection(str(socket_path))
        try:
            await shutdown(socket_path, task)
            assert service.stopped is True
        finally:
            writer.close()
            with contextlib.suppress(OSError):
                await writer.wait_closed()
            del reader

    asyncio.run(scenario())


def test_response_cache_skips_oversized_entries() -> None:
    cache = ResponseCache(limit=10, max_entry_bytes=100, max_total_bytes=1000)
    cache.put("small", "x" * 50)
    cache.put("large", "x" * 101)
    assert cache.get("small") == "x" * 50
    assert cache.get("large") is None


def test_response_cache_evicts_by_count_and_total_bytes() -> None:
    cache = ResponseCache(limit=2, max_entry_bytes=100, max_total_bytes=1000)
    cache.put("a", "1")
    cache.put("b", "2")
    cache.put("c", "3")
    assert cache.get("a") is None
    assert cache.get("b") == "2"
    assert cache.get("c") == "3"

    byte_cache = ResponseCache(limit=10, max_entry_bytes=100, max_total_bytes=10)
    byte_cache.put("a", "x" * 6)
    byte_cache.put("b", "y" * 6)
    assert byte_cache.get("a") is None
    assert byte_cache.get("b") == "y" * 6


def test_garbage_collection_is_serialized_with_requests(tmp_path: Path) -> None:
    async def scenario() -> None:
        service = FakeService()
        started = asyncio.Event()
        gate = asyncio.Event()
        service.garbage_started = started
        service.garbage_gate = gate
        socket_path, _, task = await start_server(
            tmp_path,
            service,
            tab_gc_interval_seconds=0.05,
        )
        try:
            await asyncio.wait_for(started.wait(), timeout=5)
            pending = asyncio.create_task(
                request(socket_path, "reserve_tab", {"tab_id": "tab_1"}, request_id="reserve-1")
            )
            await asyncio.sleep(0.2)
            assert not pending.done()
            gate.set()
            response = await asyncio.wait_for(pending, timeout=5)
            assert response["ok"] is True
        finally:
            gate.set()
            await shutdown(socket_path, task)

    asyncio.run(scenario())


def test_empty_select_option_value_is_accepted(tmp_path: Path) -> None:
    async def scenario() -> None:
        service = FakeService()
        socket_path, _, task = await start_server(tmp_path, service)
        try:
            response = await request(
                socket_path,
                "select_option",
                {"reservation": "res_1", "selector": "#pick", "option_value": ""},
                request_id="empty-option",
            )
            assert response["ok"] is True
            recorded = service.calls[-1]
            assert recorded[0] == "select_option"
            assert recorded[1]["value"] == ""
        finally:
            await shutdown(socket_path, task)

    asyncio.run(scenario())


def test_response_with_lone_surrogate_is_transmitted(tmp_path: Path) -> None:
    async def scenario() -> None:
        service = FakeService()
        surrogate_content = "<html>\ud800</html>"
        service.html_response = surrogate_content
        socket_path, _, task = await start_server(tmp_path, service)
        try:
            response = await request(
                socket_path,
                "get_html",
                {"reservation": "res_1"},
                request_id="surrogate-1",
            )
            assert response["ok"] is True
            payload = response["payload"]
            assert isinstance(payload, dict)
            assert payload["content"] == surrogate_content
        finally:
            await shutdown(socket_path, task)

    asyncio.run(scenario())


def test_request_deadline_returns_timeout_and_releases_the_lock(tmp_path: Path) -> None:
    async def scenario() -> None:
        service = FakeService()
        gate = asyncio.Event()
        service.response_gate = gate
        socket_path, _, task = await start_server(
            tmp_path,
            service,
            request_timeout_seconds=0.05,
        )
        try:
            response = await request(socket_path, "list_tabs", {}, request_id="slow-1")
            assert response["ok"] is False
            error = response["error"]
            assert isinstance(error, dict)
            assert error["code"] == "timeout"
            assert "request deadline" in error["message"]
            service.response_gate = None
            gate.set()
            follow_up = await request(socket_path, "list_tabs", {}, request_id="after-1")
            assert follow_up["ok"] is True
        finally:
            gate.set()
            await shutdown(socket_path, task)

    asyncio.run(scenario())


def test_non_finite_numbers_and_nan_constants_are_rejected(tmp_path: Path) -> None:
    async def scenario() -> None:
        service = FakeService()
        socket_path, _, task = await start_server(tmp_path, service)
        try:
            infinite_line = (
                '{"id":"inf-1","method":"click_at","params":{"reservation":"r","x":1e400,"y":1}}'
            )
            infinite_response = await raw_request(socket_path, infinite_line)
            assert infinite_response["ok"] is False
            infinite_error = infinite_response["error"]
            assert isinstance(infinite_error, dict)
            assert infinite_error["code"] == "invalid_params"
            nan_line = '{"id":"nan-1","method":"list_tabs","params":{"n":NaN}}'
            nan_response = await raw_request(socket_path, nan_line)
            assert nan_response["ok"] is False
            nan_error = nan_response["error"]
            assert isinstance(nan_error, dict)
            assert nan_error["code"] == "invalid_request"
        finally:
            await shutdown(socket_path, task)

    asyncio.run(scenario())


def test_symlinked_socket_directory_is_rejected(tmp_path: Path) -> None:
    async def scenario() -> None:
        service = FakeService()
        runtime_dir = tmp_path / "runtime"
        real_directory = tmp_path / "elsewhere"
        real_directory.mkdir()
        link_directory = tmp_path / "fallback"
        link_directory.mkdir()
        socket_parent = link_directory / "pi-invisible-playwright-browser"
        socket_parent.symlink_to(real_directory)
        socket_path = socket_parent / "browser.sock"
        config = ServerConfig(
            socket_path=socket_path,
            runtime_dir=runtime_dir,
            idle_timeout_seconds=60.0,
        )
        with pytest.raises(ServerError) as excinfo:
            await serve(config, service)
        assert "not a real directory" in excinfo.value.message
        assert service.started is False

    asyncio.run(scenario())


def test_existing_fallback_socket_directory_permissions_are_tightened() -> None:
    async def scenario() -> None:
        service = FakeService()
        short_root = Path(tempfile.mkdtemp(prefix="pbc-fb-"))
        try:
            runtime_dir = short_root / "rt"
            socket_parent = short_root / "pi-invisible-playwright-browser"
            socket_parent.mkdir(parents=True)
            socket_parent.chmod(0o755)
            socket_path = socket_parent / "browser.sock"
            config = ServerConfig(
                socket_path=socket_path,
                runtime_dir=runtime_dir,
                idle_timeout_seconds=60.0,
            )
            task = asyncio.create_task(serve(config, service))
            try:
                for _ in range(200):
                    if socket_path.exists():
                        break
                    await asyncio.sleep(0.01)
                assert stat.S_IMODE(socket_parent.stat().st_mode) == 0o700
            finally:
                await shutdown(socket_path, task)
        finally:
            shutil.rmtree(short_root, ignore_errors=True)

    asyncio.run(scenario())


def test_request_deadline_covers_waiting_for_the_execution_lock(tmp_path: Path) -> None:
    async def scenario() -> None:
        service = FakeService()
        lock = asyncio.Lock()
        await lock.acquire()
        try:
            response_line = await asyncio.wait_for(
                process_request(
                    '{"id":"queued-1","method":"list_tabs"}',
                    service,
                    lock,
                    ResponseCache(),
                    0.05,
                    asyncio.Event(),
                ),
                timeout=1.0,
            )
        finally:
            lock.release()
        response = json.loads(response_line)
        assert response["ok"] is False
        assert response["error"]["code"] == "timeout"
        assert service.calls == []

    asyncio.run(scenario())


def test_huge_json_integer_returns_invalid_params(tmp_path: Path) -> None:
    async def scenario() -> None:
        service = FakeService()
        socket_path, _, task = await start_server(tmp_path, service)
        try:
            huge_integer = "9" * 400
            line = (
                '{"id":"huge-1","method":"click_at",'
                f'"params":{{"reservation":"r","x":{huge_integer},"y":1}}}}'
            )
            response = await raw_request(socket_path, line)
            assert response["ok"] is False
            error = response["error"]
            assert isinstance(error, dict)
            assert error["code"] == "invalid_params"
        finally:
            await shutdown(socket_path, task)

    asyncio.run(scenario())


def test_shutdown_request_replies_then_stops_the_server(tmp_path: Path) -> None:
    async def scenario() -> None:
        service = FakeService()
        socket_path, _, task = await start_server(
            tmp_path,
            service,
            idle_timeout_seconds=60.0,
        )
        try:
            invalid = await request(socket_path, "shutdown", {"extra": 1})
            assert invalid["ok"] is False
            invalid_error = invalid["error"]
            assert isinstance(invalid_error, dict)
            assert invalid_error["code"] == "invalid_params"
            assert not task.done()
            response = await request(socket_path, "shutdown", request_id="shutdown-2")
            assert response["ok"] is True
            assert response["payload"] == {}
            await asyncio.wait_for(task, timeout=5)
            assert service.stopped is True
            assert not socket_path.exists()
        finally:
            if not task.done():
                await shutdown(socket_path, task)

    asyncio.run(scenario())


def test_unlink_own_socket_ignores_a_replaced_socket(tmp_path: Path) -> None:
    socket_path = tmp_path / "browser.sock"
    original_path = tmp_path / "original.sock"
    socket_path.write_text("first")
    status = socket_path.lstat()
    socket_path.rename(original_path)
    socket_path.write_text("replacement")
    unlink_own_socket(socket_path, (status.st_dev, status.st_ino))
    assert socket_path.exists()
    replacement_status = socket_path.lstat()
    unlink_own_socket(socket_path, (replacement_status.st_dev, replacement_status.st_ino))
    assert not socket_path.exists()


def test_concurrent_servers_only_one_binds_and_serves(tmp_path: Path) -> None:
    async def scenario() -> None:
        service_a = FakeService()
        service_b = FakeService()
        socket_path = tmp_path / "browser.sock"
        runtime_dir = tmp_path / "runtime"
        config = ServerConfig(
            socket_path=socket_path,
            runtime_dir=runtime_dir,
            idle_timeout_seconds=60.0,
        )
        task_a = asyncio.create_task(serve(config, service_a))
        task_b = asyncio.create_task(serve(config, service_b))
        winner_task: asyncio.Task[None] | None = None
        try:
            for _ in range(300):
                if task_a.done() or task_b.done():
                    break
                await asyncio.sleep(0.01)
            if task_a.done() and not task_b.done():
                winner_task = task_b
                assert service_a.started is False
                assert service_b.started is True
            elif task_b.done() and not task_a.done():
                winner_task = task_a
                assert service_b.started is False
                assert service_a.started is True
            else:
                raise AssertionError("exactly one server must win the startup lock")
            response = await request(socket_path, "list_tabs", {}, request_id="win-1")
            assert response["ok"] is True
            await shutdown(socket_path, winner_task)
        finally:
            for pending in (task_a, task_b):
                if not pending.done():
                    pending.cancel()
            await asyncio.gather(task_a, task_b, return_exceptions=True)

    asyncio.run(scenario())


def test_huge_integer_literal_returns_invalid_request_instead_of_dropping(tmp_path: Path) -> None:
    async def scenario() -> None:
        service = FakeService()
        socket_path, _, task = await start_server(tmp_path, service)
        try:
            line = (
                '{"id":"giant-1","method":"click_at",'
                f'"params":{{"reservation":"r","x":{"9" * 5000},"y":1}}}}'
            )
            response = await raw_request(socket_path, line)
            assert response["ok"] is False
            error = response["error"]
            assert isinstance(error, dict)
            assert error["code"] == "invalid_request"
        finally:
            await shutdown(socket_path, task)

    asyncio.run(scenario())


def test_idle_timeout_does_not_interrupt_an_active_request(tmp_path: Path) -> None:
    async def scenario() -> None:
        service = FakeService()
        gate = asyncio.Event()
        service.response_gate = gate

        async def release_later() -> None:
            await asyncio.sleep(0.3)
            gate.set()

        socket_path, _, task = await start_server(
            tmp_path,
            service,
            idle_timeout_seconds=0.1,
        )
        try:
            releaser = asyncio.create_task(release_later())
            response = await request(socket_path, "list_tabs", {}, request_id="slow-active")
            await releaser
            assert response["ok"] is True
            assert task.done() is False
            await asyncio.wait_for(task, timeout=5)
            assert task.done()
        finally:
            gate.set()
            if not task.done():
                await shutdown(socket_path, task)

    asyncio.run(scenario())


def test_signal_handlers_are_removed_when_startup_fails(tmp_path: Path) -> None:
    async def scenario() -> None:
        service = FakeService()
        service.start_error = RuntimeError("launch failed")
        config = ServerConfig(
            socket_path=tmp_path / "browser.sock",
            runtime_dir=tmp_path / "runtime",
            idle_timeout_seconds=60.0,
        )
        with pytest.raises(RuntimeError, match="launch failed"):
            await serve(config, service)
        loop = asyncio.get_running_loop()
        for handled_signal in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            assert loop.remove_signal_handler(handled_signal) is False
        assert service.stopped is True
        assert not (tmp_path / "browser.sock").exists()

    asyncio.run(scenario())
