"""Guards for the settings memory-review UI contract.

The settings "Saved memories" section is a review queue: it lists
only unreviewed (PENDING) rows. Full browsing lives in the
all-memories dialog, which must stay a bounded, internally
scrollable window (never a list that grows the page).
"""

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def settings_html():
    return (ROOT / "web" / "settings.html").read_text(
        encoding="utf-8"
    )


def settings_javascript():
    return (ROOT / "web" / "settings.js").read_text(
        encoding="utf-8"
    )


def settings_css():
    return (ROOT / "web" / "styles.css").read_text(
        encoding="utf-8"
    )


def test_review_section_lists_only_pending_rows():
    javascript = settings_javascript()

    start = javascript.index(
        "function renderSavedUserMemories()"
    )
    end = javascript.index(
        "function renderAllMemories()",
        start,
    )
    body = javascript[start:end]

    assert 'memory.status === "PENDING"' in body
    assert "savedUserMemories.filter" in body


def test_all_memories_dialog_markup_exists():
    html = settings_html()

    for element_id in (
        "all-memories-dialog",
        "all-memories-list",
        "all-memories-empty",
        "all-memories-error",
        "open-all-memories",
        "close-all-memories",
    ):
        assert f'id="{element_id}"' in html

    assert "<dialog" in html
    assert 'class="all-memories-dialog"' in html


def test_all_memories_dialog_is_bounded_and_internally_scrolled():
    css = settings_css()

    start = css.index(".all-memories-dialog {")
    dialog_block = css[start:css.index("}", start)]
    assert "max-height" in dialog_block
    # A `display` on the bare class would override the UA rule
    # `dialog:not([open]) { display: none }` and make the dialog
    # impossible to close, so it must never appear here.
    assert "display" not in dialog_block

    start = css.index(".all-memories-dialog[open] {")
    open_block = css[start:css.index("}", start)]
    assert "display: flex" in open_block

    start = css.index(".all-memories-list {")
    list_block = css[start:css.index("}", start)]
    assert "overflow-y: auto" in list_block
    assert "min-height: 0" in list_block


def test_dialog_has_search_filter_and_sort_controls():
    html = settings_html()

    for element_id in (
        "all-memories-search",
        "all-memories-category",
        "all-memories-sort",
        "all-memories-count",
    ):
        assert f'id="{element_id}"' in html

    javascript = settings_javascript()

    assert "function filteredSortedMemories()" in javascript
    assert "function populateAllMemoriesCategories()" in javascript

    # The renderer must go through the filter/sort pipeline.
    start = javascript.index("function renderAllMemories()")
    body = javascript[start:javascript.index("\n}\n", start)]
    assert "filteredSortedMemories()" in body
    assert "populateAllMemoriesCategories()" in body


def test_dialog_opens_with_showmodal_and_shared_delete():
    javascript = settings_javascript()

    assert "allMemoriesDialog.showModal()" in javascript
    assert "allMemoriesDialog.close()" in javascript
    assert (
        "attachSavedMemoryDeleteHandler("
        "allMemoriesList)"
    ) in javascript
    assert (
        "attachSavedMemoryDeleteHandler("
        "savedMemoriesList)"
    ) in javascript
