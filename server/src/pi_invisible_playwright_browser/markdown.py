from __future__ import annotations

from bs4 import BeautifulSoup
from markdownify import markdownify

_REMOVED_TAGS = ("script", "style", "noscript", "template")


def html_to_markdown(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup.find_all(_REMOVED_TAGS):
        tag.decompose()
    converted: str = markdownify(str(soup), heading_style="ATX")
    return converted.strip()
