from __future__ import annotations

import logging
from pathlib import Path

from pi_invisible_playwright_browser.__main__ import build_parser, configure_logging, main


def test_build_parser_defaults() -> None:
    arguments = build_parser().parse_args(
        ["--socket", "/tmp/server.sock", "--runtime-dir", "/tmp/rt", "--log-file", "/tmp/s.log"]
    )
    assert arguments.socket == "/tmp/server.sock"
    assert arguments.runtime_dir == "/tmp/rt"
    assert arguments.log_file == "/tmp/s.log"
    assert arguments.idle_timeout_seconds == 3600.0
    assert arguments.reservation_inactivity_seconds == 1800.0
    assert arguments.tab_inactivity_seconds == 3600.0
    assert arguments.tab_gc_interval_seconds == 3600.0
    assert arguments.request_timeout_seconds == 90.0
    assert arguments.seed is None


def test_build_parser_accepts_overrides() -> None:
    arguments = build_parser().parse_args(
        [
            "--socket",
            "/tmp/server.sock",
            "--runtime-dir",
            "/tmp/rt",
            "--log-file",
            "/tmp/s.log",
            "--idle-timeout-seconds",
            "10",
            "--reservation-inactivity-seconds",
            "5",
            "--tab-inactivity-seconds",
            "20",
            "--tab-gc-interval-seconds",
            "2",
            "--request-timeout-seconds",
            "7.5",
            "--seed",
            "42",
        ]
    )
    assert arguments.idle_timeout_seconds == 10.0
    assert arguments.reservation_inactivity_seconds == 5.0
    assert arguments.tab_inactivity_seconds == 20.0
    assert arguments.tab_gc_interval_seconds == 2.0
    assert arguments.request_timeout_seconds == 7.5
    assert arguments.seed == 42


def test_configure_logging_writes_to_the_log_file(tmp_path: Path) -> None:
    log_file = tmp_path / "nested" / "server.log"
    root_logger = logging.getLogger()
    try:
        configure_logging(log_file)
        logging.getLogger("pi_invisible_playwright_browser.test_main").info("logging-check")
        for handler in root_logger.handlers:
            handler.flush()
        assert "logging-check" in log_file.read_text()
    finally:
        for handler in list(root_logger.handlers):
            handler.close()
        root_logger.handlers.clear()


def test_main_rejects_a_symlinked_runtime_directory(tmp_path: Path) -> None:
    real_directory = tmp_path / "real"
    real_directory.mkdir()
    linked_directory = tmp_path / "linked"
    linked_directory.symlink_to(real_directory)
    log_file = tmp_path / "logs" / "server.log"
    exit_code = main(
        [
            "--socket",
            str(linked_directory / "browser.sock"),
            "--runtime-dir",
            str(linked_directory),
            "--log-file",
            str(log_file),
        ]
    )
    assert exit_code == 1
    assert not log_file.exists()
