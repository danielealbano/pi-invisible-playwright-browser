from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

_NON_ALNUM = re.compile(r"[^a-z0-9]+")
_SLUG_MAX_LENGTH = 80
_FALLBACK_SLUG = "page"
_SCREENSHOT_NAME_MAX_LENGTH = 50


def slugify_url(url: str) -> str:
    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower()
    try:
        port = str(parts.port or "")
    except ValueError:
        port = ""
    raw = " ".join(part for part in (scheme, host, port, parts.path) if part)
    slug = _NON_ALNUM.sub("-", raw.lower()).strip("-")
    return slug[:_SLUG_MAX_LENGTH].rstrip("-") or _FALLBACK_SLUG


def slugify_screenshot_name(name: str) -> str:
    replaced = _NON_ALNUM.sub("-", name.lower())
    trimmed = replaced.strip("-")
    capped = trimmed[:_SCREENSHOT_NAME_MAX_LENGTH]
    return capped.strip("-")


def format_timestamp_utc(moment: datetime) -> str:
    if moment.tzinfo is None:
        raise ValueError("timestamp must be timezone-aware")
    utc_moment = moment.astimezone(UTC)
    return f"{utc_moment:%Y%m%d%H%M%S}.{utc_moment.microsecond:06d}"


def screenshot_relative_path(page_url: str, moment: datetime, screenshot_name: str) -> Path:
    name_slug = slugify_screenshot_name(screenshot_name)
    if not name_slug:
        raise ValueError("screenshot name must contain at least one a-z0-9 character")
    file_name = f"{name_slug}-{format_timestamp_utc(moment)}.png"
    return Path("screenshots") / slugify_url(page_url) / file_name


def screenshot_absolute_path(
    runtime_dir: Path,
    page_url: str,
    moment: datetime,
    screenshot_name: str,
) -> Path:
    return (runtime_dir / screenshot_relative_path(page_url, moment, screenshot_name)).resolve()
