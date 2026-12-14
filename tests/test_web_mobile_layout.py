"""Guards for the phone-width (390px) layout pass.

The original responsive work (viewport meta + 620/560px queries)
predated several components; these guards pin the follow-up fixes:
iOS zoom prevention, stacked memory rows, hidden decorative icons,
and the all-memories toolbar wrapping. The mobile block must sit
after the base rules it overrides (same specificity, source order
decides).
"""

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def settings_css():
    return (ROOT / "web" / "styles.css").read_text(
        encoding="utf-8"
    )


def test_every_page_has_viewport_meta():
    for page in (ROOT / "web").glob("*.html"):
        html = page.read_text(encoding="utf-8")
        assert 'name="viewport"' in html, page.name


def test_mobile_block_follows_base_rules():
    css = settings_css()

    assert css.index("Mobile pass") > css.index(
        ".all-memories-search {"
    )
    assert css.index("Mobile pass") > css.index(
        ".saved-memory-row {"
    )


def test_mobile_block_pins_form_control_font_size():
    css = settings_css()

    start = css.index("Mobile pass")
    block = css[start:]

    # iOS Safari force-zooms below 16px.
    assert "font-size: 16px" in block
    assert "input," in block
    assert "textarea," in block
    assert "select {" in block


def test_mobile_block_stacks_memory_rows():
    css = settings_css()

    start = css.index("Mobile pass")
    block = css[start:]

    row_start = block.index(".saved-memory-row {")
    row_block = block[row_start:block.index("}", row_start)]
    assert "grid-template-columns: 1fr" in row_block


def test_mobile_block_hides_section_icons():
    css = settings_css()

    start = css.index("Mobile pass")
    block = css[start:]

    icon_start = block.index(".settings-section-icon {")
    icon_block = block[icon_start:block.index("}", icon_start)]
    assert "display: none" in icon_block
