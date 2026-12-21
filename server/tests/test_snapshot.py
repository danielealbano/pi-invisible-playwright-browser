import json

import pytest

from pi_invisible_playwright_browser.errors import ErrorCode, ServerError
from pi_invisible_playwright_browser.snapshot import (
    FrameSnapshotInput,
    SnapshotElement,
    SnapshotFrame,
    SnapshotPayload,
    attach_frame,
    format_snapshot,
    merge_snapshot_payloads,
    offset_element,
    parse_position,
    parse_snapshot_payload,
)


def test_parse_snapshot_payload_reads_all_fields() -> None:
    raw = {
        "title": "Example",
        "url": "https://example.com/",
        "unmeasurable": 2,
        "elements": [
            {
                "tag": "input",
                "type": "checkbox",
                "name": "agree",
                "id": "agree",
                "selector": "#agree",
                "aria-label": None,
                "label": "Agree",
                "placeholder": "type here",
                "text": "Agree",
                "checked": True,
                "at": [10.4, 20.6],
            },
            {
                "tag": "select",
                "value": "eu",
                "at": [0, 0],
            },
        ],
    }
    payload = parse_snapshot_payload(raw)
    assert payload.title == "Example"
    assert payload.url == "https://example.com/"
    assert payload.unmeasurable == 2
    assert len(payload.elements) == 2
    first = payload.elements[0]
    assert first.tag == "input"
    assert first.element_type == "checkbox"
    assert first.element_id == "agree"
    assert first.label == "Agree"
    assert first.placeholder == "type here"
    assert first.checked is True
    assert first.at == (10, 20)
    assert first.selector == "#agree"
    second = payload.elements[1]
    assert second.value == "eu"
    assert second.selector is None
    assert second.checked is None


def test_parse_snapshot_payload_defaults_unmeasurable_to_zero() -> None:
    payload = parse_snapshot_payload({"title": "", "url": "about:blank", "elements": []})
    assert payload.unmeasurable == 0
    assert payload.elements == ()


@pytest.mark.parametrize(
    "raw",
    [
        "nope",
        {"title": "x", "url": "y"},
        {"title": "x", "url": "y", "elements": "nope"},
        {"title": 1, "url": "y", "elements": []},
        {"title": "x", "url": 2, "elements": []},
        {"title": "x", "url": "y", "elements": [], "unmeasurable": True},
        {"title": "x", "url": "y", "elements": ["nope"]},
        {"title": "x", "url": "y", "elements": [{"tag": "a", "at": [1]}]},
        {"title": "x", "url": "y", "elements": [{"at": [1, 2]}]},
        {"title": "x", "url": "y", "elements": [{"tag": "a", "at": [1, 2], "checked": "yes"}]},
    ],
)
def test_parse_snapshot_payload_rejects_malformed_payloads(raw: object) -> None:
    with pytest.raises(ServerError) as excinfo:
        parse_snapshot_payload(raw)
    assert excinfo.value.code is ErrorCode.BROWSER_FAILURE


def test_offset_element_moves_coordinates() -> None:
    element = SnapshotElement(tag="button", at=(5, 6), text="Go")
    shifted = offset_element(element, 100, 200)
    assert shifted.at == (105, 206)
    assert shifted.tag == "button"
    assert offset_element(element, 0, 0) is element


def test_attach_frame_sets_chain() -> None:
    element = SnapshotElement(tag="a", at=(1, 1))
    framed = attach_frame(element, ("#outer", "iframe"))
    assert framed.frame == ("#outer", "iframe")


def test_format_snapshot_serializes_elements_frames_and_unmeasurable() -> None:
    element = SnapshotElement(
        tag="button",
        at=(10, 20),
        selector="#go",
        text="Go",
        frame=("#f",),
    )
    frames = [SnapshotFrame(frame=("#f",), url="https://example.com/frame")]
    encoded = format_snapshot(
        title="T",
        url="https://example.com/",
        elements=[element],
        frames=frames,
        unmeasurable=1,
    )
    payload = json.loads(encoded)
    assert payload["title"] == "T"
    assert payload["url"] == "https://example.com/"
    assert payload["unmeasurable"] == 1
    assert payload["frames"] == [{"frame": ["#f"], "url": "https://example.com/frame"}]
    assert payload["interactive_elements"][0] == {
        "tag": "button",
        "at": [10, 20],
        "selector": "#go",
        "text": "Go",
        "frame": ["#f"],
    }


def test_format_snapshot_omits_optional_sections() -> None:
    payload = json.loads(format_snapshot(title="", url="", elements=[]))
    assert payload == {"title": "", "url": "", "interactive_elements": []}


def test_parse_position_reads_integer_coordinates() -> None:
    assert parse_position([10, 20]) == (10, 20)
    assert parse_position([1.5, 2.5]) == (1, 2)


@pytest.mark.parametrize("raw", ["x", [], [1], [1, 2, 3], [True, 2], ["1", 2], [1, None]])
def test_parse_position_rejects_invalid_values(raw: object) -> None:
    with pytest.raises(ServerError) as excinfo:
        parse_position(raw)
    assert excinfo.value.code is ErrorCode.BROWSER_FAILURE


def test_format_snapshot_marks_unreadable_frames() -> None:
    frames = [SnapshotFrame(frame=("#f",), url="https://example.com/f", unreadable=True)]
    payload = json.loads(format_snapshot(title="T", url="U", elements=[], frames=frames))
    expected_frame = {"frame": ["#f"], "url": "https://example.com/f", "unreadable": True}
    assert payload["frames"] == [expected_frame]


def test_format_snapshot_omits_unknown_frame_paths() -> None:
    frames = [SnapshotFrame(frame=None, url="https://example.com/f", unreadable=True)]
    payload = json.loads(format_snapshot(title="T", url="U", elements=[], frames=frames))
    assert payload["frames"] == [{"url": "https://example.com/f", "unreadable": True}]


@pytest.mark.parametrize("coordinate", [float("nan"), float("inf"), float("-inf")])
def test_parse_position_rejects_non_finite_coordinates(coordinate: float) -> None:
    with pytest.raises(ServerError) as excinfo:
        parse_position([coordinate, 1])
    assert excinfo.value.code is ErrorCode.BROWSER_FAILURE


@pytest.mark.parametrize("coordinate", [float("nan"), float("inf"), float("-inf")])
def test_parse_snapshot_payload_rejects_non_finite_coordinates(coordinate: float) -> None:
    raw = {
        "title": "T",
        "url": "U",
        "elements": [{"tag": "button", "at": [coordinate, 1]}],
    }
    with pytest.raises(ServerError) as excinfo:
        parse_snapshot_payload(raw)
    assert excinfo.value.code is ErrorCode.BROWSER_FAILURE


def test_merge_snapshot_payloads_aggregates_frames_offsets_and_unmeasurable() -> None:
    main_payload = SnapshotPayload(
        title="Main",
        url="https://example.com/",
        elements=(SnapshotElement(tag="a", at=(1, 1), selector="#a"),),
        unmeasurable=1,
    )
    frame_payload = SnapshotPayload(
        title="Frame",
        url="https://example.com/f",
        elements=(SnapshotElement(tag="button", at=(10, 20), selector="#b"),),
        unmeasurable=2,
    )
    merged = json.loads(
        merge_snapshot_payloads(
            main_payload,
            [
                FrameSnapshotInput(
                    url="https://example.com/f",
                    chain=("#f",),
                    payload=frame_payload,
                    offset=(100, 200),
                ),
                FrameSnapshotInput(
                    url="https://example.com/g",
                    chain=("#g",),
                    payload=None,
                    offset=(5, 5),
                ),
                FrameSnapshotInput(
                    url="https://example.com/h",
                    chain=None,
                    payload=None,
                    offset=(0, 0),
                ),
            ],
        )
    )
    assert merged["unmeasurable"] == 3
    assert merged["interactive_elements"] == [
        {"tag": "a", "at": [1, 1], "selector": "#a"},
        {"tag": "button", "at": [110, 220], "selector": "#b", "frame": ["#f"]},
    ]
    assert merged["frames"] == [
        {"frame": ["#f"], "url": "https://example.com/f"},
        {"frame": ["#g"], "url": "https://example.com/g", "unreadable": True},
        {"url": "https://example.com/h", "unreadable": True},
    ]
