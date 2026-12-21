from __future__ import annotations

import os
import subprocess
import sys
import time

from pi_invisible_playwright_browser.watchdog import (
    SESSION_TOKEN_ENV,
    spawn_watchdog,
    stop_watchdog,
    terminate_processes_with_token,
)


def spawn_sleeper(environment: dict[str, str] | None = None) -> subprocess.Popen[bytes]:
    return subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(30)"],
        env=environment,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def test_terminate_processes_with_token_kills_only_matching_processes() -> None:
    target = spawn_sleeper({**os.environ, SESSION_TOKEN_ENV: "token-target"})
    bystander = spawn_sleeper({**os.environ, SESSION_TOKEN_ENV: "token-other"})
    try:
        killed = terminate_processes_with_token("token-target")
        assert killed == 1
        target.wait(timeout=5)
        assert target.returncode is not None
        assert bystander.poll() is None
    finally:
        for process in (target, bystander):
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)


def test_terminate_processes_with_empty_token_does_nothing() -> None:
    assert terminate_processes_with_token("") == 0


def test_stop_watchdog_closes_stdin_and_reaps_the_process() -> None:
    watchdog = spawn_watchdog("no-such-token")
    assert watchdog.poll() is None
    stop_watchdog(watchdog)
    assert watchdog.returncode == 0


def test_watchdog_kills_the_browser_tree_when_the_server_pipe_closes() -> None:
    token = "watchdog-reap-token"
    browser = spawn_sleeper({**os.environ, SESSION_TOKEN_ENV: token})
    watchdog = spawn_watchdog(token)
    try:
        assert watchdog.poll() is None
        assert browser.poll() is None
        stop_watchdog(watchdog)
        deadline = time.monotonic() + 5
        while browser.poll() is None and time.monotonic() < deadline:
            time.sleep(0.05)
        assert browser.poll() is not None
    finally:
        for process in (browser, watchdog):
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)
