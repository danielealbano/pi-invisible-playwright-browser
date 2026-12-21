from __future__ import annotations

import secrets
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum

from .errors import ErrorCode, ServerError

_RETIRED_RESERVATION_LIMIT = 1024


class ReservationRetireReason(StrEnum):
    EXPIRED = "expired"
    RELEASED = "released"
    CLOSED = "closed"


@dataclass
class TabState:
    tab_id: str
    last_activity: float
    reservation: str | None
    reservation_last_activity: float | None


@dataclass(frozen=True)
class RetiredReservation:
    tab_id: str
    reason: ReservationRetireReason


def default_tab_id_factory() -> str:
    return "tab_" + secrets.token_hex(6)


def format_inactivity_duration(seconds: float) -> str:
    minutes = seconds / 60.0
    if minutes >= 1.0 and abs(minutes - round(minutes)) < 1e-9:
        whole_minutes = int(round(minutes))
        unit = "minute" if whole_minutes == 1 else "minutes"
        return f"{whole_minutes} {unit}"
    unit = "second" if seconds == 1 else "seconds"
    return f"{seconds:g} {unit}"


def default_reservation_factory() -> str:
    return "res_" + secrets.token_urlsafe(24)


class TabRegistry:
    def __init__(
        self,
        *,
        clock: Callable[[], float],
        reservation_inactivity_seconds: float,
        tab_inactivity_seconds: float,
        tab_id_factory: Callable[[], str] = default_tab_id_factory,
        reservation_factory: Callable[[], str] = default_reservation_factory,
        retired_reservation_limit: int = _RETIRED_RESERVATION_LIMIT,
    ) -> None:
        self._clock = clock
        self._reservation_inactivity_seconds = reservation_inactivity_seconds
        self._tab_inactivity_seconds = tab_inactivity_seconds
        self._tab_id_factory = tab_id_factory
        self._reservation_factory = reservation_factory
        self._retired_reservation_limit = retired_reservation_limit
        self._tabs: dict[str, TabState] = {}
        self._retired_reservations: OrderedDict[str, RetiredReservation] = OrderedDict()

    def create_tab(self) -> tuple[TabState, str]:
        now = self._clock()
        tab_id = self._tab_id_factory()
        while tab_id in self._tabs:
            tab_id = self._tab_id_factory()
        reservation = self._reservation_factory()
        tab = TabState(
            tab_id=tab_id,
            last_activity=now,
            reservation=reservation,
            reservation_last_activity=now,
        )
        self._tabs[tab_id] = tab
        return tab, reservation

    def reserve(self, tab_id: str) -> str:
        self._expire_reservations()
        tab = self._tabs.get(tab_id)
        if tab is None:
            raise ServerError(ErrorCode.UNKNOWN_TAB, f"unknown tab: {tab_id}")
        if tab.reservation is not None:
            raise ServerError(
                ErrorCode.TAB_ALREADY_RESERVED,
                f"tab {tab_id} is already reserved; wait for the reservation to expire "
                "or pick another tab",
            )
        reservation = self._reservation_factory()
        now = self._clock()
        tab.reservation = reservation
        tab.reservation_last_activity = now
        tab.last_activity = now
        self._retired_reservations.pop(reservation, None)
        return reservation

    def authorize(self, reservation: str) -> TabState:
        self._expire_reservations()
        tab = self._find_by_reservation(reservation)
        now = self._clock()
        tab.last_activity = now
        tab.reservation_last_activity = now
        return tab

    def unreserve(self, reservation: str) -> TabState:
        tab = self.authorize(reservation)
        self._retire(tab, reservation, ReservationRetireReason.RELEASED)
        tab.reservation = None
        tab.reservation_last_activity = None
        return tab

    def close(self, reservation: str) -> TabState:
        tab = self.authorize(reservation)
        self._retire(tab, reservation, ReservationRetireReason.CLOSED)
        del self._tabs[tab.tab_id]
        return tab

    def remove(self, tab_id: str) -> None:
        tab = self._tabs.pop(tab_id, None)
        if tab is not None and tab.reservation is not None:
            self._retire(tab, tab.reservation, ReservationRetireReason.CLOSED)

    def get(self, tab_id: str) -> TabState | None:
        return self._tabs.get(tab_id)

    def list_tabs(self) -> list[TabState]:
        self._expire_reservations()
        return list(self._tabs.values())

    def idle_tabs(self) -> list[TabState]:
        self._expire_reservations()
        now = self._clock()
        return [
            tab
            for tab in self._tabs.values()
            if now - tab.last_activity >= self._tab_inactivity_seconds
        ]

    def _retire(self, tab: TabState, reservation: str, reason: ReservationRetireReason) -> None:
        self._retired_reservations[reservation] = RetiredReservation(
            tab_id=tab.tab_id,
            reason=reason,
        )
        self._retired_reservations.move_to_end(reservation)
        while len(self._retired_reservations) > self._retired_reservation_limit:
            self._retired_reservations.popitem(last=False)

    def _find_by_reservation(self, reservation: str) -> TabState:
        if not reservation:
            raise ServerError(ErrorCode.INVALID_RESERVATION, "reservation must not be empty")
        for tab in self._tabs.values():
            if tab.reservation == reservation:
                return tab
        retired = self._retired_reservations.get(reservation)
        if retired is not None:
            guidance = (
                f'call browser_list_tabs and browser_reserve_tab("{retired.tab_id}") '
                "if the tab still exists, otherwise open a new tab with browser_open_tab"
            )
            if retired.reason is ReservationRetireReason.EXPIRED:
                raise ServerError(
                    ErrorCode.RESERVATION_EXPIRED,
                    f"the reservation for tab {retired.tab_id} expired after "
                    f"{format_inactivity_duration(self._reservation_inactivity_seconds)} "
                    "without activity; " + guidance,
                )
            raise ServerError(
                ErrorCode.INVALID_RESERVATION,
                f"the reservation for tab {retired.tab_id} is no longer active "
                f"({retired.reason}); " + guidance,
            )
        raise ServerError(
            ErrorCode.INVALID_RESERVATION,
            "the reservation token is unknown; call browser_list_tabs and "
            "browser_reserve_tab if the tab exists, otherwise browser_open_tab",
        )

    def _expire_reservations(self) -> None:
        now = self._clock()
        for tab in self._tabs.values():
            if tab.reservation is None or tab.reservation_last_activity is None:
                continue
            if now - tab.reservation_last_activity >= self._reservation_inactivity_seconds:
                self._retire(tab, tab.reservation, ReservationRetireReason.EXPIRED)
                tab.reservation = None
                tab.reservation_last_activity = None
