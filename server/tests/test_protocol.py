import json

import pytest

from pi_invisible_playwright_browser.errors import ErrorCode, ServerError
from pi_invisible_playwright_browser.protocol import (
    ViewportSize,
    encode_error,
    encode_success,
    optional_boolean,
    optional_number,
    optional_string,
    optional_viewport_size,
    parse_request,
    parse_viewport_size,
    parse_wait_until,
    reject_unknown_params,
    require_number,
    require_string,
    require_string_list,
    require_strokes,
    require_viewport_size,
)


def test_parse_request_reads_id_method_and_params() -> None:
    request = parse_request('{"id":"1","method":"list_tabs","params":{"a":1}}')
    assert request.request_id == "1"
    assert request.method == "list_tabs"
    assert request.params == {"a": 1}


def test_parse_request_defaults_missing_params_to_empty() -> None:
    request = parse_request('{"id":"1","method":"list_tabs"}')
    assert request.params == {}


@pytest.mark.parametrize(
    "line",
    [
        "not json",
        "[]",
        '{"method":"list_tabs"}',
        '{"id":"1"}',
        '{"id":1,"method":"list_tabs"}',
        '{"id":"1","method":"list_tabs","params":[]}',
        '{"id":1,"method":2,"params":{"a":1}}',
        '{"id":"1","method":"list_tabs","params":"x"}',
    ],
)
def test_parse_request_rejects_malformed_requests(line: str) -> None:
    with pytest.raises(ServerError) as excinfo:
        parse_request(line)
    assert excinfo.value.code is ErrorCode.INVALID_REQUEST


def test_encode_success_and_error_are_json_lines() -> None:
    assert json.loads(encode_success("1", {"ok": 1})) == {
        "id": "1",
        "ok": True,
        "payload": {"ok": 1},
    }
    assert json.loads(encode_error("1", ErrorCode.UNKNOWN_TAB, "nope")) == {
        "id": "1",
        "ok": False,
        "error": {"code": "unknown_tab", "message": "nope"},
    }


def test_reject_unknown_params_only_rejects_unknown() -> None:
    reject_unknown_params({"a": 1}, frozenset({"a", "b"}))
    with pytest.raises(ServerError) as excinfo:
        reject_unknown_params({"a": 1, "c": 2}, frozenset({"a"}))
    assert excinfo.value.code is ErrorCode.INVALID_PARAMS
    assert "c" in excinfo.value.message


def test_require_and_optional_scalar_readers() -> None:
    assert require_string({"s": "x"}, "s") == "x"
    assert optional_string({"s": "x"}, "s") == "x"
    assert optional_string({"s": None}, "s") is None
    assert optional_string({}, "s") is None
    assert optional_boolean({}, "b", True) is True
    assert optional_boolean({"b": False}, "b", True) is False
    assert require_number({"n": 2}, "n") == 2.0
    assert require_number({"n": 2.5}, "n") == 2.5
    assert optional_number({}, "n", 0.0) == 0.0
    assert optional_number({"n": 3}, "n", 0.0) == 3.0


@pytest.mark.parametrize(
    ("params", "name"),
    [
        ({"s": 1}, "s"),
        ({}, "s"),
    ],
)
def test_require_string_rejects_wrong_types(params: dict[str, object], name: str) -> None:
    with pytest.raises(ServerError) as excinfo:
        require_string(params, name)
    assert excinfo.value.code is ErrorCode.INVALID_PARAMS


@pytest.mark.parametrize(
    ("params", "name"),
    [
        ({"s": 1}, "s"),
        ({"b": "true"}, "b"),
    ],
)
def test_optional_readers_reject_wrong_types(params: dict[str, object], name: str) -> None:
    with pytest.raises(ServerError) as excinfo:
        if name == "s":
            optional_string(params, name)
        else:
            optional_boolean(params, name, True)
    assert excinfo.value.code is ErrorCode.INVALID_PARAMS


@pytest.mark.parametrize(
    "params",
    [
        {"n": "2"},
        {"n": True},
        {},
    ],
)
def test_require_number_rejects_wrong_types(params: dict[str, object]) -> None:
    with pytest.raises(ServerError) as excinfo:
        require_number(params, "n")
    assert excinfo.value.code is ErrorCode.INVALID_PARAMS


@pytest.mark.parametrize(
    "params",
    [
        {"l": "x"},
        {"l": [1]},
        {},
    ],
)
def test_require_string_list_rejects_wrong_types(params: dict[str, object]) -> None:
    with pytest.raises(ServerError) as excinfo:
        require_string_list(params, "l")
    assert excinfo.value.code is ErrorCode.INVALID_PARAMS


def test_require_string_list_reads_strings() -> None:
    assert require_string_list({"l": ["a", "b"]}, "l") == ["a", "b"]


def test_require_strokes_parses_waypoints() -> None:
    strokes = require_strokes({"strokes": [[[1, 2], [3, 4.5]], [[0, 0], [1, 1]]]}, "strokes")
    assert strokes == [[(1.0, 2.0), (3.0, 4.5)], [(0.0, 0.0), (1.0, 1.0)]]


@pytest.mark.parametrize(
    "raw",
    [
        "x",
        [],
        [[1, 2]],
        [[[1, 2]], [[3, 4], [5, 6]]],
        [[[1, 2], [3]]],
        [[[1, 2], [True, 4]]],
        [[[1, 2], ["3", 4]]],
    ],
)
def test_require_strokes_rejects_invalid_shapes(raw: object) -> None:
    with pytest.raises(ServerError) as excinfo:
        require_strokes({"strokes": raw}, "strokes")
    assert excinfo.value.code is ErrorCode.INVALID_PARAMS


@pytest.mark.parametrize("wait_until", ["load", "domcontentloaded", "networkidle", "commit"])
def test_parse_wait_until_accepts_all_documented_values(wait_until: str) -> None:
    assert parse_wait_until(wait_until) == wait_until


@pytest.mark.parametrize("raw", ["", "soon", "DOMCONTENTLOADED", "network"])
def test_parse_wait_until_rejects_unknown_values(raw: str) -> None:
    with pytest.raises(ServerError) as excinfo:
        parse_wait_until(raw)
    assert excinfo.value.code is ErrorCode.INVALID_PARAMS


def test_encode_success_and_error_escape_lone_surrogates() -> None:
    surrogate_text = "<html>\ud800</html>"
    success_line = encode_success("1", {"content": surrogate_text})
    error_line = encode_error("1", ErrorCode.BROWSER_FAILURE, surrogate_text)
    for line in (success_line, error_line):
        line.encode("utf-8")
    assert json.loads(success_line)["payload"]["content"] == surrogate_text
    assert json.loads(error_line)["error"]["message"] == surrogate_text


def test_parse_request_rejects_nan_and_infinity_constants() -> None:
    for constant in ("NaN", "Infinity", "-Infinity"):
        line = f'{{"id":"1","method":"list_tabs","params":{{"n":{constant}}}}}'
        with pytest.raises(ServerError) as excinfo:
            parse_request(line)
        assert excinfo.value.code is ErrorCode.INVALID_REQUEST
        assert "invalid JSON constant" in excinfo.value.message


def test_require_number_rejects_non_finite_values() -> None:
    for number in (float("inf"), float("-inf"), float("nan")):
        with pytest.raises(ServerError) as excinfo:
            require_number({"n": number}, "n")
        assert excinfo.value.code is ErrorCode.INVALID_PARAMS
        assert "finite" in excinfo.value.message


def test_require_strokes_rejects_non_finite_coordinates() -> None:
    for coordinate in (float("inf"), float("-inf"), float("nan")):
        with pytest.raises(ServerError) as excinfo:
            require_strokes({"strokes": [[[coordinate, 2], [3, 4]]]}, "strokes")
        assert excinfo.value.code is ErrorCode.INVALID_PARAMS
        assert "finite" in excinfo.value.message


def test_require_number_rejects_huge_integers() -> None:
    with pytest.raises(ServerError) as excinfo:
        require_number({"n": 10**400}, "n")
    assert excinfo.value.code is ErrorCode.INVALID_PARAMS
    assert "finite" in excinfo.value.message


def test_require_strokes_rejects_huge_integers() -> None:
    with pytest.raises(ServerError) as excinfo:
        require_strokes({"strokes": [[[10**400, 2], [3, 4]]]}, "strokes")
    assert excinfo.value.code is ErrorCode.INVALID_PARAMS


def test_parse_request_rejects_extremely_large_integers() -> None:
    line = f'{{"id":"1","method":"click_at","params":{{"x":{"9" * 5000},"y":1}}}}'
    with pytest.raises(ServerError) as excinfo:
        parse_request(line)
    assert excinfo.value.code is ErrorCode.INVALID_REQUEST


def test_parse_request_rejects_deeply_nested_json() -> None:
    line = '{"id":"1","method":"list_tabs","params":' + "[" * 5000 + "]" * 5000 + "}"
    with pytest.raises(ServerError) as excinfo:
        parse_request(line)
    assert excinfo.value.code is ErrorCode.INVALID_REQUEST


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1x1", ViewportSize(width=1, height=1)),
        ("1280x720", ViewportSize(width=1280, height=720)),
        ("3840x2160", ViewportSize(width=3840, height=2160)),
    ],
)
def test_parse_viewport_size_accepts_positive_wxh(raw: str, expected: ViewportSize) -> None:
    assert parse_viewport_size(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "0x600",
        "800x0",
        "800",
        "x600",
        "800x",
        "800x600x1",
        "800X600",
        " 800x600",
        "800x600 ",
        "800 x 600",
        "-800x600",
        "800.0x600",
        "0800x600",
        "800x0600",
        "\u0668\u0660\u0660x600",
        "1" * 5000 + "x600",
    ],
)
def test_parse_viewport_size_rejects_malformed_sizes(raw: str) -> None:
    with pytest.raises(ServerError) as excinfo:
        parse_viewport_size(raw, "viewport_size")
    assert excinfo.value.code is ErrorCode.INVALID_PARAMS
    assert "viewport_size" in excinfo.value.message
    assert "WxH" in excinfo.value.message


def test_require_and_optional_viewport_size_readers() -> None:
    expected = ViewportSize(width=800, height=600)
    assert require_viewport_size({"s": "800x600"}, "s") == expected
    assert optional_viewport_size({"s": "800x600"}, "s") == expected
    assert optional_viewport_size({"s": None}, "s") is None
    assert optional_viewport_size({}, "s") is None


@pytest.mark.parametrize(
    "params",
    [
        {},
        {"s": None},
        {"s": 800},
        {"s": ["800x600"]},
        {"s": "0x600"},
    ],
)
def test_require_viewport_size_rejects_missing_or_invalid_values(params: dict[str, object]) -> None:
    with pytest.raises(ServerError) as excinfo:
        require_viewport_size(params, "s")
    assert excinfo.value.code is ErrorCode.INVALID_PARAMS
    assert "s" in excinfo.value.message


@pytest.mark.parametrize("value", [800, True, ["800x600"], {"width": 800}])
def test_optional_viewport_size_rejects_wrong_types(value: object) -> None:
    with pytest.raises(ServerError) as excinfo:
        optional_viewport_size({"s": value}, "s")
    assert excinfo.value.code is ErrorCode.INVALID_PARAMS
