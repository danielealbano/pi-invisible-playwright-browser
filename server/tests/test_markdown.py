from pi_invisible_playwright_browser.markdown import html_to_markdown


def test_html_to_markdown_keeps_structure_and_links() -> None:
    html = (
        "<html><body><h1>Title</h1><p>Read <a href='https://example.com'>this</a></p>"
        "<ul><li>one</li><li>two</li></ul></body></html>"
    )
    markdown = html_to_markdown(html)
    assert "# Title" in markdown
    assert "[this](https://example.com)" in markdown
    assert markdown.count("* one") == 1


def test_html_to_markdown_removes_script_style_noscript_template_content() -> None:
    html = (
        "<html><head><style>.x{color:red}</style><script>var secret = 1;</script></head>"
        "<body><noscript>JS off</noscript><template>hidden</template><p>visible</p></body></html>"
    )
    markdown = html_to_markdown(html)
    assert "color:red" not in markdown
    assert "secret" not in markdown
    assert "JS off" not in markdown
    assert "hidden" not in markdown
    assert "visible" in markdown


def test_html_to_markdown_handles_empty_string() -> None:
    assert html_to_markdown("") == ""
