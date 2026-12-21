from dataclasses import dataclass

import pytest

from pi_invisible_playwright_browser.errors import ErrorCode, ServerError
from pi_invisible_playwright_browser.tabs import (
    ReservationRetireReason,
    TabRegistry,
    format_inactivity_duration,
)


@dataclass
class FakeClock:
    now: float = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class CountingFactory:
    def __init__(self, prefix: str) -> None:
        self.prefix = prefix
        self.counter = 0

    def __call__(self) -> str:
        self.counter += 1
        return f"{self.prefix}{self.counter}"


def make_registry(
    clock: FakeClock,
    *,
    reservation_inactivity_seconds: float = 1800.0,
    tab_inactivity_seconds: float = 3600.0,
    retired_reservation_limit: int = 1024,
) -> TabRegistry:
    return TabRegistry(
        clock=clock,
        reservation_inactivity_seconds=reservation_inactivity_seconds,
        tab_inactivity_seconds=tab_inactivity_seconds,
        tab_id_factory=CountingFactory("tab_"),
        reservation_factory=CountingFactory("res_"),
        retired_reservation_limit=retired_reservation_limit,
    )


def test_create_tab_returns_tab_and_active_reservation() -> None:
    clock = FakeClock()
    registry = make_registry(clock)
    tab, reservation = registry.create_tab()
    assert tab.tab_id == "tab_1"
    assert reservation == "res_1"
    assert tab.reservation == reservation
    listed = registry.list_tabs()
    assert [entry.tab_id for entry in listed] == ["tab_1"]
    assert listed[0].reservation == "res_1"


def test_authorize_refreshes_sliding_reservation_and_tab_activity() -> None:
    clock = FakeClock()
    registry = make_registry(clock)
    _, reservation = registry.create_tab()
    clock.advance(1700.0)
    registry.authorize(reservation)
    clock.advance(1700.0)
    registry.authorize(reservation)
    clock.advance(1799.0)
    tab = registry.authorize(reservation)
    assert tab.tab_id == "tab_1"


def test_reservation_expires_after_thirty_minutes_of_inactivity_and_leaves_tab_open() -> None:
    clock = FakeClock()
    registry = make_registry(clock)
    tab, reservation = registry.create_tab()
    clock.advance(1800.0)
    with pytest.raises(ServerError) as excinfo:
        registry.authorize(reservation)
    assert excinfo.value.code is ErrorCode.RESERVATION_EXPIRED
    assert tab.tab_id in excinfo.value.message
    listed = registry.list_tabs()
    assert len(listed) == 1
    assert listed[0].tab_id == tab.tab_id
    assert listed[0].reservation is None


def test_expired_tab_can_be_reserved_again() -> None:
    clock = FakeClock()
    registry = make_registry(clock)
    tab, first = registry.create_tab()
    clock.advance(1800.0)
    with pytest.raises(ServerError):
        registry.authorize(first)
    second = registry.reserve(tab.tab_id)
    assert second != first
    assert registry.authorize(second).tab_id == tab.tab_id


def test_reserve_fails_when_tab_unknown_or_already_reserved() -> None:
    clock = FakeClock()
    registry = make_registry(clock)
    tab, reservation = registry.create_tab()
    with pytest.raises(ServerError) as excinfo:
        registry.reserve("tab_missing")
    assert excinfo.value.code is ErrorCode.UNKNOWN_TAB
    with pytest.raises(ServerError) as excinfo:
        registry.reserve(tab.tab_id)
    assert excinfo.value.code is ErrorCode.TAB_ALREADY_RESERVED
    registry.unreserve(reservation)
    again = registry.reserve(tab.tab_id)
    assert registry.authorize(again).tab_id == tab.tab_id


def test_unreserve_frees_tab_without_closing_it() -> None:
    clock = FakeClock()
    registry = make_registry(clock)
    tab, reservation = registry.create_tab()
    registry.unreserve(reservation)
    listed = registry.list_tabs()
    assert [entry.tab_id for entry in listed] == [tab.tab_id]
    assert listed[0].reservation is None
    with pytest.raises(ServerError) as excinfo:
        registry.authorize(reservation)
    assert excinfo.value.code is ErrorCode.INVALID_RESERVATION
    assert "(released)" in excinfo.value.message


def test_close_requires_valid_reservation_and_removes_tab() -> None:
    clock = FakeClock()
    registry = make_registry(clock)
    tab, reservation = registry.create_tab()
    with pytest.raises(ServerError) as excinfo:
        registry.close("res_unknown")
    assert excinfo.value.code is ErrorCode.INVALID_RESERVATION
    registry.close(reservation)
    assert registry.list_tabs() == []
    assert registry.get(tab.tab_id) is None
    with pytest.raises(ServerError) as excinfo:
        registry.authorize(reservation)
    assert excinfo.value.code is ErrorCode.INVALID_RESERVATION
    assert "(closed)" in excinfo.value.message


def test_close_fails_with_expired_token() -> None:
    clock = FakeClock()
    registry = make_registry(clock)
    tab, reservation = registry.create_tab()
    clock.advance(1800.0)
    with pytest.raises(ServerError) as excinfo:
        registry.close(reservation)
    assert excinfo.value.code is ErrorCode.RESERVATION_EXPIRED
    assert tab.tab_id in excinfo.value.message
    assert registry.list_tabs()[0].tab_id == tab.tab_id


def test_unknown_or_empty_reservation_is_rejected() -> None:
    clock = FakeClock()
    registry = make_registry(clock)
    registry.create_tab()
    for token in ("", "res_missing"):
        with pytest.raises(ServerError) as excinfo:
            registry.authorize(token)
        assert excinfo.value.code is ErrorCode.INVALID_RESERVATION


def test_idle_tabs_are_those_without_actions_for_an_hour() -> None:
    clock = FakeClock()
    registry = make_registry(clock)
    first, first_reservation = registry.create_tab()
    registry.unreserve(first_reservation)
    clock.advance(3600.0)
    second, _ = registry.create_tab()
    idle = registry.idle_tabs()
    assert [tab.tab_id for tab in idle] == [first.tab_id]
    assert second.tab_id not in [tab.tab_id for tab in idle]
    assert idle[0].last_activity <= clock.now - 3600.0


def test_authorized_tab_is_not_idle() -> None:
    clock = FakeClock()
    registry = make_registry(clock)
    tab, reservation = registry.create_tab()
    clock.advance(1700.0)
    registry.authorize(reservation)
    clock.advance(900.0)
    assert registry.idle_tabs() == []
    assert tab.tab_id == registry.list_tabs()[0].tab_id


def test_remove_retires_an_active_reservation() -> None:
    clock = FakeClock()
    registry = make_registry(clock)
    tab, reservation = registry.create_tab()
    registry.remove(tab.tab_id)
    with pytest.raises(ServerError) as excinfo:
        registry.authorize(reservation)
    assert excinfo.value.code is ErrorCode.INVALID_RESERVATION
    assert "(closed)" in excinfo.value.message


def test_idle_tabs_expires_stale_reservations_before_listing() -> None:
    clock = FakeClock()
    registry = make_registry(clock, tab_inactivity_seconds=100.0)
    tab, reservation = registry.create_tab()
    clock.advance(1800.0)
    idle = registry.idle_tabs()
    assert [entry.tab_id for entry in idle] == [tab.tab_id]
    with pytest.raises(ServerError) as excinfo:
        registry.authorize(reservation)
    assert excinfo.value.code is ErrorCode.RESERVATION_EXPIRED


def test_retired_reason_enum_values() -> None:
    assert [reason.value for reason in ReservationRetireReason] == ["expired", "released", "closed"]


def test_retired_reservations_are_bounded() -> None:
    clock = FakeClock()
    registry = make_registry(clock, retired_reservation_limit=2)
    tab, first = registry.create_tab()
    registry.unreserve(first)
    second = registry.reserve(tab.tab_id)
    registry.unreserve(second)
    third = registry.reserve(tab.tab_id)
    registry.unreserve(third)
    with pytest.raises(ServerError) as excinfo:
        registry.authorize(first)
    assert excinfo.value.code is ErrorCode.INVALID_RESERVATION
    assert "is unknown" in excinfo.value.message
    for retired_token in (second, third):
        with pytest.raises(ServerError) as excinfo:
            registry.authorize(retired_token)
        assert "(released)" in excinfo.value.message


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [
        (1800.0, "30 minutes"),
        (60.0, "1 minute"),
        (90.0, "90 seconds"),
        (1.0, "1 second"),
        (0.5, "0.5 seconds"),
    ],
)
def test_format_inactivity_duration(seconds: float, expected: str) -> None:
    assert format_inactivity_duration(seconds) == expected


def test_expired_message_uses_the_configured_inactivity_duration() -> None:
    clock = FakeClock()
    registry = make_registry(clock, reservation_inactivity_seconds=45.0)
    _, reservation = registry.create_tab()
    clock.advance(45.0)
    with pytest.raises(ServerError) as excinfo:
        registry.authorize(reservation)
    assert "45 seconds" in excinfo.value.message
