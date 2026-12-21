from __future__ import annotations

import asyncio
import json
import re
import urllib.parse
from pathlib import Path

import pytest
from invisible_core.download import engine_status
from invisible_playwright.async_api import Error as PlaywrightError

from hermetic_geo import install_hermetic_geo
from pi_invisible_playwright_browser.browser import BrowserSession, BrowserSessionConfig
from pi_invisible_playwright_browser.errors import ErrorCode, ServerError
from pi_invisible_playwright_browser.protocol import ViewportSize

ENGINE_READY, ENGINE_DETAIL = engine_status()
requires_engine = pytest.mark.skipif(
    not ENGINE_READY,
    reason=f"invisible-playwright engine not available: {ENGINE_DETAIL}",
)


@pytest.fixture(autouse=True)
def _hermetic_geo(monkeypatch: pytest.MonkeyPatch) -> None:
    install_hermetic_geo(monkeypatch)


FORM_PAGE = """<!doctype html><html><head><title>Form Page</title></head><body>
<h1 id="heading">Integration Form</h1>
<input id="text" value="">
<select name="sel">
  <option value="">Blank</option>
  <option value="a">Alpha</option>
  <option value="b">Beta</option>
  <option value="ny">New   York</option>
</select>
<input type="checkbox" id="check">
<input type="range" name="range" min="0" max="10" step="1" value="2" style="width:300px">
<input type="file" id="file">
<input type="file" id="hidden-file" style="display:none">
<button id="choose" onclick="document.getElementById('hidden-file').click()">Pick</button>
<button data-test="test-only-button">TestId Button</button>
<div id="open-host"></div>
<div id="closed-host"></div>
<iframe id="frame" srcdoc=__FRAME_SRCDOC__></iframe>
<script>
window.__keydowns = 0;
document.getElementById('text').addEventListener('keydown', () => { window.__keydowns += 1; });
const openRoot = document.getElementById('open-host').attachShadow({mode: 'open'});
openRoot.innerHTML = '<button id="inner-open">Open Shadow Button</button>'
  + '<input id="shadow-input" value="initial">'
  + '<button>First</button><button>Second</button>';
openRoot.getElementById('inner-open')
  .addEventListener('click', () => { document.title = 'open-clicked'; });
const closedRoot = document.getElementById('closed-host').attachShadow({mode: 'closed'});
closedRoot.innerHTML = '<button id="inner-closed">Closed Shadow Button</button>';
closedRoot.getElementById('inner-closed')
  .addEventListener('click', () => { document.title = 'closed-clicked'; });
</script>
</body></html>"""

IFRAME_DOCUMENT = (
    '<p id="inner-text">inside</p>'
    '<input id="inner-input" value="">'
    '<select id="inner-select"><option value="x">X</option><option value="y">Y</option></select>'
    '<input type="file" id="inner-file">'
    '<button id="inner-button">Go</button>'
    '<script>document.getElementById("inner-button")'
    '.addEventListener("click", () => { document.title = "inner-clicked"; });</script>'
)
FORM_PAGE = FORM_PAGE.replace("srcdoc=__FRAME_SRCDOC__", f"srcdoc='{IFRAME_DOCUMENT}'")

SECOND_PAGE = """<!doctype html><html><head><title>Second Page</title></head><body>
<h1 id="second">Second Document</h1><p>second body text</p></body></html>"""


def page_url(html: str) -> str:
    return "data:text/html;charset=utf-8," + urllib.parse.quote(html)


def expect_server_error(caught: ServerError) -> ServerError:
    return caught


async def with_session(
    runtime_dir: Path,
    scenario: object,
    *,
    reservation_inactivity_seconds: float = 1800.0,
    tab_inactivity_seconds: float = 3600.0,
) -> None:
    assert callable(scenario)
    config = BrowserSessionConfig(
        runtime_dir=runtime_dir,
        reservation_inactivity_seconds=reservation_inactivity_seconds,
        tab_inactivity_seconds=tab_inactivity_seconds,
    )
    session = BrowserSession(config)
    await session.start()
    try:
        await scenario(session)
    finally:
        await session.stop()


@requires_engine
def test_browser_session_tools_against_a_local_page(tmp_path: Path) -> None:
    async def scenario(session: BrowserSession) -> None:
        opened = await session.open_tab(
            url=page_url(FORM_PAGE),
            capture_closed_shadow_roots=False,
            viewport_size=None,
        )
        reservation = opened.reservation
        tabs = await session.list_tabs()
        assert [tab.tab_id for tab in tabs] == [opened.tab_id]
        assert tabs[0].title == "Form Page"
        assert tabs[0].reserved is True
        assert tabs[0].url.startswith("data:text/html")

        with pytest.raises(ServerError) as excinfo:
            await session.reserve_tab(opened.tab_id)
        assert expect_server_error(excinfo.value).code is ErrorCode.TAB_ALREADY_RESERVED

        await session.type_text(
            reservation=reservation,
            selector="#text",
            text="hello",
            frame=(),
        )
        typed = await session.eval_js(
            reservation=reservation,
            expression="document.querySelector('#text').value",
            frame=(),
        )
        assert typed == json.dumps("hello")
        keydowns = await session.eval_js(
            reservation=reservation,
            expression="window.__keydowns",
            frame=(),
        )
        assert keydowns == "5"

        await session.select_option(
            reservation=reservation,
            selector="select[name='sel']",
            value="",
            frame=(),
        )
        by_blank = await session.eval_js(
            reservation=reservation,
            expression="document.querySelector(\"select[name='sel']\").value",
            frame=(),
        )
        assert by_blank == json.dumps("")
        await session.select_option(
            reservation=reservation,
            selector="select[name='sel']",
            value="Beta",
            frame=(),
        )
        by_label = await session.eval_js(
            reservation=reservation,
            expression="document.querySelector(\"select[name='sel']\").value",
            frame=(),
        )
        assert by_label == json.dumps("b")
        await session.select_option(
            reservation=reservation,
            selector="select[name='sel']",
            value="a",
            frame=(),
        )
        by_value = await session.eval_js(
            reservation=reservation,
            expression="document.querySelector(\"select[name='sel']\").value",
            frame=(),
        )
        assert by_value == json.dumps("a")
        await session.select_option(
            reservation=reservation,
            selector="select[name='sel']",
            value="New York",
            frame=(),
        )
        normalized_label = await session.eval_js(
            reservation=reservation,
            expression="document.querySelector(\"select[name='sel']\").value",
            frame=(),
        )
        assert normalized_label == json.dumps("ny")
        with pytest.raises(ServerError) as excinfo:
            await session.select_option(
                reservation=reservation,
                selector="select[name='sel']",
                value="Nope",
                frame=(),
            )
        assert expect_server_error(excinfo.value).code is ErrorCode.INVALID_PARAMS

        await session.click(
            reservation=reservation,
            selector="#check",
            frame=(),
        )
        checked = await session.eval_js(
            reservation=reservation,
            expression="document.querySelector('#check').checked",
            frame=(),
        )
        assert checked == "true"
        snapshot_payload = json.loads(await session.snapshot(reservation=reservation, frame=()))
        test_only_elements = [
            element
            for element in snapshot_payload["interactive_elements"]
            if element.get("text") == "TestId Button"
        ]
        assert len(test_only_elements) == 1
        assert test_only_elements[0].get("selector") == "[data-test='test-only-button']"
        check_element = next(
            element
            for element in snapshot_payload["interactive_elements"]
            if element.get("id") == "check"
        )
        await session.click_at(
            reservation=reservation,
            x=float(check_element["at"][0]),
            y=float(check_element["at"][1]),
            hold_seconds=0.2,
        )
        unchecked = await session.eval_js(
            reservation=reservation,
            expression="document.querySelector('#check').checked",
            frame=(),
        )
        assert unchecked == "false"

        slider = await session.eval_js(
            reservation=reservation,
            expression=(
                "(() => { const r = document.querySelector(\"input[name='range']\")"
                ".getBoundingClientRect();"
                " return [Math.round(r.left + 6), Math.round(r.top + r.height / 2),"
                " Math.round(r.right - 6), Math.round(r.top + r.height / 2)]; })()"
            ),
            frame=(),
        )
        slider_coordinates = json.loads(slider)
        start_x, slider_y, end_x = (
            slider_coordinates[0],
            slider_coordinates[1],
            slider_coordinates[2],
        )
        await session.drag(
            reservation=reservation,
            strokes=[[(start_x, slider_y), ((start_x + end_x) // 2, slider_y), (end_x, slider_y)]],
        )
        slider_value = await session.eval_js(
            reservation=reservation,
            expression="Number(document.querySelector(\"input[name='range']\").value)",
            frame=(),
        )
        assert int(json.loads(slider_value)) > 2

        await session.press_key(reservation=reservation, key="Escape")

        upload_file = tmp_path / "payload.txt"
        upload_file.write_text("payload")
        await session.upload_files(
            reservation=reservation,
            selector="#file",
            paths=[str(upload_file)],
            frame=(),
        )
        attached = await session.eval_js(
            reservation=reservation,
            expression="document.querySelector('#file').files[0].name",
            frame=(),
        )
        assert attached == json.dumps("payload.txt")
        await session.upload_files(
            reservation=reservation,
            selector="#choose",
            paths=[str(upload_file)],
            frame=(),
        )
        chosen = await session.eval_js(
            reservation=reservation,
            expression="document.querySelector('#hidden-file').files[0].name",
            frame=(),
        )
        assert chosen == json.dumps("payload.txt")

        markdown_whole = await session.get_markdown(
            reservation=reservation,
            selector=None,
            frame=(),
        )
        assert "Integration Form" in markdown_whole
        markdown_heading = await session.get_markdown(
            reservation=reservation,
            selector="#heading",
            frame=(),
        )
        assert markdown_heading == "# Integration Form"
        html_heading = await session.get_html(
            reservation=reservation,
            selector="#heading",
            frame=(),
        )
        assert html_heading == '<h1 id="heading">Integration Form</h1>'
        html_whole = await session.get_html(
            reservation=reservation,
            selector=None,
            frame=(),
        )
        assert html_whole.startswith("<html")

        selector_shot = Path(
            await session.screenshot_selector(
                reservation=reservation,
                selector="#heading",
                frame=(),
                screenshot_name="Integration Heading",
            )
        )
        full_shot = Path(
            await session.screenshot_full(
                reservation=reservation,
                screenshot_name="Full Page",
            )
        )
        viewport_shot = Path(
            await session.watch(
                reservation=reservation,
                screenshot_name="Viewport",
            )
        )
        for shot in (selector_shot, full_shot, viewport_shot):
            assert shot.is_file()
            assert shot.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
            assert shot.parent.parent.name == "screenshots"
            assert re.match(r"^[a-z0-9-]+-\d{14}\.\d{6}\.png$", shot.name)
        assert len({selector_shot, full_shot, viewport_shot}) == 3
        assert selector_shot.name.startswith("integration-heading-")
        assert full_shot.name.startswith("full-page-")
        assert viewport_shot.name.startswith("viewport-")

        snapshot_payload = json.loads(await session.snapshot(reservation=reservation, frame=()))
        open_button = next(
            element
            for element in snapshot_payload["interactive_elements"]
            if element.get("id") == "inner-open"
        )
        assert open_button["selector"] == "#open-host >> #inner-open"
        shadow_duplicate_buttons = [
            element
            for element in snapshot_payload["interactive_elements"]
            if element.get("text") in ("First", "Second")
        ]
        assert len(shadow_duplicate_buttons) == 2
        duplicate_selectors = [element.get("selector") for element in shadow_duplicate_buttons]
        assert all(
            isinstance(selector, str) and selector.startswith("#open-host >> ")
            for selector in duplicate_selectors
        )
        assert len(set(duplicate_selectors)) == 2
        assert all(
            element.get("id") != "inner-closed"
            for element in snapshot_payload["interactive_elements"]
        )
        await session.click(
            reservation=reservation,
            selector=open_button["selector"],
            frame=(),
        )
        title_after_open_click = await session.eval_js(
            reservation=reservation,
            expression="document.title",
            frame=(),
        )
        assert title_after_open_click == json.dumps("open-clicked")

        frame_entries = snapshot_payload.get("frames", [])
        assert any(frame.get("frame") for frame in frame_entries)
        frame_chain = [frame["frame"] for frame in frame_entries if frame.get("frame")][0]
        frame_html = await session.get_html(
            reservation=reservation,
            selector="#inner-input",
            frame=tuple(frame_chain),
        )
        assert 'id="inner-input"' in frame_html
        frame_text = await session.get_html(
            reservation=reservation,
            selector="#inner-text",
            frame=tuple(frame_chain),
        )
        assert "inside" in frame_text
        await session.type_text(
            reservation=reservation,
            selector="#inner-input",
            text="in-frame",
            frame=tuple(frame_chain),
        )
        frame_value = await session.eval_js(
            reservation=reservation,
            expression="document.querySelector('#inner-input').value",
            frame=tuple(frame_chain),
        )
        assert frame_value == json.dumps("in-frame")
        frame_snapshot = json.loads(
            await session.snapshot(reservation=reservation, frame=tuple(frame_chain))
        )
        frame_snapshot_ids = {
            element.get("id") for element in frame_snapshot["interactive_elements"]
        }
        assert {"inner-input", "inner-select", "inner-file", "inner-button"} <= frame_snapshot_ids
        assert all(
            element.get("frame") == frame_chain
            for element in frame_snapshot["interactive_elements"]
        )
        frame_markdown = await session.get_markdown(
            reservation=reservation,
            selector="#inner-text",
            frame=tuple(frame_chain),
        )
        assert "inside" in frame_markdown
        await session.click(
            reservation=reservation,
            selector="#inner-button",
            frame=tuple(frame_chain),
        )
        frame_title = await session.eval_js(
            reservation=reservation,
            expression="document.title",
            frame=tuple(frame_chain),
        )
        assert frame_title == json.dumps("inner-clicked")
        await session.select_option(
            reservation=reservation,
            selector="#inner-select",
            value="Y",
            frame=tuple(frame_chain),
        )
        frame_selected = await session.eval_js(
            reservation=reservation,
            expression="document.querySelector('#inner-select').value",
            frame=tuple(frame_chain),
        )
        assert frame_selected == json.dumps("y")
        await session.upload_files(
            reservation=reservation,
            selector="#inner-file",
            paths=[str(upload_file)],
            frame=tuple(frame_chain),
        )
        frame_file = await session.eval_js(
            reservation=reservation,
            expression="document.querySelector('#inner-file').files[0].name",
            frame=tuple(frame_chain),
        )
        assert frame_file == json.dumps("payload.txt")
        frame_screenshot = Path(
            await session.screenshot_selector(
                reservation=reservation,
                selector="#inner-text",
                frame=tuple(frame_chain),
                screenshot_name="Inner text",
            )
        )
        assert frame_screenshot.is_file()
        with pytest.raises(ServerError) as excinfo:
            await session.get_html(
                reservation=reservation,
                selector="body",
                frame=("#missing-frame",),
            )
        assert expect_server_error(excinfo.value).code is ErrorCode.FRAME_NOT_FOUND

        navigated = await session.navigate(
            reservation=reservation,
            url=page_url(SECOND_PAGE),
            wait_until="load",
        )
        assert navigated.title == "Second Page"
        assert navigated.url.startswith("data:text/html")

        await session.unreserve_tab(reservation)
        tabs = await session.list_tabs()
        assert tabs[0].reserved is False
        with pytest.raises(ServerError) as excinfo:
            await session.get_html(reservation=reservation, selector=None, frame=())
        assert expect_server_error(excinfo.value).code is ErrorCode.INVALID_RESERVATION
        second_reservation = await session.reserve_tab(opened.tab_id)
        await session.close_tab(second_reservation)
        assert await session.list_tabs() == []

        shadow_opened = await session.open_tab(
            url=page_url(FORM_PAGE),
            capture_closed_shadow_roots=True,
            viewport_size=None,
        )
        closed_snapshot = json.loads(
            await session.snapshot(reservation=shadow_opened.reservation, frame=())
        )
        closed_button = next(
            element
            for element in closed_snapshot["interactive_elements"]
            if element.get("id") == "inner-closed"
        )
        assert "selector" not in closed_button
        await session.click_at(
            reservation=shadow_opened.reservation,
            x=float(closed_button["at"][0]),
            y=float(closed_button["at"][1]),
            hold_seconds=0.0,
        )
        closed_title = await session.eval_js(
            reservation=shadow_opened.reservation,
            expression="document.title",
            frame=(),
        )
        assert closed_title == json.dumps("closed-clicked")
        await session.close_tab(shadow_opened.reservation)

    asyncio.run(with_session(tmp_path, scenario))


@requires_engine
def test_browser_session_reservation_expiry_and_garbage_collection(tmp_path: Path) -> None:
    async def scenario(session: BrowserSession) -> None:
        opened = await session.open_tab(
            url=page_url(SECOND_PAGE),
            capture_closed_shadow_roots=False,
            viewport_size=None,
        )
        await asyncio.sleep(0.4)
        with pytest.raises(ServerError) as excinfo:
            await session.get_html(reservation=opened.reservation, selector=None, frame=())
        error = expect_server_error(excinfo.value)
        assert error.code is ErrorCode.RESERVATION_EXPIRED
        assert opened.tab_id in error.message
        tabs = await session.list_tabs()
        assert [tab.tab_id for tab in tabs] == [opened.tab_id]
        assert tabs[0].reserved is False
        second_reservation = await session.reserve_tab(opened.tab_id)
        await asyncio.sleep(0.9)
        closed = await session.collect_garbage()
        assert closed == [opened.tab_id]
        assert await session.list_tabs() == []
        with pytest.raises(ServerError) as excinfo:
            await session.get_html(reservation=second_reservation, selector=None, frame=())
        assert expect_server_error(excinfo.value).code is ErrorCode.RESERVATION_EXPIRED

    asyncio.run(
        with_session(
            tmp_path,
            scenario,
            reservation_inactivity_seconds=0.2,
            tab_inactivity_seconds=0.5,
        )
    )


LEAF_DOCUMENT = (
    '<html><body><button id="leaf-button">Leaf Button</button>'
    '<p id="leaf-text">leaf text</p>'
    '<script>document.getElementById("leaf-button")'
    '.addEventListener("click", () => { document.title = "leaf-clicked"; });</script>'
    "</body></html>"
)
INNER_DOCUMENT = (
    '<html><body><iframe id="inner-frame" src="'
    + page_url(LEAF_DOCUMENT)
    + '"></iframe></body></html>'
)
OUTER_DOCUMENT = (
    '<html><body><iframe id="outer-frame" src="'
    + page_url(INNER_DOCUMENT)
    + '"></iframe></body></html>'
)


@requires_engine
def test_browser_session_nested_frames(tmp_path: Path) -> None:
    async def scenario(session: BrowserSession) -> None:
        opened = await session.open_tab(
            url=page_url(OUTER_DOCUMENT),
            capture_closed_shadow_roots=False,
            viewport_size=None,
        )
        reservation = opened.reservation
        snapshot_payload = json.loads(await session.snapshot(reservation=reservation, frame=()))
        frame_chains = [
            tuple(frame["frame"])
            for frame in snapshot_payload.get("frames", [])
            if frame.get("frame")
        ]
        nested_chains = [chain for chain in frame_chains if len(chain) == 2]
        assert len(nested_chains) == 1
        nested_chain = nested_chains[0]
        assert nested_chain[0] == "#outer-frame"
        assert nested_chain[1] == "#inner-frame"

        leaf_elements = [
            element
            for element in snapshot_payload["interactive_elements"]
            if element.get("id") == "leaf-button"
        ]
        assert len(leaf_elements) == 1
        leaf_button = leaf_elements[0]
        assert leaf_button.get("frame") == list(nested_chain)
        leaf_html = await session.get_html(
            reservation=reservation,
            selector="#leaf-text",
            frame=nested_chain,
        )
        assert "leaf text" in leaf_html
        nested_snapshot = json.loads(
            await session.snapshot(reservation=reservation, frame=nested_chain)
        )
        assert all(
            element.get("frame") == list(nested_chain)
            for element in nested_snapshot["interactive_elements"]
        )
        await session.click_at(
            reservation=reservation,
            x=float(leaf_button["at"][0]),
            y=float(leaf_button["at"][1]),
            hold_seconds=0.0,
        )
        leaf_title = await session.eval_js(
            reservation=reservation,
            expression="document.title",
            frame=nested_chain,
        )
        assert leaf_title == json.dumps("leaf-clicked")
        await session.close_tab(reservation)

    asyncio.run(with_session(tmp_path, scenario))


@requires_engine
def test_close_tab_failure_keeps_the_tab_tracked(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def scenario(session: BrowserSession) -> None:
        opened = await session.open_tab(
            url=page_url(SECOND_PAGE),
            capture_closed_shadow_roots=False,
            viewport_size=None,
        )
        page = session._pages[opened.tab_id]
        page_class = type(page)
        original_close = page_class.close

        async def failing_close(self: object, *arguments: object, **keywords: object) -> None:
            raise PlaywrightError("close failed")

        monkeypatch.setattr(page_class, "close", failing_close)
        with pytest.raises(PlaywrightError, match="close failed"):
            await session.close_tab(opened.reservation)
        listed = await session.list_tabs()
        assert [tab.tab_id for tab in listed] == [opened.tab_id]
        assert listed[0].reserved is True
        monkeypatch.setattr(page_class, "close", original_close)
        await session.close_tab(opened.reservation)
        assert await session.list_tabs() == []

    asyncio.run(with_session(tmp_path, scenario))


@requires_engine
def test_garbage_collection_close_failure_keeps_the_tab_tracked(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def scenario(session: BrowserSession) -> None:
        opened = await session.open_tab(
            url=page_url(SECOND_PAGE),
            capture_closed_shadow_roots=False,
            viewport_size=None,
        )
        page = session._pages[opened.tab_id]
        page_class = type(page)
        original_close = page_class.close

        async def failing_close(self: object, *arguments: object, **keywords: object) -> None:
            raise PlaywrightError("close failed")

        monkeypatch.setattr(page_class, "close", failing_close)
        assert await session.collect_garbage() == []
        listed = await session.list_tabs()
        assert [tab.tab_id for tab in listed] == [opened.tab_id]
        monkeypatch.setattr(page_class, "close", original_close)
        assert await session.collect_garbage() == [opened.tab_id]
        assert await session.list_tabs() == []

    asyncio.run(
        with_session(
            tmp_path,
            scenario,
            tab_inactivity_seconds=0.0,
        )
    )


VIEWPORT_TITLE_PAGE = (
    "<!doctype html><html><head><title>initial</title>"
    "<script>document.title = innerWidth + 'x' + innerHeight;</script>"
    '</head><body><p id="viewport">viewport</p></body></html>'
)

METRICS_EXPRESSION = (
    "({width: innerWidth, height: innerHeight, "
    "screenWidth: screen.width, screenHeight: screen.height})"
)


@requires_engine
def test_browser_session_applies_and_resizes_per_tab_viewports(tmp_path: Path) -> None:
    async def scenario(session: BrowserSession) -> None:
        sized = await session.open_tab(
            url=page_url(VIEWPORT_TITLE_PAGE),
            capture_closed_shadow_roots=False,
            viewport_size=ViewportSize(width=800, height=600),
        )
        default = await session.open_tab(
            url=page_url(VIEWPORT_TITLE_PAGE),
            capture_closed_shadow_roots=False,
            viewport_size=None,
        )
        sized_title = await session.eval_js(
            reservation=sized.reservation,
            expression="document.title",
            frame=(),
        )
        assert json.loads(sized_title) == "800x600"
        sized_before: dict[str, int] = json.loads(
            await session.eval_js(
                reservation=sized.reservation,
                expression=METRICS_EXPRESSION,
                frame=(),
            )
        )
        assert sized_before["width"] == 800
        assert sized_before["height"] == 600
        default_before: dict[str, int] = json.loads(
            await session.eval_js(
                reservation=default.reservation,
                expression=METRICS_EXPRESSION,
                frame=(),
            )
        )
        assert default_before["screenWidth"] == sized_before["screenWidth"]
        assert default_before["screenHeight"] == sized_before["screenHeight"]

        await session.resize_tab(
            reservation=sized.reservation,
            viewport_size=ViewportSize(width=1024, height=768),
        )
        device_pixel_ratio = float(
            json.loads(
                await session.eval_js(
                    reservation=sized.reservation,
                    expression="devicePixelRatio",
                    frame=(),
                )
            )
        )
        sized_after: dict[str, int] = json.loads(
            await session.eval_js(
                reservation=sized.reservation,
                expression=METRICS_EXPRESSION,
                frame=(),
            )
        )
        assert sized_after["width"] == 1024
        assert sized_after["height"] == 768
        assert sized_after["screenWidth"] == sized_before["screenWidth"]
        assert sized_after["screenHeight"] == sized_before["screenHeight"]
        default_after: dict[str, int] = json.loads(
            await session.eval_js(
                reservation=default.reservation,
                expression=METRICS_EXPRESSION,
                frame=(),
            )
        )
        assert default_after == default_before

        watch_path = Path(
            await session.watch(
                reservation=sized.reservation,
                screenshot_name="Resized tab viewport",
            )
        )
        png = watch_path.read_bytes()
        assert png[:8] == b"\x89PNG\r\n\x1a\n"
        assert int.from_bytes(png[16:20], "big") == round(1024 * device_pixel_ratio)
        assert int.from_bytes(png[20:24], "big") == round(768 * device_pixel_ratio)

    asyncio.run(with_session(tmp_path, scenario))
