"""Settings pages use a shared tabbed navigation script.

Both settings pages stack many full-height cards; settings-tabs.js
turns each top-level card into a tab. These guards pin the wiring:
the script exists, both pages load it after their page script, both
apps serve it, and the tab styles exist.
"""

import pathlib

WEB = pathlib.Path(__file__).resolve().parent.parent / "web"


def _read(name):
    return (WEB / name).read_text(encoding="utf-8")


def test_tabs_script_exists_and_parses_shape():
    js = _read("settings-tabs.js")

    assert "main.settings-page" in js
    assert "section.settings-card" in js
    # Cards wrapped in <form> must tab the whole form, not just the
    # card (hiding only the card leaves the form container visible).
    assert 'matches("form")' in js
    # The bar must be built from the cards themselves.
    assert "settings-tab" in js
    assert 'role", "tablist' in js or '"tablist"' in js


def test_both_settings_pages_load_tabs_script():
    for page in ("settings.html", "system_settings.html"):
        html = _read(page)
        assert '<script src="/settings-tabs.js"></script>' in html, page
        # Tabs run after the page script so dynamic state is settled.
        assert (
            html.index('<script src="/settings.js"></script>')
            < html.index('<script src="/settings-tabs.js"></script>')
        ), page


def test_both_apps_serve_tabs_script():
    chat = (
        pathlib.Path(__file__).resolve().parent.parent
        / "app" / "webapp" / "chat.py"
    ).read_text(encoding="utf-8")
    chooser = (
        pathlib.Path(__file__).resolve().parent.parent
        / "app" / "webapp" / "chooser.py"
    ).read_text(encoding="utf-8")

    assert '/settings-tabs.js' in chat
    assert '/settings-tabs.js' in chooser


def test_tab_styles_defined_before_mobile_block():
    css = _read("styles.css")

    start = css.index(".settings-tabs {")
    block = css[start:css.index("}", start)]
    assert "display: flex" in block

    # The mobile block must stay at the end of the file (source order).
    assert css.index(".settings-tabs {") < css.rindex(
        "@media (max-width: 620px) {"
    )
