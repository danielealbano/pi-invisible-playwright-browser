import pytest

from pi_invisible_playwright_browser.errors import ErrorCode, ServerError
from pi_invisible_playwright_browser.frames import MAX_FRAME_DEPTH, parse_frame_chain


def test_parse_frame_chain_none_and_empty_mean_top_level() -> None:
    assert parse_frame_chain(None) == ()
    assert parse_frame_chain([]) == ()


def test_parse_frame_chain_keeps_order() -> None:
    assert parse_frame_chain(["#outer", "iframe[name='inner']"]) == (
        "#outer",
        "iframe[name='inner']",
    )


@pytest.mark.parametrize("raw", ["#frame", 12, {"a": 1}, ["ok", ""], [1]])
def test_parse_frame_chain_rejects_invalid_values(raw: object) -> None:
    with pytest.raises(ServerError) as excinfo:
        parse_frame_chain(raw)
    assert excinfo.value.code is ErrorCode.INVALID_PARAMS


def test_parse_frame_chain_rejects_too_deep_chains() -> None:
    with pytest.raises(ServerError) as excinfo:
        parse_frame_chain(["iframe"] * (MAX_FRAME_DEPTH + 1))
    assert excinfo.value.code is ErrorCode.INVALID_PARAMS
