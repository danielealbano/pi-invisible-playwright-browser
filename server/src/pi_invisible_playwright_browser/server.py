from __future__ import annotations

import asyncio
import contextlib
import fcntl
import logging
import os
import signal
import stat
import time
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path

from invisible_playwright.async_api import Error as PlaywrightError
from invisible_playwright.async_api import TargetClosedError
from invisible_playwright.async_api import TimeoutError as PlaywrightTimeoutError

from .errors import ErrorCode, ServerError, invalid_params
from .files import slugify_screenshot_name
from .frames import parse_frame_chain
from .protocol import (
    Request,
    encode_error,
    encode_success,
    optional_boolean,
    optional_number,
    optional_string,
    optional_viewport_size,
    parse_request,
    parse_wait_until,
    reject_unknown_params,
    require_number,
    require_string,
    require_string_list,
    require_strokes,
    require_viewport_size,
)
from .service import BrowserService, TabSummary

logger = logging.getLogger(__name__)

_MAX_REQUEST_LINE_BYTES = 16 * 1024 * 1024
_RESPONSE_CACHE_LIMIT = 256
_RESPONSE_CACHE_MAX_ENTRY_BYTES = 256 * 1024
_RESPONSE_CACHE_MAX_TOTAL_BYTES = 4 * 1024 * 1024
_MAX_POINTER_HOLD_SECONDS = 60.0
_STARTUP_LOCK_NAME = ".startup.lock"


@dataclass(frozen=True)
class ServerConfig:
    socket_path: Path
    runtime_dir: Path
    idle_timeout_seconds: float = 3600.0
    tab_gc_interval_seconds: float = 3600.0
    max_request_line_bytes: int = _MAX_REQUEST_LINE_BYTES
    request_timeout_seconds: float = 90.0


class ResponseCache:
    def __init__(
        self,
        limit: int = _RESPONSE_CACHE_LIMIT,
        max_entry_bytes: int = _RESPONSE_CACHE_MAX_ENTRY_BYTES,
        max_total_bytes: int = _RESPONSE_CACHE_MAX_TOTAL_BYTES,
    ) -> None:
        self._limit = limit
        self._max_entry_bytes = max_entry_bytes
        self._max_total_bytes = max_total_bytes
        self._responses: OrderedDict[str, str] = OrderedDict()
        self._total_bytes = 0

    def get(self, request_id: str) -> str | None:
        response = self._responses.get(request_id)
        if response is not None:
            self._responses.move_to_end(request_id)
        return response

    def put(self, request_id: str, response: str) -> None:
        response_bytes = len(response.encode("utf-8"))
        if response_bytes > self._max_entry_bytes or response_bytes > self._max_total_bytes:
            return
        existing = self._responses.pop(request_id, None)
        if existing is not None:
            self._total_bytes -= len(existing.encode("utf-8"))
        self._responses[request_id] = response
        self._total_bytes += response_bytes
        while len(self._responses) > self._limit or self._total_bytes > self._max_total_bytes:
            _, evicted = self._responses.popitem(last=False)
            self._total_bytes -= len(evicted.encode("utf-8"))


@dataclass
class _RuntimeState:
    last_request_at: float
    active_requests: int = 0


def _tab_summary_json(summary: TabSummary) -> dict[str, object]:
    return {
        "tab_id": summary.tab_id,
        "url": summary.url,
        "title": summary.title,
        "reserved": summary.reserved,
    }


def _require_non_empty(params: dict[str, object], name: str) -> str:
    value = require_string(params, name)
    if not value.strip():
        raise invalid_params(f"parameter {name!r} must not be empty")
    return value


def _require_screenshot_name(params: dict[str, object]) -> str:
    value = _require_non_empty(params, "screenshot_name")
    if not slugify_screenshot_name(value):
        raise invalid_params(
            "parameter 'screenshot_name' must contain at least one a-z0-9 character"
        )
    return value


def _frame_param(params: dict[str, object]) -> tuple[str, ...]:
    return parse_frame_chain(params.get("frame"))


async def dispatch(
    request: Request,
    service: BrowserService,
    shutdown_requested: asyncio.Event,
) -> object:
    params = request.params
    method = request.method
    if method == "list_tabs":
        reject_unknown_params(params, frozenset())
        return [_tab_summary_json(summary) for summary in await service.list_tabs()]
    if method == "open_tab":
        reject_unknown_params(
            params,
            frozenset({"url", "capture_closed_shadow_roots", "viewport_size"}),
        )
        url = optional_string(params, "url")
        if url is not None and not url.strip():
            raise invalid_params("parameter 'url' must not be empty")
        capture = optional_boolean(params, "capture_closed_shadow_roots", False)
        viewport_size = optional_viewport_size(params, "viewport_size")
        opened = await service.open_tab(
            url=url,
            capture_closed_shadow_roots=capture,
            viewport_size=viewport_size,
        )
        return {"tab_id": opened.tab_id, "reservation": opened.reservation}
    if method == "reserve_tab":
        reject_unknown_params(params, frozenset({"tab_id"}))
        tab_id = _require_non_empty(params, "tab_id")
        reservation = await service.reserve_tab(tab_id)
        return {"reservation": reservation}
    if method == "unreserve_tab":
        reject_unknown_params(params, frozenset({"reservation"}))
        await service.unreserve_tab(_require_non_empty(params, "reservation"))
        return {}
    if method == "close_tab":
        reject_unknown_params(params, frozenset({"reservation"}))
        await service.close_tab(_require_non_empty(params, "reservation"))
        return {}
    if method == "resize_tab":
        reject_unknown_params(params, frozenset({"reservation", "viewport_size"}))
        reservation = _require_non_empty(params, "reservation")
        viewport_size = require_viewport_size(params, "viewport_size")
        await service.resize_tab(reservation=reservation, viewport_size=viewport_size)
        return {}
    if method == "navigate":
        reject_unknown_params(params, frozenset({"reservation", "url", "wait_until"}))
        reservation = _require_non_empty(params, "reservation")
        url = _require_non_empty(params, "url")
        wait_until_raw = optional_string(params, "wait_until")
        wait_until = parse_wait_until(
            "domcontentloaded" if wait_until_raw is None else wait_until_raw
        )
        result = await service.navigate(
            reservation=reservation,
            url=url,
            wait_until=wait_until,
        )
        return {"url": result.url, "title": result.title}
    if method == "get_markdown":
        reject_unknown_params(params, frozenset({"reservation", "selector", "frame"}))
        reservation = _require_non_empty(params, "reservation")
        selector = optional_string(params, "selector")
        if selector is not None and not selector.strip():
            raise invalid_params("parameter 'selector' must not be empty")
        content = await service.get_markdown(
            reservation=reservation,
            selector=selector,
            frame=_frame_param(params),
        )
        return {"content": content}
    if method == "get_html":
        reject_unknown_params(params, frozenset({"reservation", "selector", "frame"}))
        reservation = _require_non_empty(params, "reservation")
        selector = optional_string(params, "selector")
        if selector is not None and not selector.strip():
            raise invalid_params("parameter 'selector' must not be empty")
        content = await service.get_html(
            reservation=reservation,
            selector=selector,
            frame=_frame_param(params),
        )
        return {"content": content}
    if method == "eval_js":
        reject_unknown_params(params, frozenset({"reservation", "expression", "frame"}))
        reservation = _require_non_empty(params, "reservation")
        expression = _require_non_empty(params, "expression")
        content = await service.eval_js(
            reservation=reservation,
            expression=expression,
            frame=_frame_param(params),
        )
        return {"content": content}
    if method == "screenshot_selector":
        reject_unknown_params(
            params,
            frozenset({"reservation", "selector", "frame", "screenshot_name"}),
        )
        reservation = _require_non_empty(params, "reservation")
        selector = _require_non_empty(params, "selector")
        screenshot_name = _require_screenshot_name(params)
        path = await service.screenshot_selector(
            reservation=reservation,
            selector=selector,
            frame=_frame_param(params),
            screenshot_name=screenshot_name,
        )
        return {"path": path}
    if method == "screenshot_full":
        reject_unknown_params(params, frozenset({"reservation", "screenshot_name"}))
        path = await service.screenshot_full(
            reservation=_require_non_empty(params, "reservation"),
            screenshot_name=_require_screenshot_name(params),
        )
        return {"path": path}
    if method == "watch":
        reject_unknown_params(params, frozenset({"reservation", "screenshot_name"}))
        path = await service.watch(
            reservation=_require_non_empty(params, "reservation"),
            screenshot_name=_require_screenshot_name(params),
        )
        return {"path": path}
    if method == "click":
        reject_unknown_params(params, frozenset({"reservation", "selector", "frame"}))
        reservation = _require_non_empty(params, "reservation")
        selector = _require_non_empty(params, "selector")
        await service.click(
            reservation=reservation,
            selector=selector,
            frame=_frame_param(params),
        )
        return {}
    if method == "click_at":
        reject_unknown_params(params, frozenset({"reservation", "x", "y", "hold_seconds"}))
        reservation = _require_non_empty(params, "reservation")
        x = require_number(params, "x")
        y = require_number(params, "y")
        hold_seconds = optional_number(params, "hold_seconds", 0.0)
        if hold_seconds < 0:
            raise invalid_params("parameter 'hold_seconds' must not be negative")
        if hold_seconds > _MAX_POINTER_HOLD_SECONDS:
            raise invalid_params(
                f"parameter 'hold_seconds' must not exceed {_MAX_POINTER_HOLD_SECONDS:g} seconds"
            )
        await service.click_at(
            reservation=reservation,
            x=x,
            y=y,
            hold_seconds=hold_seconds,
        )
        return {}
    if method == "drag":
        reject_unknown_params(params, frozenset({"reservation", "strokes"}))
        reservation = _require_non_empty(params, "reservation")
        strokes = require_strokes(params, "strokes")
        await service.drag(reservation=reservation, strokes=strokes)
        return {}
    if method == "type":
        reject_unknown_params(params, frozenset({"reservation", "selector", "text", "frame"}))
        reservation = _require_non_empty(params, "reservation")
        selector = _require_non_empty(params, "selector")
        text = require_string(params, "text")
        await service.type_text(
            reservation=reservation,
            selector=selector,
            text=text,
            frame=_frame_param(params),
        )
        return {}
    if method == "select_option":
        reject_unknown_params(
            params,
            frozenset({"reservation", "selector", "option_value", "frame"}),
        )
        reservation = _require_non_empty(params, "reservation")
        selector = _require_non_empty(params, "selector")
        option_value = require_string(params, "option_value")
        await service.select_option(
            reservation=reservation,
            selector=selector,
            value=option_value,
            frame=_frame_param(params),
        )
        return {}
    if method == "press_key":
        reject_unknown_params(params, frozenset({"reservation", "key"}))
        reservation = _require_non_empty(params, "reservation")
        key = _require_non_empty(params, "key")
        await service.press_key(reservation=reservation, key=key)
        return {}
    if method == "upload_files":
        reject_unknown_params(params, frozenset({"reservation", "selector", "paths", "frame"}))
        reservation = _require_non_empty(params, "reservation")
        selector = _require_non_empty(params, "selector")
        paths = require_string_list(params, "paths")
        await service.upload_files(
            reservation=reservation,
            selector=selector,
            paths=paths,
            frame=_frame_param(params),
        )
        return {}
    if method == "snapshot":
        reject_unknown_params(params, frozenset({"reservation", "frame"}))
        reservation = _require_non_empty(params, "reservation")
        content = await service.snapshot(
            reservation=reservation,
            frame=_frame_param(params),
        )
        return {"content": content}
    if method == "shutdown":
        reject_unknown_params(params, frozenset())
        shutdown_requested.set()
        return {}
    raise ServerError(ErrorCode.UNKNOWN_METHOD, f"unknown method: {method}")


async def _execute_request(
    request: Request,
    service: BrowserService,
    shutdown_requested: asyncio.Event,
) -> str:
    request_id = request.request_id
    try:
        result = await dispatch(request, service, shutdown_requested)
        return encode_success(request_id, result)
    except ServerError as exc:
        return encode_error(request_id, exc.code, exc.message)
    except TargetClosedError as exc:
        return encode_error(request_id, ErrorCode.BROWSER_CLOSED, f"browser closed: {exc}")
    except PlaywrightTimeoutError as exc:
        return encode_error(request_id, ErrorCode.TIMEOUT, f"timed out: {exc}")
    except PlaywrightError as exc:
        return encode_error(request_id, ErrorCode.BROWSER_FAILURE, f"browser failure: {exc}")
    except Exception as exc:
        logger.exception("internal error while handling a request")
        return encode_error(request_id, ErrorCode.INTERNAL, f"internal error: {exc}")


async def process_request(
    line: str,
    service: BrowserService,
    execution_lock: asyncio.Lock,
    response_cache: ResponseCache,
    request_timeout_seconds: float,
    shutdown_requested: asyncio.Event,
) -> str:
    try:
        request = parse_request(line)
    except ServerError as exc:
        return encode_error("", exc.code, exc.message)

    async def run_serialized() -> str:
        async with execution_lock:
            cached = response_cache.get(request.request_id)
            if cached is not None:
                return cached
            response = await _execute_request(request, service, shutdown_requested)
            response_cache.put(request.request_id, response)
            return response

    try:
        return await asyncio.wait_for(run_serialized(), timeout=request_timeout_seconds)
    except TimeoutError:
        response = encode_error(
            request.request_id,
            ErrorCode.TIMEOUT,
            f"request {request.method} exceeded the "
            f"{request_timeout_seconds:g} second request deadline",
        )
        response_cache.put(request.request_id, response)
        return response


async def _write_line(writer: asyncio.StreamWriter, line: str) -> None:
    writer.write((line + "\n").encode("utf-8"))
    await writer.drain()


def ensure_runtime_directory(runtime_dir: Path) -> None:
    runtime_dir.mkdir(parents=True, exist_ok=True)
    status = runtime_dir.lstat()
    if stat.S_ISLNK(status.st_mode) or not stat.S_ISDIR(status.st_mode):
        raise ServerError(
            ErrorCode.INTERNAL,
            f"runtime directory {runtime_dir} is not a real directory",
        )
    if status.st_uid != os.getuid():
        raise ServerError(
            ErrorCode.INTERNAL,
            f"runtime directory {runtime_dir} is not owned by the current user",
        )
    runtime_dir.chmod(0o700)


def ensure_private_socket_directory(socket_parent: Path) -> None:
    try:
        socket_parent.mkdir(mode=0o700, exist_ok=True)
    except OSError as exc:
        raise ServerError(
            ErrorCode.INTERNAL,
            f"cannot create socket directory {socket_parent}: {exc}",
        ) from exc
    status = socket_parent.lstat()
    if stat.S_ISLNK(status.st_mode) or not stat.S_ISDIR(status.st_mode):
        raise ServerError(
            ErrorCode.INTERNAL,
            f"socket directory {socket_parent} is not a real directory",
        )
    if status.st_uid != os.getuid():
        raise ServerError(
            ErrorCode.INTERNAL,
            f"socket directory {socket_parent} is not owned by the current user",
        )
    socket_parent.chmod(0o700)


async def _socket_is_live(socket_path: Path) -> bool:
    try:
        status = socket_path.lstat()
    except OSError:
        return False
    if (
        not stat.S_ISSOCK(status.st_mode)
        or status.st_uid != os.getuid()
        or stat.S_IMODE(status.st_mode) & 0o077
    ):
        return False
    try:
        _, writer = await asyncio.wait_for(
            asyncio.open_unix_connection(str(socket_path)),
            timeout=0.5,
        )
    except OSError, TimeoutError:
        return False
    writer.close()
    with contextlib.suppress(OSError):
        await writer.wait_closed()
    return True


async def _acquire_startup_lock(runtime_dir: Path) -> int:
    lock_path = runtime_dir / _STARTUP_LOCK_NAME
    descriptor = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    await asyncio.to_thread(fcntl.flock, descriptor, fcntl.LOCK_EX)
    return descriptor


def _release_startup_lock(descriptor: int) -> None:
    with contextlib.suppress(OSError):
        fcntl.flock(descriptor, fcntl.LOCK_UN)
    with contextlib.suppress(OSError):
        os.close(descriptor)


def unlink_own_socket(socket_path: Path, identity: tuple[int, int] | None) -> None:
    if identity is None:
        return
    try:
        status = socket_path.lstat()
    except OSError:
        return
    if (status.st_dev, status.st_ino) != identity:
        return
    with contextlib.suppress(OSError):
        socket_path.unlink(missing_ok=True)


async def serve(config: ServerConfig, service: BrowserService) -> None:
    runtime_dir = config.runtime_dir
    ensure_runtime_directory(runtime_dir)
    socket_path = config.socket_path
    socket_parent = socket_path.parent
    if socket_parent != runtime_dir:
        ensure_private_socket_directory(socket_parent)

    startup_lock = await _acquire_startup_lock(runtime_dir)
    socket_identity: tuple[int, int] | None = None
    stop_event = asyncio.Event()
    state = _RuntimeState(last_request_at=time.monotonic())
    execution_lock = asyncio.Lock()
    response_cache = ResponseCache()
    client_tasks: set[asyncio.Task[None]] = set()
    loop = asyncio.get_running_loop()
    installed_signals: list[signal.Signals] = []
    try:
        try:
            socket_path.lstat()
        except FileNotFoundError:
            pass
        else:
            if await _socket_is_live(socket_path):
                logger.info("another server is already listening on %s", socket_path)
                return
            socket_path.unlink(missing_ok=True)

        def request_shutdown() -> None:
            stop_event.set()

        for handled_signal in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            try:
                loop.add_signal_handler(handled_signal, request_shutdown)
            except NotImplementedError, RuntimeError:
                continue
            installed_signals.append(handled_signal)

        async def handle_client(
            reader: asyncio.StreamReader,
            writer: asyncio.StreamWriter,
        ) -> None:
            shutdown_after_response = asyncio.Event()
            try:
                while True:
                    try:
                        raw_line = await reader.readline()
                    except ValueError:
                        await _write_line(
                            writer,
                            encode_error(
                                "",
                                ErrorCode.INVALID_REQUEST,
                                "request line is too long",
                            ),
                        )
                        break
                    if not raw_line:
                        break
                    state.last_request_at = time.monotonic()
                    line = raw_line.decode("utf-8", errors="replace").strip()
                    if not line:
                        continue
                    state.active_requests += 1
                    try:
                        response = await process_request(
                            line,
                            service,
                            execution_lock,
                            response_cache,
                            config.request_timeout_seconds,
                            shutdown_after_response,
                        )
                    finally:
                        state.active_requests -= 1
                        state.last_request_at = time.monotonic()
                    await _write_line(writer, response)
                    if shutdown_after_response.is_set():
                        logger.info("shutdown requested by client")
                        stop_event.set()
                        break
            except ConnectionError, asyncio.IncompleteReadError:
                pass
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("client connection failed")
            finally:
                writer.close()
                with contextlib.suppress(OSError, ConnectionError):
                    await writer.wait_closed()

        def on_connection(
            reader: asyncio.StreamReader,
            writer: asyncio.StreamWriter,
        ) -> None:
            task = asyncio.create_task(handle_client(reader, writer))
            client_tasks.add(task)
            task.add_done_callback(client_tasks.discard)

        async def idle_watchdog() -> None:
            check_interval = max(0.05, min(30.0, config.idle_timeout_seconds / 4))
            while not stop_event.is_set():
                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=check_interval)
                    return
                except TimeoutError:
                    pass
                if state.active_requests > 0:
                    continue
                idle_for = time.monotonic() - state.last_request_at
                if idle_for >= config.idle_timeout_seconds:
                    logger.info("idle timeout reached after %.0f seconds", idle_for)
                    stop_event.set()
                    return

        async def garbage_collector() -> None:
            while not stop_event.is_set():
                try:
                    await asyncio.wait_for(
                        stop_event.wait(),
                        timeout=config.tab_gc_interval_seconds,
                    )
                    return
                except TimeoutError:
                    pass
                try:
                    async with execution_lock:
                        closed_tabs = await service.collect_garbage()
                except Exception:
                    logger.exception("garbage collection failed")
                    continue
                if closed_tabs:
                    logger.info("closed idle tabs: %s", ", ".join(closed_tabs))

        try:
            await service.start()
            server = await asyncio.start_unix_server(
                on_connection,
                path=str(socket_path),
                limit=config.max_request_line_bytes,
            )
        except BaseException:
            await service.stop()
            raise
        try:
            socket_path.chmod(0o600)
            status = socket_path.lstat()
        except BaseException:
            server.close()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(server.wait_closed(), timeout=5.0)
            await service.stop()
            raise
        socket_identity = (status.st_dev, status.st_ino)
    finally:
        _release_startup_lock(startup_lock)
        if socket_identity is None:
            for handled_signal in installed_signals:
                loop.remove_signal_handler(handled_signal)

    logger.info("listening on %s", socket_path)
    state.last_request_at = time.monotonic()

    background = [
        asyncio.create_task(idle_watchdog()),
        asyncio.create_task(garbage_collector()),
    ]
    try:
        await stop_event.wait()
    finally:
        unlink_own_socket(socket_path, socket_identity)
        server.close()
        for task in background:
            task.cancel()
        pending_clients = list(client_tasks)
        for task in pending_clients:
            task.cancel()
        for handled_signal in installed_signals:
            loop.remove_signal_handler(handled_signal)
        await asyncio.gather(*pending_clients, return_exceptions=True)
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(server.wait_closed(), timeout=5.0)
        await asyncio.gather(*background, return_exceptions=True)
        await service.stop()
        logger.info("server stopped")
