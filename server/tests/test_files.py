from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest

from pi_invisible_playwright_browser.files import (
    format_timestamp_utc,
    screenshot_absolute_path,
    screenshot_relative_path,
    slugify_screenshot_name,
    slugify_url,
)


def test_slugify_url_uses_scheme_host_port_and_path_only() -> None:
    assert slugify_url("https://example.com:8443/a/b?x=1#y") == "https-example-com-8443-a-b"


def test_slugify_url_drops_query_and_hash() -> None:
    assert slugify_url("https://example.com/search?q=1#top") == "https-example-com-search"
    assert slugify_url("https://example.com/search?q=2#bottom") == "https-example-com-search"


def test_slugify_url_handles_root_and_about_blank() -> None:
    assert slugify_url("https://example.com/") == "https-example-com"
    assert slugify_url("about:blank") == "about-blank"


def test_slugify_url_handles_empty_url_and_unicode() -> None:
    assert slugify_url("") == "page"
    assert slugify_url("https://example.com/caf\u00e9/na\u00efve") == "https-example-com-caf-na-ve"


def test_slugify_url_truncates_long_paths() -> None:
    slug = slugify_url("https://example.com/" + "a" * 500)
    assert len(slug) <= 80
    assert slug.startswith("https-example-com-a")


def test_slugify_url_ignores_userinfo_and_invalid_port() -> None:
    assert slugify_url("https://user:pass@example.com/x") == "https-example-com-x"
    assert slugify_url("https://example.com:notaport/x") == "https-example-com-x"


def test_format_timestamp_utc_converts_timezone() -> None:
    moment = datetime(2026, 12, 19, 13, 4, 5, 123456, tzinfo=timezone(timedelta(hours=2)))
    assert format_timestamp_utc(moment) == "20261219110405.123456"


def test_format_timestamp_utc_rejects_naive_datetime() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        format_timestamp_utc(datetime(2026, 12, 19, 13, 4, 5))


def test_screenshot_relative_path_groups_by_url_slug_and_named_timestamp() -> None:
    moment = datetime(2026, 12, 19, 1, 2, 3, 4000, tzinfo=UTC)
    relative = screenshot_relative_path(
        "https://example.com/path?q=1",
        moment,
        "Product Card 1",
    )
    assert relative == (
        Path("screenshots") / "https-example-com-path" / "product-card-1-20261219010203.004000.png"
    )


def test_screenshot_absolute_path_resolves_under_the_runtime_directory(tmp_path: Path) -> None:
    moment = datetime(2026, 12, 19, 1, 2, 3, 4000, tzinfo=UTC)
    absolute = screenshot_absolute_path(
        tmp_path,
        "https://example.com/path",
        moment,
        "item",
    )
    assert (
        absolute
        == (
            tmp_path / "screenshots" / "https-example-com-path" / "item-20261219010203.004000.png"
        ).resolve()
    )


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Product Card 1", "product-card-1"),
        ("  --Hello, World!--  ", "hello-world"),
        ("Caff\u00e8  \u00c8  Bello", "caff-bello"),
        ("A" * 50, "a" * 50),
        ("A" * 49 + "-B", "a" * 49),
        ("word " + "A" * 60, "word-" + "a" * 45),
        ("---!!!---", ""),
        ("", ""),
    ],
)
def test_slugify_screenshot_name(raw: str, expected: str) -> None:
    assert slugify_screenshot_name(raw) == expected


def test_screenshot_relative_path_rejects_names_without_slug_characters(tmp_path: Path) -> None:
    moment = datetime(2026, 12, 19, 1, 2, 3, 4000, tzinfo=UTC)
    with pytest.raises(ValueError, match="a-z0-9"):
        screenshot_relative_path("https://example.com/", moment, "!!!")

    with pytest.raises(ValueError, match="a-z0-9"):
        screenshot_absolute_path(tmp_path, "https://example.com/", moment, "!!!")


def test_slugify_screenshot_name_caps_at_50_chars_and_trims_dashes() -> None:
    slug = slugify_screenshot_name("a" * 49 + " bbbbbb")
    assert slug == "a" * 49
    assert len(slug) == 49
    assert not slug.endswith("-")
