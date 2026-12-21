from __future__ import annotations

import argparse
import contextlib
import os
import subprocess
import sys

import psutil

SESSION_TOKEN_ENV = "PI_BROWSER_CONTROL_SESSION_TOKEN"
_TERMINATE_TIMEOUT_SECONDS = 3.0


def terminate_processes_with_token(
    session_token: str,
    env_name: str = SESSION_TOKEN_ENV,
) -> int:
    if not session_token:
        return 0
    own_pid = os.getpid()
    targets: list[psutil.Process] = []
    for process in psutil.process_iter():
        if process.pid == own_pid:
            continue
        try:
            environment = process.environ()
        except psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess:
            continue
        if environment.get(env_name) == session_token:
            targets.append(process)
    for process in reversed(targets):
        try:
            process.terminate()
        except psutil.NoSuchProcess:
            continue
    _, alive = psutil.wait_procs(targets, timeout=_TERMINATE_TIMEOUT_SECONDS)
    for process in alive:
        try:
            process.kill()
        except psutil.NoSuchProcess:
            continue
    if alive:
        psutil.wait_procs(alive, timeout=_TERMINATE_TIMEOUT_SECONDS)
    return len(targets)


def spawn_watchdog(session_token: str) -> subprocess.Popen[bytes]:
    environment = os.environ.copy()
    environment.pop(SESSION_TOKEN_ENV, None)
    return subprocess.Popen(
        [
            sys.executable,
            "-m",
            "pi_invisible_playwright_browser.watchdog",
            "--session-token",
            session_token,
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=environment,
        start_new_session=True,
    )


def stop_watchdog(watchdog: subprocess.Popen[bytes], timeout: float = 5.0) -> None:
    if watchdog.stdin is not None:
        with contextlib.suppress(OSError):
            watchdog.stdin.close()
    try:
        watchdog.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        watchdog.terminate()
        try:
            watchdog.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            watchdog.kill()
            watchdog.wait(timeout=timeout)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="pi-invisible-playwright-browser-watchdog")
    parser.add_argument("--session-token", required=True)
    parsed = parser.parse_args(argv)
    stream = sys.stdin.buffer
    while stream.read(4096):
        pass
    terminate_processes_with_token(parsed.session_token)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
