from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from .protocol import ViewportSize, WaitUntil


@dataclass(frozen=True)
class TabSummary:
    tab_id: str
    url: str
    title: str
    reserved: bool


@dataclass(frozen=True)
class OpenedTab:
    tab_id: str
    reservation: str


@dataclass(frozen=True)
class NavigateResult:
    url: str
    title: str


class BrowserService(Protocol):
    async def start(self) -> None: ...

    async def stop(self) -> None: ...

    async def list_tabs(self) -> list[TabSummary]: ...

    async def open_tab(
        self,
        *,
        url: str | None,
        capture_closed_shadow_roots: bool,
        viewport_size: ViewportSize | None,
    ) -> OpenedTab: ...

    async def reserve_tab(self, tab_id: str) -> str: ...

    async def unreserve_tab(self, reservation: str) -> None: ...

    async def close_tab(self, reservation: str) -> None: ...

    async def resize_tab(self, *, reservation: str, viewport_size: ViewportSize) -> None: ...

    async def navigate(
        self,
        *,
        reservation: str,
        url: str,
        wait_until: WaitUntil,
    ) -> NavigateResult: ...

    async def get_markdown(
        self,
        *,
        reservation: str,
        selector: str | None,
        frame: tuple[str, ...],
    ) -> str: ...

    async def get_html(
        self,
        *,
        reservation: str,
        selector: str | None,
        frame: tuple[str, ...],
    ) -> str: ...

    async def eval_js(
        self,
        *,
        reservation: str,
        expression: str,
        frame: tuple[str, ...],
    ) -> str: ...

    async def screenshot_selector(
        self,
        *,
        reservation: str,
        selector: str,
        frame: tuple[str, ...],
        screenshot_name: str,
    ) -> str: ...

    async def screenshot_full(self, *, reservation: str, screenshot_name: str) -> str: ...

    async def watch(self, *, reservation: str, screenshot_name: str) -> str: ...

    async def click(
        self,
        *,
        reservation: str,
        selector: str,
        frame: tuple[str, ...],
    ) -> None: ...

    async def click_at(
        self,
        *,
        reservation: str,
        x: float,
        y: float,
        hold_seconds: float,
    ) -> None: ...

    async def drag(
        self,
        *,
        reservation: str,
        strokes: list[list[tuple[float, float]]],
    ) -> None: ...

    async def type_text(
        self,
        *,
        reservation: str,
        selector: str,
        text: str,
        frame: tuple[str, ...],
    ) -> None: ...

    async def select_option(
        self,
        *,
        reservation: str,
        selector: str,
        value: str,
        frame: tuple[str, ...],
    ) -> None: ...

    async def press_key(self, *, reservation: str, key: str) -> None: ...

    async def upload_files(
        self,
        *,
        reservation: str,
        selector: str,
        paths: list[str],
        frame: tuple[str, ...],
    ) -> None: ...

    async def snapshot(
        self,
        *,
        reservation: str,
        frame: tuple[str, ...],
    ) -> str: ...

    async def collect_garbage(self) -> list[str]: ...
