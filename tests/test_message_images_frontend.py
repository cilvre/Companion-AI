"""M14 F2 increment 3: composer attach UI + System Setup vision row.

Same source-text assertion style as test_system_settings_assets.py:
there is no browser runtime in the suite, so these lock the wiring
the browser depends on (ids, gating, payload fields).
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _read(name):
    return (ROOT / "web" / name).read_text(encoding="utf-8")


# ------------------------------------------------------------- composer UI


def test_composer_has_image_button_before_send():
    html = _read("index.html")

    assert 'id="image-button"' in html
    assert 'id="image-input"' in html
    assert 'id="image-attachment"' in html
    assert 'id="composer-note"' in html

    # The button sits between the textarea and the send button.
    textarea = html.index('id="message-input"')
    image = html.index('id="image-button"')
    send = html.index('id="send-button"')
    assert textarea < image < send

    # Hidden until the stored setting enables it (loadState decides).
    button_block = html[image - 200 : image + 400]
    assert "hidden" in button_block


def test_composer_grid_fits_the_extra_button():
    css = _read("styles.css")
    assert "grid-template-columns: minmax(0, 1fr) auto auto;" in css
    assert ".image-button" in css
    assert ".image-attachment" in css


def test_app_js_gates_attach_on_stored_setting():
    js = _read("app.js")

    assert "state.vision_attach_enabled" in js
    assert "imageButton.hidden = !attachEnabled" in js

    # The upload rides on the message POST and the note is surfaced.
    assert "body.image = attachedImage" in js
    assert "result.turn.image_note" in js

    # Client-side size pre-check mirrors the server cap.
    assert "MAX_UPLOAD_BYTES" in js


# ------------------------------------------------------- System Setup row


def test_system_setup_has_vision_row():
    html = _read("system_settings.html")

    assert 'id="chat-model-vision-field"' in html
    assert 'id="chat-model-vision-status"' in html
    assert 'id="vision-test"' in html
    assert 'id="vision-confirm-yes"' in html
    assert 'id="vision-confirm-no"' in html
    assert 'id="vision-clear"' in html

    # The row lives inside the chat model field, after its
    # observation line - not in some unrelated section.
    observation = html.index('id="chat-model-observation"')
    field = html.index('id="chat-model-vision-field"')
    save = html.index('id="save-model-settings"')
    assert observation < field < save


def test_vision_row_writes_through_settings():
    js = _read("system_settings.js")

    assert '"/api/vision-probe"' in js
    assert "saveChatModelVisionSetting" in js
    assert "accepts_images" in js

    # Re-saving model selections must carry the confirmed setting.
    model_selection = js[
        js.index("function modelSelectionFor(") :
        js.index("async function refreshModels()")
    ]
    assert "selection.accepts_images" in model_selection
