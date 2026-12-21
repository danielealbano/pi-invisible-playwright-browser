from __future__ import annotations

import asyncio

from pi_invisible_playwright_browser.protocol import ViewportSize, WaitUntil
from pi_invisible_playwright_browser.service import NavigateResult, OpenedTab, TabSummary


class FakeService:
    def __init__(self) -> None:
        self.started = False
        self.stopped = False
        self.calls: list[tuple[str, dict[str, object]]] = []
        self.tabs: list[TabSummary] = [
            TabSummary(
                tab_id="tab_1",
                url="https://example.com/",
                title="Example",
                reserved=True,
            )
        ]
        self.idle_tabs: list[str] = []
        self.garbage_collections = 0
        self.error_to_raise: Exception | None = None
        self.html_response = "<html></html>"
        self.garbage_started: asyncio.Event | None = None
        self.garbage_gate: asyncio.Event | None = None
        self.response_gate: asyncio.Event | None = None
        self.start_error: Exception | None = None

    def _record(self, name: str, **arguments: object) -> None:
        self.calls.append((name, arguments))
        if self.error_to_raise is not None:
            raise self.error_to_raise

    async def start(self) -> None:
        if self.start_error is not None:
            raise self.start_error
        self.started = True

    async def stop(self) -> None:
        self.stopped = True

    async def list_tabs(self) -> list[TabSummary]:
        self._record("list_tabs")
        if self.response_gate is not None:
            await self.response_gate.wait()
        return self.tabs

    async def open_tab(
        self,
        *,
        url: str | None,
        capture_closed_shadow_roots: bool,
        viewport_size: ViewportSize | None,
    ) -> OpenedTab:
        self._record(
            "open_tab",
            url=url,
            capture_closed_shadow_roots=capture_closed_shadow_roots,
            viewport_size=viewport_size,
        )
        return OpenedTab(tab_id="tab_2", reservation="res_2")

    async def reserve_tab(self, tab_id: str) -> str:
        self._record("reserve_tab", tab_id=tab_id)
        return "res_3"

    async def unreserve_tab(self, reservation: str) -> None:
        self._record("unreserve_tab", reservation=reservation)

    async def close_tab(self, reservation: str) -> None:
        self._record("close_tab", reservation=reservation)

    async def resize_tab(self, *, reservation: str, viewport_size: ViewportSize) -> None:
        self._record(
            "resize_tab",
            reservation=reservation,
            viewport_size=viewport_size,
        )

    async def navigate(
        self,
        *,
        reservation: str,
        url: str,
        wait_until: WaitUntil,
    ) -> NavigateResult:
        self._record(
            "navigate",
            reservation=reservation,
            url=url,
            wait_until=wait_until,
        )
        return NavigateResult(url="https://example.com/landed", title="Landed")

    async def get_markdown(
        self,
        *,
        reservation: str,
        selector: str | None,
        frame: tuple[str, ...],
    ) -> str:
        self._record(
            "get_markdown",
            reservation=reservation,
            selector=selector,
            frame=frame,
        )
        return "# Landed"

    async def get_html(
        self,
        *,
        reservation: str,
        selector: str | None,
        frame: tuple[str, ...],
    ) -> str:
        self._record(
            "get_html",
            reservation=reservation,
            selector=selector,
            frame=frame,
        )
        return self.html_response

    async def eval_js(
        self,
        *,
        reservation: str,
        expression: str,
        frame: tuple[str, ...],
    ) -> str:
        self._record(
            "eval_js",
            reservation=reservation,
            expression=expression,
            frame=frame,
        )
        return "42"

    async def screenshot_selector(
        self,
        *,
        reservation: str,
        selector: str,
        frame: tuple[str, ...],
        screenshot_name: str,
    ) -> str:
        self._record(
            "screenshot_selector",
            reservation=reservation,
            selector=selector,
            frame=frame,
            screenshot_name=screenshot_name,
        )
        return "/tmp/shot-selector.png"

    async def screenshot_full(self, *, reservation: str, screenshot_name: str) -> str:
        self._record(
            "screenshot_full",
            reservation=reservation,
            screenshot_name=screenshot_name,
        )
        return "/tmp/shot-full.png"

    async def watch(self, *, reservation: str, screenshot_name: str) -> str:
        self._record(
            "watch",
            reservation=reservation,
            screenshot_name=screenshot_name,
        )
        return "/tmp/shot-viewport.png"

    async def click(
        self,
        *,
        reservation: str,
        selector: str,
        frame: tuple[str, ...],
    ) -> None:
        self._record("click", reservation=reservation, selector=selector, frame=frame)

    async def click_at(
        self,
        *,
        reservation: str,
        x: float,
        y: float,
        hold_seconds: float,
    ) -> None:
        self._record(
            "click_at",
            reservation=reservation,
            x=x,
            y=y,
            hold_seconds=hold_seconds,
        )

    async def drag(
        self,
        *,
        reservation: str,
        strokes: list[list[tuple[float, float]]],
    ) -> None:
        self._record("drag", reservation=reservation, strokes=strokes)

    async def type_text(
        self,
        *,
        reservation: str,
        selector: str,
        text: str,
        frame: tuple[str, ...],
    ) -> None:
        self._record(
            "type",
            reservation=reservation,
            selector=selector,
            text=text,
            frame=frame,
        )

    async def select_option(
        self,
        *,
        reservation: str,
        selector: str,
        value: str,
        frame: tuple[str, ...],
    ) -> None:
        self._record(
            "select_option",
            reservation=reservation,
            selector=selector,
            value=value,
            frame=frame,
        )

    async def press_key(self, *, reservation: str, key: str) -> None:
        self._record("press_key", reservation=reservation, key=key)

    async def upload_files(
        self,
        *,
        reservation: str,
        selector: str,
        paths: list[str],
        frame: tuple[str, ...],
    ) -> None:
        self._record(
            "upload_files",
            reservation=reservation,
            selector=selector,
            paths=paths,
            frame=frame,
        )

    async def snapshot(
        self,
        *,
        reservation: str,
        frame: tuple[str, ...],
    ) -> str:
        self._record("snapshot", reservation=reservation, frame=frame)
        return '{"title": "Example"}'

    async def collect_garbage(self) -> list[str]:
        self.garbage_collections += 1
        if self.garbage_started is not None:
            self.garbage_started.set()
        if self.garbage_gate is not None:
            await self.garbage_gate.wait()
        closed = list(self.idle_tabs)
        self.idle_tabs.clear()
        return closed
