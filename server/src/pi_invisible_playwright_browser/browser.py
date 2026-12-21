from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import secrets
import subprocess
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

from invisible_core.download import engine_status
from invisible_playwright._pw.async_api import (
    Browser,
    BrowserContext,
    Frame,
    Locator,
    Page,
)
from invisible_playwright.async_api import Error as PlaywrightError
from invisible_playwright.async_api import InvisiblePlaywright

from .errors import ErrorCode, ServerError
from .files import screenshot_absolute_path
from .markdown import html_to_markdown
from .protocol import ViewportSize, WaitUntil
from .service import NavigateResult, OpenedTab, TabSummary
from .snapshot import (
    CLOSED_SHADOW_CAPTURE_INIT_SCRIPT,
    SELECTOR_OF_ELEMENT_JS,
    SNAPSHOT_JS,
    FrameSnapshotInput,
    SnapshotElement,
    attach_frame,
    format_snapshot,
    merge_snapshot_payloads,
    offset_element,
    parse_position,
    parse_snapshot_payload,
)
from .tabs import TabRegistry
from .uploads import validate_upload_paths
from .watchdog import (
    SESSION_TOKEN_ENV,
    spawn_watchdog,
    stop_watchdog,
)

logger = logging.getLogger(__name__)

_DEFAULT_ACTION_TIMEOUT_MS = 15_000
_DEFAULT_NAVIGATION_TIMEOUT_MS = 45_000
_ENGINE_CALL_TIMEOUT_SECONDS = 60.0
_ENGINE_TEARDOWN_TIMEOUT_SECONDS = 15.0
_BROWSER_LAUNCH_TIMEOUT_SECONDS = 120.0


async def _bounded[ResultT](
    operation: Awaitable[ResultT],
    description: str,
    timeout_seconds: float = _ENGINE_CALL_TIMEOUT_SECONDS,
) -> ResultT:
    try:
        return await asyncio.wait_for(operation, timeout=timeout_seconds)
    except TimeoutError as exc:
        raise ServerError(
            ErrorCode.TIMEOUT,
            f"{description} timed out after {timeout_seconds:g} seconds",
        ) from exc


_SELECT_PROBE_JS = r"""(el, wanted) => {
  if (!el || el.tagName !== 'SELECT') return { is_select: false, matches: false };
  function normalizeWhiteSpace(text) {
    return String(text).replace(/[\u200b\u00ad]/g, '').trim().replace(/\s+/g, ' ');
  }
  const normalizedWanted = normalizeWhiteSpace(wanted);
  const matches = Array.from(el.options).some((option) => {
    const label = option.label;
    if (option.value === wanted) return true;
    if (label === wanted) return true;
    return normalizedWanted === normalizeWhiteSpace(label);
  });
  return { is_select: true, matches: matches };
}"""


@dataclass(frozen=True)
class BrowserSessionConfig:
    runtime_dir: Path
    reservation_inactivity_seconds: float = 1800.0
    tab_inactivity_seconds: float = 3600.0
    clock: Callable[[], float] = time.monotonic
    seed: int | None = None


class BrowserSession:
    def __init__(self, config: BrowserSessionConfig) -> None:
        self._config = config
        self._runtime_dir = config.runtime_dir
        self._registry = TabRegistry(
            clock=config.clock,
            reservation_inactivity_seconds=config.reservation_inactivity_seconds,
            tab_inactivity_seconds=config.tab_inactivity_seconds,
        )
        self._pages: dict[str, Page] = {}
        self._session: InvisiblePlaywright | None = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self._watchdog: subprocess.Popen[bytes] | None = None
        self._session_token: str | None = None
        self._previous_token_env: str | None = None

    async def start(self) -> None:
        ensure_engine_available(engine_status_result())
        self._runtime_dir.mkdir(parents=True, exist_ok=True)
        try:
            session_token = secrets.token_hex(16)
            self._watchdog = spawn_watchdog(session_token)
            self._session_token = session_token
            self._previous_token_env = os.environ.get(SESSION_TOKEN_ENV)
            os.environ[SESSION_TOKEN_ENV] = session_token
            session = InvisiblePlaywright(headless=True, seed=self._config.seed)
            self._session = session
            launched = await _bounded(
                session.__aenter__(),
                "browser launch",
                timeout_seconds=_BROWSER_LAUNCH_TIMEOUT_SECONDS,
            )
            if not isinstance(launched, Browser):
                raise ServerError(
                    ErrorCode.BROWSER_FAILURE,
                    "invisible-playwright did not return a browser instance",
                )
            self._browser = launched
            context = await _bounded(
                launched.new_context(),
                "creating the browser context",
            )
            context.set_default_timeout(_DEFAULT_ACTION_TIMEOUT_MS)
            context.set_default_navigation_timeout(_DEFAULT_NAVIGATION_TIMEOUT_MS)
            self._context = context
        except BaseException:
            await self.stop()
            raise
        logger.info("browser started: seed=%s", session.seed)

    async def stop(self) -> None:
        for tab_id, page in list(self._pages.items()):
            try:
                if not page.is_closed():
                    await _bounded(
                        page.close(),
                        "closing tab",
                        timeout_seconds=_ENGINE_TEARDOWN_TIMEOUT_SECONDS,
                    )
            except Exception:
                logger.exception("closing tab %s failed", tab_id)
        self._pages.clear()
        context = self._context
        self._context = None
        if context is not None:
            try:
                await _bounded(
                    context.close(),
                    "closing the browser context",
                    timeout_seconds=_ENGINE_TEARDOWN_TIMEOUT_SECONDS,
                )
            except Exception:
                logger.exception("closing browser context failed")
        session = self._session
        self._session = None
        if session is not None:
            try:
                await _bounded(
                    session.__aexit__(None, None, None),
                    "closing the browser session",
                    timeout_seconds=_ENGINE_TEARDOWN_TIMEOUT_SECONDS,
                )
            except Exception:
                logger.exception("closing browser session failed")
        self._browser = None
        watchdog = self._watchdog
        self._watchdog = None
        if watchdog is not None:
            stop_watchdog(watchdog)
        if self._session_token is not None:
            if self._previous_token_env is None:
                os.environ.pop(SESSION_TOKEN_ENV, None)
            else:
                os.environ[SESSION_TOKEN_ENV] = self._previous_token_env
            self._session_token = None
            self._previous_token_env = None

    async def list_tabs(self) -> list[TabSummary]:
        summaries: list[TabSummary] = []
        for tab in self._registry.list_tabs():
            page = self._pages.get(tab.tab_id)
            if page is None or page.is_closed():
                self._registry.remove(tab.tab_id)
                self._pages.pop(tab.tab_id, None)
                continue
            title = await _read_tab_title(page, tab.tab_id)
            summaries.append(
                TabSummary(
                    tab_id=tab.tab_id,
                    url=page.url,
                    title=title,
                    reserved=tab.reservation is not None,
                )
            )
        return summaries

    async def open_tab(
        self,
        *,
        url: str | None,
        capture_closed_shadow_roots: bool,
        viewport_size: ViewportSize | None,
    ) -> OpenedTab:
        context = self._require_context()
        page = await _bounded(context.new_page(), "opening a tab")
        try:
            if viewport_size is not None:
                await self._apply_viewport_size(page, viewport_size)
            if capture_closed_shadow_roots:
                await _bounded(
                    page.add_init_script(CLOSED_SHADOW_CAPTURE_INIT_SCRIPT),
                    "installing the closed shadow root init script",
                )
        except BaseException:
            await self._discard_failed_page(page)
            raise
        tab, reservation = self._registry.create_tab()
        self._pages[tab.tab_id] = page
        if url is not None:
            try:
                await page.goto(url, wait_until="domcontentloaded")
            except BaseException:
                self._pages.pop(tab.tab_id, None)
                self._registry.remove(tab.tab_id)
                await self._discard_failed_page(page)
                raise
        return OpenedTab(tab_id=tab.tab_id, reservation=reservation)

    async def _apply_viewport_size(self, page: Page, viewport_size: ViewportSize) -> None:
        await _bounded(
            page.set_viewport_size({"width": viewport_size.width, "height": viewport_size.height}),
            "resizing the tab",
        )

    async def _discard_failed_page(self, page: Page) -> None:
        try:
            if not page.is_closed():
                await _bounded(
                    page.close(),
                    "closing the failed tab",
                    timeout_seconds=_ENGINE_TEARDOWN_TIMEOUT_SECONDS,
                )
        except Exception:
            logger.exception("closing the failed tab failed")

    async def reserve_tab(self, tab_id: str) -> str:
        page = self._pages.get(tab_id)
        if page is None or page.is_closed():
            self._registry.remove(tab_id)
            self._pages.pop(tab_id, None)
            raise ServerError(ErrorCode.UNKNOWN_TAB, f"unknown tab: {tab_id}")
        return self._registry.reserve(tab_id)

    async def unreserve_tab(self, reservation: str) -> None:
        self._registry.unreserve(reservation)

    async def close_tab(self, reservation: str) -> None:
        tab = self._registry.authorize(reservation)
        page = self._pages.get(tab.tab_id)
        if page is not None and not page.is_closed():
            await _bounded(
                page.close(),
                "closing the tab",
                timeout_seconds=_ENGINE_TEARDOWN_TIMEOUT_SECONDS,
            )
        self._registry.close(reservation)
        self._pages.pop(tab.tab_id, None)

    async def resize_tab(self, *, reservation: str, viewport_size: ViewportSize) -> None:
        page = self._page_for(reservation)
        await self._apply_viewport_size(page, viewport_size)

    async def navigate(
        self,
        *,
        reservation: str,
        url: str,
        wait_until: WaitUntil,
    ) -> NavigateResult:
        page = self._page_for(reservation)
        await page.goto(url, wait_until=wait_until)
        return NavigateResult(
            url=page.url,
            title=await _bounded(page.title(), "reading the page title"),
        )

    async def get_markdown(
        self,
        *,
        reservation: str,
        selector: str | None,
        frame: tuple[str, ...],
    ) -> str:
        page = self._page_for(reservation)
        target = await self._frame_target(page, frame)
        html = await self._outer_html(target, selector)
        return html_to_markdown(html)

    async def get_html(
        self,
        *,
        reservation: str,
        selector: str | None,
        frame: tuple[str, ...],
    ) -> str:
        page = self._page_for(reservation)
        target = await self._frame_target(page, frame)
        return await self._outer_html(target, selector)

    async def eval_js(
        self,
        *,
        reservation: str,
        expression: str,
        frame: tuple[str, ...],
    ) -> str:
        page = self._page_for(reservation)
        target = await self._frame_target(page, frame)
        value: object = await _bounded(
            target.evaluate(expression),
            "evaluating JavaScript",
        )
        return encode_eval_result(value)

    async def screenshot_selector(
        self,
        *,
        reservation: str,
        selector: str,
        frame: tuple[str, ...],
        screenshot_name: str,
    ) -> str:
        page = self._page_for(reservation)
        target = await self._frame_target(page, frame)
        path = self._screenshot_path(page, screenshot_name)
        locator: Locator = target.locator(selector).first
        await locator.screenshot(path=str(path))
        return str(path)

    async def screenshot_full(self, *, reservation: str, screenshot_name: str) -> str:
        page = self._page_for(reservation)
        path = self._screenshot_path(page, screenshot_name)
        await page.screenshot(path=str(path), full_page=True)
        return str(path)

    async def watch(self, *, reservation: str, screenshot_name: str) -> str:
        page = self._page_for(reservation)
        path = self._screenshot_path(page, screenshot_name)
        await page.screenshot(path=str(path), full_page=False)
        return str(path)

    async def click(
        self,
        *,
        reservation: str,
        selector: str,
        frame: tuple[str, ...],
    ) -> None:
        page = self._page_for(reservation)
        target = await self._frame_target(page, frame)
        await target.click(selector, strict=False)

    async def click_at(
        self,
        *,
        reservation: str,
        x: float,
        y: float,
        hold_seconds: float,
    ) -> None:
        page = self._page_for(reservation)
        await _bounded(page.mouse.move(x, y, steps=12), "moving the pointer")
        await _bounded(page.mouse.down(), "pressing the pointer button")
        try:
            if hold_seconds > 0:
                await _bounded(
                    page.wait_for_timeout(int(hold_seconds * 1000)),
                    "holding the pointer button",
                    timeout_seconds=hold_seconds + 5.0,
                )
        finally:
            await _bounded(page.mouse.up(), "releasing the pointer button")

    async def drag(
        self,
        *,
        reservation: str,
        strokes: list[list[tuple[float, float]]],
    ) -> None:
        page = self._page_for(reservation)
        for stroke in strokes:
            first = stroke[0]
            await _bounded(
                page.mouse.move(first[0], first[1], steps=12),
                "moving the pointer",
            )
            await _bounded(
                page.mouse.down(),
                "pressing the pointer button",
            )
            try:
                for point in stroke[1:]:
                    await _bounded(
                        page.mouse.move(point[0], point[1], steps=12),
                        "moving the pointer",
                    )
            finally:
                await _bounded(
                    page.mouse.up(),
                    "releasing the pointer button",
                )
            await _bounded(page.wait_for_timeout(80), "pausing between strokes")

    async def type_text(
        self,
        *,
        reservation: str,
        selector: str,
        text: str,
        frame: tuple[str, ...],
    ) -> None:
        page = self._page_for(reservation)
        target = await self._frame_target(page, frame)
        await target.fill(selector, text, strict=False)

    async def select_option(
        self,
        *,
        reservation: str,
        selector: str,
        value: str,
        frame: tuple[str, ...],
    ) -> None:
        page = self._page_for(reservation)
        target = await self._frame_target(page, frame)
        probe: object = await _bounded(
            target.locator(selector).first.evaluate(_SELECT_PROBE_JS, value),
            "reading the select options",
        )
        ensure_select_probe_succeeded(selector, value, probe)
        chosen = await target.select_option(selector, value=value, strict=False)
        if not chosen:
            raise ServerError(
                ErrorCode.INVALID_PARAMS,
                select_option_missing_message(selector, value),
            )

    async def press_key(self, *, reservation: str, key: str) -> None:
        page = self._page_for(reservation)
        await _bounded(page.keyboard.press(key), "pressing a key")

    async def upload_files(
        self,
        *,
        reservation: str,
        selector: str,
        paths: list[str],
        frame: tuple[str, ...],
    ) -> None:
        page = self._page_for(reservation)
        target = await self._frame_target(page, frame)
        upload_paths = [str(path) for path in validate_upload_paths(paths)]
        locator: Locator = target.locator(selector).first
        is_file_input: object = await _bounded(
            locator.evaluate("el => el.tagName === 'INPUT' && el.type === 'file'"),
            "reading the upload element",
        )
        if is_file_input_probe(is_file_input):
            await locator.set_input_files(upload_paths)
            return
        async with page.expect_file_chooser() as chooser_info:
            await locator.click()
        chooser = await chooser_info.value
        await chooser.set_files(upload_paths)

    async def snapshot(
        self,
        *,
        reservation: str,
        frame: tuple[str, ...],
    ) -> str:
        page = self._page_for(reservation)
        if frame:
            target_frame = await self._frame_target_frame(page, frame)
            payload = parse_snapshot_payload(
                await _bounded(target_frame.evaluate(SNAPSHOT_JS), "snapshotting the frame")
            )
            _, offset = await self._frame_chain_and_offset(target_frame)
            elements: list[SnapshotElement] = [
                attach_frame(offset_element(element, offset[0], offset[1]), frame)
                for element in payload.elements
            ]
            return format_snapshot(
                title=payload.title,
                url=payload.url,
                elements=elements,
                unmeasurable=payload.unmeasurable,
            )
        payload = parse_snapshot_payload(
            await _bounded(page.main_frame.evaluate(SNAPSHOT_JS), "snapshotting the page")
        )
        frame_inputs: list[FrameSnapshotInput] = []
        for child in page.frames:
            if child is page.main_frame:
                continue
            try:
                chain, offset = await self._frame_chain_and_offset(child)
            except ServerError, PlaywrightError:
                frame_inputs.append(
                    FrameSnapshotInput(
                        url=child.url,
                        chain=None,
                        payload=None,
                        offset=(0, 0),
                    )
                )
                continue
            try:
                sub = parse_snapshot_payload(
                    await _bounded(child.evaluate(SNAPSHOT_JS), "snapshotting the frame")
                )
            except ServerError, PlaywrightError:
                frame_inputs.append(
                    FrameSnapshotInput(
                        url=child.url,
                        chain=chain,
                        payload=None,
                        offset=offset,
                    )
                )
                continue
            frame_inputs.append(
                FrameSnapshotInput(
                    url=child.url,
                    chain=chain,
                    payload=sub,
                    offset=offset,
                )
            )
        return merge_snapshot_payloads(payload, frame_inputs)

    async def collect_garbage(self) -> list[str]:
        closed: list[str] = []
        for tab in self._registry.idle_tabs():
            still_idle = {item.tab_id for item in self._registry.idle_tabs()}
            if tab.tab_id not in still_idle:
                continue
            page = self._pages.get(tab.tab_id)
            if page is not None and not page.is_closed():
                try:
                    await _bounded(
                        page.close(),
                        "closing the idle tab",
                        timeout_seconds=_ENGINE_TEARDOWN_TIMEOUT_SECONDS,
                    )
                except Exception:
                    logger.exception("closing idle tab %s failed", tab.tab_id)
                    continue
            self._pages.pop(tab.tab_id, None)
            self._registry.remove(tab.tab_id)
            closed.append(tab.tab_id)
        return closed

    def _require_context(self) -> BrowserContext:
        if self._context is None:
            raise ServerError(ErrorCode.BROWSER_CLOSED, "the browser is not running")
        return self._context

    def _page_for(self, reservation: str) -> Page:
        tab = self._registry.authorize(reservation)
        page = self._pages.get(tab.tab_id)
        if page is None or page.is_closed():
            self._registry.remove(tab.tab_id)
            self._pages.pop(tab.tab_id, None)
            raise ServerError(
                ErrorCode.UNKNOWN_TAB,
                f"tab {tab.tab_id} is no longer open; call browser_list_tabs and "
                "browser_open_tab to open a new one",
            )
        return page

    async def _outer_html(self, target: Frame | Page, selector: str | None) -> str:
        if selector is None:
            value: object = await _bounded(
                target.evaluate("() => document.documentElement.outerHTML"),
                "reading the page HTML",
            )
        else:
            locator: Locator = target.locator(selector).first
            value = await _bounded(
                locator.evaluate("el => el.outerHTML"),
                "reading the element HTML",
            )
        if not isinstance(value, str):
            raise ServerError(ErrorCode.BROWSER_FAILURE, "outerHTML did not return a string")
        return value

    async def _frame_target(self, page: Page, chain: tuple[str, ...]) -> Frame | Page:
        if not chain:
            return page
        current: Frame = page.main_frame
        for depth, part in enumerate(chain):
            matches = await _bounded(
                current.query_selector_all(part),
                "searching for the frame element",
            )
            if len(matches) != 1:
                raise ServerError(
                    ErrorCode.FRAME_NOT_FOUND,
                    frame_selector_mismatch_message(part, depth, len(matches)),
                )
            element = matches[0]
            tag_value: object = await _bounded(
                element.evaluate("el => el.tagName"),
                "reading the frame element tag",
            )
            tag = tag_value if isinstance(tag_value, str) else ""
            if tag not in ("IFRAME", "FRAME"):
                raise ServerError(
                    ErrorCode.FRAME_NOT_FOUND,
                    frame_selector_tag_message(part, tag),
                )
            child = await _bounded(
                element.content_frame(),
                "resolving the frame document",
            )
            if child is None:
                raise ServerError(
                    ErrorCode.FRAME_NOT_FOUND,
                    f"frame selector {part!r} has no document yet",
                )
            current = child
        return current

    async def _frame_target_frame(self, page: Page, chain: tuple[str, ...]) -> Frame:
        target = await self._frame_target(page, chain)
        if not isinstance(target, Frame):
            raise ServerError(
                ErrorCode.BROWSER_FAILURE,
                "expected a frame target for a frame selector chain",
            )
        return target

    async def _frame_chain_and_offset(
        self,
        frame: Frame,
    ) -> tuple[tuple[str, ...], tuple[int, int]]:
        chain: list[str] = []
        offset_x = 0
        offset_y = 0
        current = frame
        while True:
            parent = current.parent_frame
            if parent is None:
                break
            element = await _bounded(
                current.frame_element(),
                "reading the frame element",
            )
            selector_value: object = await _bounded(
                element.evaluate(SELECTOR_OF_ELEMENT_JS),
                "building the frame selector",
            )
            if not isinstance(selector_value, str) or not selector_value:
                raise ServerError(
                    ErrorCode.FRAME_NOT_FOUND,
                    "cannot build a selector for a nested frame",
                )
            position_value: object = await _bounded(
                element.evaluate(
                    "el => { const r = el.getBoundingClientRect(); "
                    "return [Math.round(r.left + el.clientLeft), "
                    "Math.round(r.top + el.clientTop)]; }"
                ),
                "reading the frame position",
            )
            position = parse_position(position_value)
            chain.insert(0, selector_value)
            offset_x += position[0]
            offset_y += position[1]
            current = parent
        return tuple(chain), (offset_x, offset_y)

    def _screenshot_path(self, page: Page, screenshot_name: str) -> Path:
        try:
            path = screenshot_absolute_path(
                self._runtime_dir,
                page.url,
                datetime.now(UTC),
                screenshot_name,
            )
        except ValueError as exc:
            raise ServerError(ErrorCode.INVALID_PARAMS, str(exc)) from exc
        path.parent.mkdir(parents=True, exist_ok=True)
        return path


def engine_status_result() -> tuple[bool, str]:
    available, detail = engine_status()
    return (bool(available), str(detail))


def ensure_engine_available(status: tuple[bool, str]) -> None:
    available, detail = status
    if available:
        return
    raise ServerError(
        ErrorCode.BROWSER_FAILURE,
        "the invisible-playwright engine is not available "
        f"({detail}); run server/.venv/bin/invisible-playwright fetch once",
    )


class TitleReadable(Protocol):
    async def title(self) -> str: ...


async def _read_tab_title(page: TitleReadable, tab_id: str) -> str:
    try:
        return await _bounded(page.title(), "reading the page title")
    except (ServerError, PlaywrightError) as exc:
        logger.warning("could not read the title of tab %s: %s", tab_id, exc)
        return ""


def _json_safe(value: object) -> object:
    if isinstance(value, float):
        return value if math.isfinite(value) else str(value)
    if isinstance(value, dict):
        return {key: _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    return value


def encode_eval_result(value: object) -> str:
    try:
        return json.dumps(_json_safe(value), ensure_ascii=False, allow_nan=False)
    except TypeError, ValueError:
        return json.dumps(str(value), ensure_ascii=False)


def is_file_input_probe(value: object) -> bool:
    return value is True


def select_option_missing_message(selector: str, value: str) -> str:
    return f"no option in {selector} has the value or the label {value!r}"


def ensure_select_probe_succeeded(selector: str, value: str, probe: object) -> None:
    if not isinstance(probe, dict):
        raise ServerError(
            ErrorCode.BROWSER_FAILURE,
            "the select probe returned an unexpected payload",
        )
    data: dict[str, object] = {key: item for key, item in probe.items() if isinstance(key, str)}
    is_select = data.get("is_select")
    matches = data.get("matches")
    if is_select is False:
        raise ServerError(
            ErrorCode.INVALID_PARAMS,
            f"{selector} is not a <select> element",
        )
    if is_select is True and matches is True:
        return
    if is_select is True and matches is False:
        raise ServerError(
            ErrorCode.INVALID_PARAMS,
            select_option_missing_message(selector, value),
        )
    raise ServerError(
        ErrorCode.BROWSER_FAILURE,
        "the select probe returned an unexpected payload",
    )


def frame_selector_mismatch_message(part: str, depth: int, matches: int) -> str:
    return (
        f"frame selector {part!r} matches {matches} elements at depth {depth}; "
        "each frame selector must match exactly one <iframe>; "
        "browser_snapshot reports each frame path"
    )


def frame_selector_tag_message(part: str, tag: str) -> str:
    return f"frame selector {part!r} is a <{tag.lower()}>, not an <iframe>"
