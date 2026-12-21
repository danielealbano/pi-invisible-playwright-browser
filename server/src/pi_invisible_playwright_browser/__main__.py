from __future__ import annotations

import argparse
import asyncio
import logging
import logging.handlers
from pathlib import Path

from .browser import BrowserSession, BrowserSessionConfig
from .server import (
    ServerConfig,
    ensure_private_socket_directory,
    ensure_runtime_directory,
    serve,
)

DEFAULT_IDLE_TIMEOUT_SECONDS = 3600.0
DEFAULT_RESERVATION_INACTIVITY_SECONDS = 1800.0
DEFAULT_TAB_INACTIVITY_SECONDS = 3600.0
DEFAULT_TAB_GC_INTERVAL_SECONDS = 3600.0
DEFAULT_REQUEST_TIMEOUT_SECONDS = 90.0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="pi-invisible-playwright-browser-server")
    parser.add_argument("--socket", required=True)
    parser.add_argument("--runtime-dir", required=True)
    parser.add_argument("--log-file", required=True)
    parser.add_argument(
        "--idle-timeout-seconds",
        type=float,
        default=DEFAULT_IDLE_TIMEOUT_SECONDS,
    )
    parser.add_argument(
        "--reservation-inactivity-seconds",
        type=float,
        default=DEFAULT_RESERVATION_INACTIVITY_SECONDS,
    )
    parser.add_argument(
        "--tab-inactivity-seconds",
        type=float,
        default=DEFAULT_TAB_INACTIVITY_SECONDS,
    )
    parser.add_argument(
        "--tab-gc-interval-seconds",
        type=float,
        default=DEFAULT_TAB_GC_INTERVAL_SECONDS,
    )
    parser.add_argument(
        "--request-timeout-seconds",
        type=float,
        default=DEFAULT_REQUEST_TIMEOUT_SECONDS,
    )
    parser.add_argument("--seed", type=int, default=None)
    return parser


def configure_logging(log_file: Path) -> None:
    log_file.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[
            logging.handlers.RotatingFileHandler(
                log_file,
                maxBytes=1_048_576,
                backupCount=3,
                encoding="utf-8",
            )
        ],
        force=True,
    )


def main(argv: list[str] | None = None) -> int:
    arguments = build_parser().parse_args(argv)
    runtime_dir = Path(arguments.runtime_dir).expanduser().absolute()
    socket_path = Path(arguments.socket).expanduser().absolute()
    log_file = Path(arguments.log_file).expanduser().absolute()
    try:
        ensure_runtime_directory(runtime_dir)
        if socket_path.parent != runtime_dir:
            ensure_private_socket_directory(socket_path.parent)
        configure_logging(log_file)
    except Exception:
        logging.getLogger(__name__).exception("server failed")
        return 1
    server_config = ServerConfig(
        socket_path=socket_path,
        runtime_dir=runtime_dir,
        idle_timeout_seconds=float(arguments.idle_timeout_seconds),
        tab_gc_interval_seconds=float(arguments.tab_gc_interval_seconds),
        request_timeout_seconds=float(arguments.request_timeout_seconds),
    )
    session_config = BrowserSessionConfig(
        runtime_dir=runtime_dir,
        reservation_inactivity_seconds=float(arguments.reservation_inactivity_seconds),
        tab_inactivity_seconds=float(arguments.tab_inactivity_seconds),
        seed=int(arguments.seed) if arguments.seed is not None else None,
    )
    service = BrowserSession(session_config)
    try:
        asyncio.run(serve(server_config, service))
    except Exception:
        logging.getLogger(__name__).exception("server failed")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
