from __future__ import annotations

from .errors import ErrorCode, ServerError

MAX_FRAME_DEPTH = 8


def parse_frame_chain(raw: object) -> tuple[str, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list):
        raise ServerError(
            ErrorCode.INVALID_PARAMS,
            "parameter 'frame' must be a list of iframe selectors, outermost first",
        )
    if len(raw) > MAX_FRAME_DEPTH:
        raise ServerError(
            ErrorCode.INVALID_PARAMS,
            f"frame is nested {len(raw)} deep; at most {MAX_FRAME_DEPTH} is supported",
        )
    chain: list[str] = []
    for part in raw:
        if not isinstance(part, str) or not part.strip():
            raise ServerError(
                ErrorCode.INVALID_PARAMS,
                "each frame selector must be a non-empty string",
            )
        chain.append(part)
    return tuple(chain)
