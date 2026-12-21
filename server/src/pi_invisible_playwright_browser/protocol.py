from __future__ import annotations

import json
import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal, NoReturn

from .errors import ErrorCode, ServerError

WaitUntil = Literal["load", "domcontentloaded", "networkidle", "commit"]


@dataclass(frozen=True)
class ViewportSize:
    width: int
    height: int


def parse_wait_until(value: str) -> WaitUntil:
    if value == "load":
        return "load"
    if value == "domcontentloaded":
        return "domcontentloaded"
    if value == "networkidle":
        return "networkidle"
    if value == "commit":
        return "commit"
    raise ServerError(
        ErrorCode.INVALID_PARAMS,
        "parameter 'wait_until' must be one of: load, domcontentloaded, networkidle, commit",
    )


@dataclass(frozen=True)
class Request:
    request_id: str
    method: str
    params: dict[str, object]


def _reject_json_constant(name: str) -> NoReturn:
    raise ServerError(ErrorCode.INVALID_REQUEST, f"invalid JSON constant: {name}")


def parse_request(line: str) -> Request:
    try:
        raw: object = json.loads(line, parse_constant=_reject_json_constant)
    except (json.JSONDecodeError, ValueError, RecursionError) as exc:
        detail = exc.msg if isinstance(exc, json.JSONDecodeError) else str(exc)
        raise ServerError(
            ErrorCode.INVALID_REQUEST,
            f"request is not valid JSON: {detail}",
        ) from exc
    if not isinstance(raw, dict):
        raise ServerError(ErrorCode.INVALID_REQUEST, "request must be a JSON object")
    data: dict[str, object] = {}
    for key, value in raw.items():
        if not isinstance(key, str):
            raise ServerError(ErrorCode.INVALID_REQUEST, "request keys must be strings")
        data[key] = value
    request_id = data.get("id")
    if not isinstance(request_id, str) or not request_id:
        raise ServerError(ErrorCode.INVALID_REQUEST, "request id must be a non-empty string")
    method = data.get("method")
    if not isinstance(method, str) or not method:
        raise ServerError(ErrorCode.INVALID_REQUEST, "request method must be a non-empty string")
    params: dict[str, object] = {}
    raw_params = data.get("params")
    if raw_params is not None:
        if not isinstance(raw_params, dict):
            raise ServerError(ErrorCode.INVALID_REQUEST, "request params must be a JSON object")
        for param_name, param_value in raw_params.items():
            if not isinstance(param_name, str):
                raise ServerError(ErrorCode.INVALID_REQUEST, "request param names must be strings")
            params[param_name] = param_value
    return Request(request_id=request_id, method=method, params=params)


def encode_success(request_id: str, payload: object) -> str:
    return json.dumps({"id": request_id, "ok": True, "payload": payload}, ensure_ascii=True)


def encode_error(request_id: str, code: ErrorCode, message: str) -> str:
    payload = {"id": request_id, "ok": False, "error": {"code": str(code), "message": message}}
    return json.dumps(payload, ensure_ascii=True)


def reject_unknown_params(params: Mapping[str, object], allowed: frozenset[str]) -> None:
    unknown = sorted(set(params) - allowed)
    if unknown:
        raise ServerError(
            ErrorCode.INVALID_PARAMS,
            "unknown parameter(s): " + ", ".join(unknown),
        )


def require_string(params: Mapping[str, object], name: str) -> str:
    value = params.get(name)
    if not isinstance(value, str):
        raise ServerError(ErrorCode.INVALID_PARAMS, f"parameter {name!r} must be a string")
    return value


def optional_string(params: Mapping[str, object], name: str) -> str | None:
    if name not in params or params[name] is None:
        return None
    value = params[name]
    if not isinstance(value, str):
        raise ServerError(ErrorCode.INVALID_PARAMS, f"parameter {name!r} must be a string")
    return value


def optional_boolean(params: Mapping[str, object], name: str, default: bool) -> bool:
    if name not in params or params[name] is None:
        return default
    value = params[name]
    if not isinstance(value, bool):
        raise ServerError(ErrorCode.INVALID_PARAMS, f"parameter {name!r} must be a boolean")
    return value


def require_number(params: Mapping[str, object], name: str) -> float:
    value = params.get(name)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ServerError(ErrorCode.INVALID_PARAMS, f"parameter {name!r} must be a number")
    try:
        numeric = float(value)
    except OverflowError as exc:
        raise ServerError(
            ErrorCode.INVALID_PARAMS,
            f"parameter {name!r} must be a finite number",
        ) from exc
    if not math.isfinite(numeric):
        raise ServerError(
            ErrorCode.INVALID_PARAMS,
            f"parameter {name!r} must be a finite number",
        )
    return numeric


def optional_number(params: Mapping[str, object], name: str, default: float) -> float:
    if name not in params or params[name] is None:
        return default
    return require_number(params, name)


def _viewport_size_error(name: str) -> ServerError:
    return ServerError(
        ErrorCode.INVALID_PARAMS,
        f"parameter {name!r} must be a WxH string with positive integers (for example 1280x720)",
    )


def parse_viewport_size(value: str, name: str = "viewport_size") -> ViewportSize:
    width_text, separator, height_text = value.partition("x")
    if (
        separator != "x"
        or not width_text.isascii()
        or not height_text.isascii()
        or not width_text.isdigit()
        or not height_text.isdigit()
        or width_text.startswith("0")
        or height_text.startswith("0")
    ):
        raise _viewport_size_error(name)
    try:
        width = int(width_text)
        height = int(height_text)
    except ValueError as exc:
        raise _viewport_size_error(name) from exc
    return ViewportSize(width=width, height=height)


def require_viewport_size(params: Mapping[str, object], name: str) -> ViewportSize:
    return parse_viewport_size(require_string(params, name), name)


def optional_viewport_size(params: Mapping[str, object], name: str) -> ViewportSize | None:
    if name not in params or params[name] is None:
        return None
    return require_viewport_size(params, name)


def require_string_list(params: Mapping[str, object], name: str) -> list[str]:
    value = params.get(name)
    if not isinstance(value, list):
        raise ServerError(ErrorCode.INVALID_PARAMS, f"parameter {name!r} must be a list of strings")
    items: list[str] = []
    for item in value:
        if not isinstance(item, str):
            raise ServerError(
                ErrorCode.INVALID_PARAMS,
                f"parameter {name!r} must be a list of strings",
            )
        items.append(item)
    return items


def require_strokes(params: Mapping[str, object], name: str) -> list[list[tuple[float, float]]]:
    value = params.get(name)
    if not isinstance(value, list) or not value:
        raise ServerError(
            ErrorCode.INVALID_PARAMS,
            f"parameter {name!r} must contain at least one stroke",
        )
    strokes: list[list[tuple[float, float]]] = []
    for stroke_index, raw_stroke in enumerate(value):
        if not isinstance(raw_stroke, list) or len(raw_stroke) < 2:
            raise ServerError(
                ErrorCode.INVALID_PARAMS,
                f"stroke {stroke_index} must have at least 2 [x, y] waypoints",
            )
        stroke: list[tuple[float, float]] = []
        for point_index, raw_point in enumerate(raw_stroke):
            if not isinstance(raw_point, list) or len(raw_point) != 2:
                raise ServerError(
                    ErrorCode.INVALID_PARAMS,
                    f"stroke {stroke_index} waypoint {point_index} must be [x, y]",
                )
            coordinates: list[float] = []
            for coordinate in raw_point:
                if isinstance(coordinate, bool) or not isinstance(coordinate, (int, float)):
                    raise ServerError(
                        ErrorCode.INVALID_PARAMS,
                        f"stroke {stroke_index} waypoint {point_index} must be [x, y]",
                    )
                try:
                    numeric = float(coordinate)
                except OverflowError as exc:
                    raise ServerError(
                        ErrorCode.INVALID_PARAMS,
                        f"stroke {stroke_index} waypoint {point_index} must be a finite [x, y]",
                    ) from exc
                if not math.isfinite(numeric):
                    raise ServerError(
                        ErrorCode.INVALID_PARAMS,
                        f"stroke {stroke_index} waypoint {point_index} must be a finite [x, y]",
                    )
                coordinates.append(numeric)
            stroke.append((coordinates[0], coordinates[1]))
        strokes.append(stroke)
    return strokes
