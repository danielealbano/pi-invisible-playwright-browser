from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.parse
import uuid
from pathlib import Path

import psutil
import pytest
from invisible_core.download import engine_status

ENGINE_READY, ENGINE_DETAIL = engine_status()
requires_engine = pytest.mark.skipif(
    not ENGINE_READY,
    reason=f"invisible-playwright engine not available: {ENGINE_DETAIL}",
)

TOKEN_VAR = "PI_BROWSER_CONTROL_SESSION_TOKEN"
LAUNCHER = (
    "import sys\n"
    "import invisible_playwright.async_api as async_api\n"
    "from invisible_core._exit import Exit\n"
    "from invisible_core._geo import session_geo_of\n"
    "geo = session_geo_of(\n"
    "    Exit(seen='203.0.113.10', v4='203.0.113.10', v6=None, udp=None, seen_error=None),\n"
    "    'UTC', None, 'en-US')\n"
    "async_api.prepare_session_geo = lambda *args, **kwargs: geo\n"
    "from pi_invisible_playwright_browser.__main__ import main\n"
    "raise SystemExit(main(sys.argv[1:]))\n"
)


def request(socket_path: Path, method: str, params: dict[str, object]) -> object:
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
        connection.settimeout(60)
        connection.connect(str(socket_path))
        payload = {"id": uuid.uuid4().hex, "method": method, "params": params}
        connection.sendall((json.dumps(payload) + "\n").encode())
        buffer = b""
        while b"\n" not in buffer:
            chunk = connection.recv(65536)
            if not chunk:
                raise AssertionError(f"server closed the connection before answering {method}")
            buffer += chunk
    parsed: object = json.loads(buffer.split(b"\n", 1)[0])
    if not isinstance(parsed, dict) or parsed.get("ok") is not True:
        raise AssertionError(f"{method} failed: {parsed!r}")
    return parsed.get("payload")


def processes_with_token(session_token: str, excluded_pids: set[int]) -> list[psutil.Process]:
    found: list[psutil.Process] = []
    for process in psutil.process_iter():
        if process.pid in excluded_pids:
            continue
        try:
            environment = process.environ()
        except psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess:
            continue
        if environment.get(TOKEN_VAR) == session_token:
            found.append(process)
    return found


@requires_engine
def test_sigkill_of_the_real_server_reaps_the_browser_tree(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime"
    socket_path = tmp_path / "browser.sock"
    log_file = tmp_path / "server.log"
    server = subprocess.Popen(
        [
            sys.executable,
            "-c",
            LAUNCHER,
            "--socket",
            str(socket_path),
            "--runtime-dir",
            str(runtime_dir),
            "--log-file",
            str(log_file),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    session_token = ""
    try:
        deadline = time.monotonic() + 120
        ready = False
        while time.monotonic() < deadline:
            if server.poll() is not None:
                log_tail = log_file.read_text() if log_file.exists() else "<no log>"
                raise AssertionError(f"server exited with {server.returncode}: {log_tail}")
            if socket_path.exists():
                try:
                    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
                        probe.connect(str(socket_path))
                except OSError:
                    pass
                else:
                    ready = True
                    break
            time.sleep(0.05)
        assert ready, "server did not become ready"

        page = "data:text/html;charset=utf-8," + urllib.parse.quote(
            "<!doctype html><html><body><p id='x'>hello</p></body></html>"
        )
        opened_payload = request(socket_path, "open_tab", {"url": page})
        assert isinstance(opened_payload, dict)
        reservation = str(opened_payload["reservation"])
        html_payload = request(
            socket_path,
            "get_html",
            {"reservation": reservation, "selector": "#x"},
        )
        assert isinstance(html_payload, dict)

        descendants = psutil.Process(server.pid).children(recursive=True)
        for child in descendants:
            try:
                environment = child.environ()
            except psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess:
                continue
            token = environment.get(TOKEN_VAR, "")
            if token:
                session_token = token
                break
        assert session_token != ""
        browser_processes = processes_with_token(session_token, {server.pid, os.getpid()})
        assert len(browser_processes) > 0

        server.kill()
        server.wait(timeout=10)
        deadline = time.monotonic() + 15
        surviving: list[int] = []
        while time.monotonic() < deadline:
            surviving = [
                process.pid
                for process in processes_with_token(session_token, {server.pid, os.getpid()})
                if process.is_running() and process.status() != psutil.STATUS_ZOMBIE
            ]
            if not surviving:
                break
            time.sleep(0.2)
        assert surviving == []
    finally:
        if server.poll() is None:
            server.kill()
            server.wait(timeout=10)
        if session_token:
            for process in processes_with_token(session_token, {server.pid, os.getpid()}):
                try:
                    process.kill()
                except psutil.NoSuchProcess:
                    continue
