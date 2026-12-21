from __future__ import annotations

import pytest
from invisible_core._exit import Exit
from invisible_core._geo import SessionGeo, session_geo_of


def install_hermetic_geo(monkeypatch: pytest.MonkeyPatch) -> None:
    import invisible_playwright.async_api as async_api

    geo: SessionGeo = session_geo_of(
        Exit(seen="203.0.113.10", v4="203.0.113.10", v6=None, udp=None, seen_error=None),
        "UTC",
        None,
        "en-US",
    )

    def fixed_geo(*arguments: object, **keywords: object) -> SessionGeo:
        return geo

    monkeypatch.setattr(async_api, "prepare_session_geo", fixed_geo)
