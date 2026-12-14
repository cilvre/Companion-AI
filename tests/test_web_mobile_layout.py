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


def test_history_jump_cancels_scroll_settle():
    """A search jump must cancel the initial-scroll settle pin.

    renderHistoryWindow pins the view to newest content for ~1s
    (rAF/250/700ms). Without cancelInitialSettle() the pin yanks the
    view off the jumped-to message -- invisible on desktop where
    wheel/scroll cancels the settle, total on touch devices.
    """

    js = (
        Path(__file__).resolve().parent.parent
        / "web" / "app.js"
    ).read_text(encoding="utf-8")

    jump = js[js.index("async function jumpToHistoryMessage") :]
    jump = jump[: jump.index("historySearchResults.addEventListener")]
    # The cancel must run after the window renders (which arms the
    # settle) and before the scrollIntoView lands on the hit.
    assert jump.index("renderHistoryWindow(payload.entries)") < jump.index(
        "cancelInitialSettle()"
    )
    assert jump.index("cancelInitialSettle()") < jump.index(
        "scrollIntoView"
    )


def test_control_strip_disables_longpress_selection():
    css = settings_css()
    start = css.index(".control-strip {")
    block = css[start:css.index("}", start)]
    assert "user-select: none" in block
    assert "-webkit-touch-callout: none" in block


def test_secondary_button_centers_link_labels():
    css = settings_css()
    start = css.index(".secondary-button {")
    block = css[start:css.index("}", start)]
    assert "display: inline-flex" in block
    assert "justify-content: center" in block


def test_short_landscape_block_compacts_chat_shell():
    css = settings_css()
    marker = "@media (orientation: landscape) and (max-height: 520px) {"
    assert marker in css
    # Must sit before the final portrait-mobile block (source order).
    assert css.index(marker) < css.rindex("@media (max-width: 620px) {")

    block = css[css.index(marker) :]
    block = block[: block.index("\n}\n\n")]
    # The sidebar must be GONE (the header already shows the name;
    # a shrunk copy duplicated it and wasted a row).
    panel = block[block.index(".companion-panel") :]
    assert "display: none" in panel[: panel.index("}") + 1]
    for needle in (
        ".conversation-header",
        ".history-nav",
        ".composer-area",
        ".control-strip",
    ):
        assert needle in block


def test_image_button_uses_svg_not_emoji():
    """The attach-image button must use an inline SVG glyph.

    The framed-picture emoji renders as a tiny Mona Lisa on Android
    (Noto), which is unreadable as an affordance at button size.
    """

    html = (
        Path(__file__).resolve().parent.parent
        / "web" / "index.html"
    ).read_text(encoding="utf-8")

    button = html[html.index('id="image-button"') :]
    button = button[: button.index("</button>")]
    assert "\U0001F5BC" not in button  # framed-picture emoji
    assert "<svg" in button


def test_ui_uses_svg_sprite_not_emoji():
    """Chrome icons must come from the inline SVG sprite, not emoji.

    Emoji render differently per OS/font (the framed-picture emoji
    was an unreadable Mona Lisa on Android); the sprite guarantees
    identical glyphs everywhere.
    """

    root = Path(__file__).resolve().parent.parent
    for page in ("web/index.html", "web/settings.html"):
        html = (root / page).read_text(encoding="utf-8")
        assert 'id="icon-gear"' in html or "icon-chat" in html, page
        assert 'class="icon"' in html, page
        # No emoji-range characters anywhere in the page.
        assert not any(
            0x1F300 <= ord(ch) <= 0x1FAFF for ch in html
        ), page

    for script in ("web/app.js", "web/voice-mode.js"):
        js = (root / script).read_text(encoding="utf-8")
        assert not any(
            0x1F300 <= ord(ch) <= 0x1FAFF for ch in js
        ), script
