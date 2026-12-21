from __future__ import annotations

import asyncio
import contextlib
import json
import re
import urllib.parse
import uuid
from pathlib import Path

import pytest
from invisible_core.download import engine_status

from hermetic_geo import install_hermetic_geo
from pi_invisible_playwright_browser.browser import BrowserSession, BrowserSessionConfig
from pi_invisible_playwright_browser.server import ServerConfig, serve

ENGINE_READY, ENGINE_DETAIL = engine_status()
requires_engine = pytest.mark.skipif(
    not ENGINE_READY,
    reason=f"invisible-playwright engine not available: {ENGINE_DETAIL}",
)


@pytest.fixture(autouse=True)
def _hermetic_geo(monkeypatch: pytest.MonkeyPatch) -> None:
    install_hermetic_geo(monkeypatch)


PAGE_HTML = """<!doctype html><html><head><title>Socket Page</title></head><body>
<h1 id="title">Socket Page</h1>
<input id="field" value="">
<select name="pick">
  <option value="x">Ex</option>
  <option value="y">Why</option>
</select>
<input type="checkbox" id="check">
<input type="range" name="range" min="0" max="10" step="1" value="2" style="width:300px">
<input type="file" id="file">
</body></html>"""

SECOND_HTML = (
    "<!doctype html><html><head><title>Second Socket Page</title></head><body>"
    "<p id='second'>second</p></body></html>"
)


SHADOW_PAGE = """<!doctype html><html><head><title>Shadow Page</title></head><body>
<div id="open-host"></div>
<div id="closed-host"></div>
<iframe id="frame" srcdoc="<p id='inner-text'>inside</p>"></iframe>
<script>
const openRoot = document.getElementById('open-host').attachShadow({mode: 'open'});
openRoot.innerHTML = '<button id="inner-open">Open</button>';
openRoot.getElementById('inner-open')
  .addEventListener('click', () => { document.title = 'open-clicked'; });
const closedRoot = document.getElementById('closed-host').attachShadow({mode: 'closed'});
closedRoot.innerHTML = '<button id="inner-closed">Closed</button>';
closedRoot.getElementById('inner-closed')
  .addEventListener('click', () => { document.title = 'closed-clicked'; });
</script></body></html>"""


def page_url(html: str) -> str:
    return "data:text/html;charset=utf-8," + urllib.parse.quote(html)


async def send_raw(
    socket_path: Path,
    method: str,
    params: dict[str, object],
) -> dict[str, object]:
    reader, writer = await asyncio.open_unix_connection(str(socket_path))
    payload = {"id": uuid.uuid4().hex, "method": method, "params": params}
    writer.write((json.dumps(payload) + "\n").encode())
    await writer.drain()
    line = await asyncio.wait_for(reader.readline(), timeout=60)
    writer.close()
    with contextlib.suppress(OSError):
        await writer.wait_closed()
    response: object = json.loads(line)
    if not isinstance(response, dict):
        raise AssertionError(f"response must be an object: {response!r}")
    return response


async def send_request(
    socket_path: Path,
    method: str,
    params: dict[str, object],
) -> object:
    response = await send_raw(socket_path, method, params)
    if response.get("ok") is not True:
        raise AssertionError(f"{method} failed: {response!r}")
    return response.get("payload")


def expect_dict(payload: object) -> dict[str, object]:
    if not isinstance(payload, dict):
        raise AssertionError(f"payload must be an object: {payload!r}")
    return payload


def expect_content(payload: object) -> str:
    content = expect_dict(payload).get("content")
    if not isinstance(content, str):
        raise AssertionError(f"payload must carry content: {payload!r}")
    return content


def expect_path(payload: object) -> Path:
    raw_path = expect_dict(payload).get("path")
    if not isinstance(raw_path, str):
        raise AssertionError(f"payload must carry path: {payload!r}")
    return Path(raw_path)


@requires_engine
def test_socket_requests_reach_a_real_browser_session(tmp_path: Path) -> None:
    async def scenario() -> None:
        runtime_dir = tmp_path / "runtime"
        socket_path = tmp_path / "browser.sock"
        server_config = ServerConfig(
            socket_path=socket_path,
            runtime_dir=runtime_dir,
            idle_timeout_seconds=2.0,
            tab_gc_interval_seconds=3600.0,
        )
        session = BrowserSession(BrowserSessionConfig(runtime_dir=runtime_dir))
        server_task = asyncio.create_task(serve(server_config, session))
        try:
            for _ in range(600):
                if socket_path.exists():
                    try:
                        reader, writer = await asyncio.open_unix_connection(str(socket_path))
                    except OSError:
                        pass
                    else:
                        writer.close()
                        await writer.wait_closed()
                        del reader
                        break
                await asyncio.sleep(0.05)
            else:
                raise AssertionError("server did not start")

            opened = expect_dict(
                await send_request(socket_path, "open_tab", {"url": page_url(PAGE_HTML)})
            )
            tab_id = str(opened["tab_id"])
            reservation = str(opened["reservation"])

            tabs = await send_request(socket_path, "list_tabs", {})
            if not isinstance(tabs, list):
                raise AssertionError(f"list_tabs must be a list: {tabs!r}")
            if tabs[0]["tab_id"] != tab_id or tabs[0]["title"] != "Socket Page":
                raise AssertionError(f"unexpected tab listing: {tabs!r}")

            html_payload = expect_content(
                await send_request(
                    socket_path,
                    "get_html",
                    {"reservation": reservation, "selector": "#title"},
                )
            )
            if html_payload != '<h1 id="title">Socket Page</h1>':
                raise AssertionError(f"unexpected html: {html_payload!r}")

            markdown_payload = expect_content(
                await send_request(
                    socket_path,
                    "get_markdown",
                    {"reservation": reservation, "selector": "#title"},
                )
            )
            if "# Socket Page" not in markdown_payload:
                raise AssertionError(f"unexpected markdown: {markdown_payload!r}")

            eval_payload = expect_content(
                await send_request(
                    socket_path,
                    "eval_js",
                    {"reservation": reservation, "expression": "document.title"},
                )
            )
            if eval_payload != json.dumps("Socket Page"):
                raise AssertionError(f"unexpected eval result: {eval_payload!r}")

            await send_request(
                socket_path,
                "type",
                {"reservation": reservation, "selector": "#field", "text": "hello"},
            )
            await send_request(
                socket_path,
                "select_option",
                {
                    "reservation": reservation,
                    "selector": "select[name='pick']",
                    "option_value": "Why",
                },
            )
            await send_request(
                socket_path,
                "click",
                {"reservation": reservation, "selector": "#check"},
            )
            await send_request(
                socket_path,
                "press_key",
                {"reservation": reservation, "key": "Escape"},
            )
            browser_state = json.loads(
                expect_content(
                    await send_request(
                        socket_path,
                        "eval_js",
                        {
                            "reservation": reservation,
                            "expression": (
                                "({field: document.querySelector('#field').value,"
                                " picked: document.querySelector(\"select[name='pick']\").value,"
                                " checked: document.querySelector('#check').checked})"
                            ),
                        },
                    )
                )
            )
            if browser_state != {"field": "hello", "picked": "y", "checked": True}:
                raise AssertionError(f"unexpected interaction state: {browser_state!r}")

            snapshot_raw = expect_content(
                await send_request(socket_path, "snapshot", {"reservation": reservation})
            )
            snapshot = json.loads(snapshot_raw)
            checkbox_element = next(
                element
                for element in snapshot["interactive_elements"]
                if element.get("id") == "check"
            )
            await send_request(
                socket_path,
                "click_at",
                {
                    "reservation": reservation,
                    "x": checkbox_element["at"][0],
                    "y": checkbox_element["at"][1],
                },
            )
            unchecked = expect_content(
                await send_request(
                    socket_path,
                    "eval_js",
                    {
                        "reservation": reservation,
                        "expression": "document.querySelector('#check').checked",
                    },
                )
            )
            if unchecked != "false":
                raise AssertionError(f"click_at did not toggle the checkbox: {unchecked!r}")

            slider = json.loads(
                expect_content(
                    await send_request(
                        socket_path,
                        "eval_js",
                        {
                            "reservation": reservation,
                            "expression": (
                                "(() => { const r = document.querySelector(\"input[name='range']\")"
                                ".getBoundingClientRect();"
                                " return [Math.round(r.left + 6), Math.round(r.top + r.height / 2),"
                                " Math.round(r.right - 6), Math.round(r.top + r.height / 2)]; })()"
                            ),
                        },
                    )
                )
            )
            await send_request(
                socket_path,
                "drag",
                {
                    "reservation": reservation,
                    "strokes": [[[slider[0], slider[1]], [slider[2], slider[3]]]],
                },
            )
            slider_value = expect_content(
                await send_request(
                    socket_path,
                    "eval_js",
                    {
                        "reservation": reservation,
                        "expression": (
                            "Number(document.querySelector(\"input[name='range']\").value)"
                        ),
                    },
                )
            )
            if int(slider_value) <= 2:
                raise AssertionError(f"drag did not move the slider: {slider_value!r}")

            upload_file = tmp_path / "upload.txt"
            upload_file.write_text("upload")
            await send_request(
                socket_path,
                "upload_files",
                {
                    "reservation": reservation,
                    "selector": "#file",
                    "paths": [str(upload_file)],
                },
            )
            uploaded = expect_content(
                await send_request(
                    socket_path,
                    "eval_js",
                    {
                        "reservation": reservation,
                        "expression": "document.querySelector('#file').files[0].name",
                    },
                )
            )
            if uploaded != json.dumps("upload.txt"):
                raise AssertionError(f"upload did not attach the file: {uploaded!r}")

            for method in ("screenshot_selector", "screenshot_full", "watch"):
                params: dict[str, object] = {
                    "reservation": reservation,
                    "screenshot_name": f"Socket {method}",
                }
                if method == "screenshot_selector":
                    params["selector"] = "#title"
                shot_path = expect_path(await send_request(socket_path, method, params))
                if not shot_path.is_file():
                    raise AssertionError(f"{method} did not write the screenshot: {shot_path}")
                if shot_path.parent.parent != runtime_dir / "screenshots":
                    raise AssertionError(f"unexpected screenshot layout: {shot_path}")
                if re.match(
                    r"^[a-z0-9-]+-\d{14}\.\d{6}\.png$", shot_path.name
                ) is None or not shot_path.name.startswith(f"socket-{method.replace('_', '-')}-"):
                    raise AssertionError(f"unexpected screenshot name: {shot_path.name}")

            navigated = expect_dict(
                await send_request(
                    socket_path,
                    "navigate",
                    {
                        "reservation": reservation,
                        "url": page_url(SECOND_HTML),
                        "wait_until": "load",
                    },
                )
            )
            if navigated.get("title") != "Second Socket Page":
                raise AssertionError(f"unexpected navigation result: {navigated!r}")

            await send_request(socket_path, "unreserve_tab", {"reservation": reservation})
            listed_after_unreserve = await send_request(socket_path, "list_tabs", {})
            if not isinstance(listed_after_unreserve, list):
                raise AssertionError("list_tabs must be a list")
            if listed_after_unreserve[0]["reserved"] is not False:
                raise AssertionError(f"tab should be free: {listed_after_unreserve!r}")
            reserved = expect_dict(
                await send_request(socket_path, "reserve_tab", {"tab_id": tab_id})
            )
            new_reservation = str(reserved["reservation"])
            await send_request(socket_path, "close_tab", {"reservation": new_reservation})
            remaining = await send_request(socket_path, "list_tabs", {})
            if remaining != []:
                raise AssertionError(f"tab was not closed: {remaining!r}")

            shadow_opened = expect_dict(
                await send_request(
                    socket_path,
                    "open_tab",
                    {"url": page_url(SHADOW_PAGE), "capture_closed_shadow_roots": True},
                )
            )
            shadow_reservation = str(shadow_opened["reservation"])
            shadow_snapshot = json.loads(
                expect_content(
                    await send_request(
                        socket_path,
                        "snapshot",
                        {"reservation": shadow_reservation},
                    )
                )
            )
            open_shadow_element = next(
                element
                for element in shadow_snapshot["interactive_elements"]
                if element.get("id") == "inner-open"
            )
            if open_shadow_element.get("selector") != "#open-host >> #inner-open":
                raise AssertionError(f"unexpected open shadow selector: {open_shadow_element!r}")
            closed_shadow_element = next(
                element
                for element in shadow_snapshot["interactive_elements"]
                if element.get("id") == "inner-closed"
            )
            if "selector" in closed_shadow_element or "at" not in closed_shadow_element:
                raise AssertionError(f"unexpected closed shadow element: {closed_shadow_element!r}")
            await send_request(
                socket_path,
                "click",
                {
                    "reservation": shadow_reservation,
                    "selector": open_shadow_element["selector"],
                },
            )
            open_shadow_title = expect_content(
                await send_request(
                    socket_path,
                    "eval_js",
                    {"reservation": shadow_reservation, "expression": "document.title"},
                )
            )
            if open_shadow_title != json.dumps("open-clicked"):
                raise AssertionError(f"open shadow click failed: {open_shadow_title!r}")
            await send_request(
                socket_path,
                "click_at",
                {
                    "reservation": shadow_reservation,
                    "x": closed_shadow_element["at"][0],
                    "y": closed_shadow_element["at"][1],
                },
            )
            closed_shadow_title = expect_content(
                await send_request(
                    socket_path,
                    "eval_js",
                    {"reservation": shadow_reservation, "expression": "document.title"},
                )
            )
            if closed_shadow_title != json.dumps("closed-clicked"):
                raise AssertionError(f"closed shadow click failed: {closed_shadow_title!r}")
            shadow_frames = shadow_snapshot.get("frames", [])
            frame_chain = next(frame["frame"] for frame in shadow_frames if frame.get("frame"))
            frame_html = expect_content(
                await send_request(
                    socket_path,
                    "get_html",
                    {
                        "reservation": shadow_reservation,
                        "selector": "#inner-text",
                        "frame": frame_chain,
                    },
                )
            )
            if "inside" not in frame_html:
                raise AssertionError(f"iframe html missing: {frame_html!r}")
            await send_request(
                socket_path,
                "close_tab",
                {"reservation": shadow_reservation},
            )
            if await send_request(socket_path, "list_tabs", {}) != []:
                raise AssertionError("shadow tab was not closed")

            viewport_opened = expect_dict(
                await send_request(
                    socket_path,
                    "open_tab",
                    {"url": page_url(SECOND_HTML), "viewport_size": "800x600"},
                )
            )
            viewport_reservation = str(viewport_opened["reservation"])
            opened_metrics = json.loads(
                expect_content(
                    await send_request(
                        socket_path,
                        "eval_js",
                        {
                            "reservation": viewport_reservation,
                            "expression": "({width: innerWidth, height: innerHeight})",
                        },
                    )
                )
            )
            if opened_metrics != {"width": 800, "height": 600}:
                raise AssertionError(f"unexpected opened viewport: {opened_metrics!r}")
            await send_request(
                socket_path,
                "resize_tab",
                {"reservation": viewport_reservation, "viewport_size": "1024x768"},
            )
            resized_metrics = json.loads(
                expect_content(
                    await send_request(
                        socket_path,
                        "eval_js",
                        {
                            "reservation": viewport_reservation,
                            "expression": "({width: innerWidth, height: innerHeight})",
                        },
                    )
                )
            )
            if resized_metrics != {"width": 1024, "height": 768}:
                raise AssertionError(f"unexpected resized viewport: {resized_metrics!r}")
            await send_request(
                socket_path,
                "close_tab",
                {"reservation": viewport_reservation},
            )

            await asyncio.wait_for(server_task, timeout=15)
            if socket_path.exists():
                raise AssertionError("socket should be removed after idle exit")
        finally:
            if not server_task.done():
                server_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await server_task

    asyncio.run(scenario())


@requires_engine
def test_socket_reservation_expiry_and_garbage_collection(tmp_path: Path) -> None:
    async def scenario() -> None:
        runtime_dir = tmp_path / "runtime"
        socket_path = tmp_path / "browser.sock"
        server_config = ServerConfig(
            socket_path=socket_path,
            runtime_dir=runtime_dir,
            idle_timeout_seconds=5.0,
            tab_gc_interval_seconds=0.1,
        )
        session = BrowserSession(
            BrowserSessionConfig(
                runtime_dir=runtime_dir,
                reservation_inactivity_seconds=0.25,
                tab_inactivity_seconds=2.0,
            )
        )
        server_task = asyncio.create_task(serve(server_config, session))
        try:
            for _ in range(600):
                if socket_path.exists():
                    try:
                        reader, writer = await asyncio.open_unix_connection(str(socket_path))
                    except OSError:
                        pass
                    else:
                        writer.close()
                        await writer.wait_closed()
                        del reader
                        break
                await asyncio.sleep(0.05)
            else:
                raise AssertionError("server did not start")

            opened = expect_dict(
                await send_request(socket_path, "open_tab", {"url": page_url(SECOND_HTML)})
            )
            tab_id = str(opened["tab_id"])
            reservation = str(opened["reservation"])
            await asyncio.sleep(0.4)
            expired = await send_raw(
                socket_path,
                "get_html",
                {"reservation": reservation},
            )
            expired_error = expired.get("error")
            if (
                expired.get("ok") is not False
                or not isinstance(expired_error, dict)
                or expired_error.get("code") != "reservation_expired"
                or tab_id not in str(expired_error.get("message", ""))
            ):
                raise AssertionError(f"expected reservation_expired for {tab_id}: {expired!r}")
            listed = await send_request(socket_path, "list_tabs", {})
            if not isinstance(listed, list) or listed[0]["reserved"] is not False:
                raise AssertionError(f"tab should be free after expiry: {listed!r}")
            reserved = expect_dict(
                await send_request(socket_path, "reserve_tab", {"tab_id": tab_id})
            )
            new_reservation = str(reserved["reservation"])
            deadline = asyncio.get_running_loop().time() + 5.0
            while True:
                listed_after_gc = await send_request(socket_path, "list_tabs", {})
                if listed_after_gc == []:
                    break
                if asyncio.get_running_loop().time() >= deadline:
                    raise AssertionError(
                        f"garbage collector did not close the tab: {listed_after_gc!r}"
                    )
                await asyncio.sleep(0.1)
            gone = await send_raw(
                socket_path,
                "get_html",
                {"reservation": new_reservation},
            )
            gone_error = gone.get("error")
            if (
                gone.get("ok") is not False
                or not isinstance(gone_error, dict)
                or gone_error.get("code") != "reservation_expired"
            ):
                raise AssertionError(f"expected expired token after GC: {gone!r}")
            await asyncio.wait_for(server_task, timeout=15)
        finally:
            if not server_task.done():
                server_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await server_task

    asyncio.run(scenario())


def browser_session_resources_released(session: BrowserSession) -> bool:
    return (
        session._browser is None
        and session._context is None
        and not session._pages
        and session._watchdog is None
    )


@requires_engine
def test_socket_shutdown_stops_the_browser_session_and_removes_the_socket(
    tmp_path: Path,
) -> None:
    async def scenario() -> None:
        runtime_dir = tmp_path / "runtime"
        socket_path = tmp_path / "browser.sock"
        server_config = ServerConfig(
            socket_path=socket_path,
            runtime_dir=runtime_dir,
            idle_timeout_seconds=60.0,
            tab_gc_interval_seconds=3600.0,
        )
        session = BrowserSession(BrowserSessionConfig(runtime_dir=runtime_dir))
        server_task = asyncio.create_task(serve(server_config, session))
        try:
            for _ in range(600):
                if socket_path.exists():
                    try:
                        reader, writer = await asyncio.open_unix_connection(str(socket_path))
                    except OSError:
                        pass
                    else:
                        writer.close()
                        await writer.wait_closed()
                        del reader
                        break
                await asyncio.sleep(0.05)
            else:
                raise AssertionError("server did not start")
            await send_request(socket_path, "open_tab", {"url": page_url(PAGE_HTML)})
            if session._browser is None:
                raise AssertionError("browser should be running before shutdown")
            payload = await send_request(socket_path, "shutdown", {})
            if payload != {}:
                raise AssertionError(f"unexpected shutdown payload: {payload!r}")
            await asyncio.wait_for(server_task, timeout=15)
            if socket_path.exists():
                raise AssertionError("socket should be removed after shutdown")
            if not browser_session_resources_released(session):
                raise AssertionError("browser session resources should be released after shutdown")
        finally:
            if not server_task.done():
                server_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await server_task

    asyncio.run(scenario())
