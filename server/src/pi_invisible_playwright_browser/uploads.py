from __future__ import annotations

from pathlib import Path

from .errors import ErrorCode, ServerError


def validate_upload_paths(paths: list[str]) -> list[Path]:
    if not paths:
        raise ServerError(ErrorCode.INVALID_PARAMS, "paths must contain at least one file path")
    resolved: list[Path] = []
    for raw in paths:
        if not raw:
            raise ServerError(ErrorCode.INVALID_PARAMS, "upload path must not be empty")
        candidate = Path(raw)
        if not candidate.is_absolute():
            raise ServerError(
                ErrorCode.INVALID_PARAMS,
                f"upload path must be absolute: {raw}",
            )
        if not candidate.exists():
            raise ServerError(
                ErrorCode.INVALID_PARAMS,
                f"upload file does not exist: {raw}",
            )
        if not candidate.is_file():
            raise ServerError(
                ErrorCode.INVALID_PARAMS,
                f"upload path is not a regular file: {raw}",
            )
        resolved.append(candidate)
    return resolved
