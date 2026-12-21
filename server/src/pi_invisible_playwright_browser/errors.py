from __future__ import annotations

from enum import StrEnum


class ErrorCode(StrEnum):
    INVALID_REQUEST = "invalid_request"
    INVALID_PARAMS = "invalid_params"
    UNKNOWN_METHOD = "unknown_method"
    UNKNOWN_TAB = "unknown_tab"
    TAB_ALREADY_RESERVED = "tab_already_reserved"
    INVALID_RESERVATION = "invalid_reservation"
    RESERVATION_EXPIRED = "reservation_expired"
    FRAME_NOT_FOUND = "frame_not_found"
    BROWSER_FAILURE = "browser_failure"
    BROWSER_CLOSED = "browser_closed"
    TIMEOUT = "timeout"
    INTERNAL = "internal"


class ServerError(Exception):
    def __init__(self, code: ErrorCode, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def invalid_params(message: str) -> ServerError:
    return ServerError(ErrorCode.INVALID_PARAMS, message)
