from app.speech_text import prepare_text_for_speech


def test_removes_leading_stage_direction():
    assert prepare_text_for_speech(
        "*smiles warmly* Thank you."
    ) == "Thank you."


def test_removes_double_asterisk_stage_direction():
    assert prepare_text_for_speech(
        "**laughs softly** I needed that."
    ) == "I needed that."


def test_removes_stage_direction_between_sentences():
    assert prepare_text_for_speech(
        "Thank you. *laughs softly* I needed that."
    ) == "Thank you. I needed that."


def test_preserves_single_asterisk_emphasis():
    assert prepare_text_for_speech(
        "I *really* mean that."
    ) == "I really mean that."


def test_preserves_double_asterisk_emphasis():
    assert prepare_text_for_speech(
        "That was **very** kind."
    ) == "That was very kind."


def test_preserves_emphasis_at_start_of_sentence():
    assert prepare_text_for_speech(
        "*Really*, thank you."
    ) == "Really, thank you."


def test_removes_first_person_stage_direction():
    assert prepare_text_for_speech(
        "*I smile and nod* That's fair."
    ) == "That's fair."


def test_removes_descriptive_stage_direction():
    assert prepare_text_for_speech(
        "*her expression softens* I understand."
    ) == "I understand."


def test_action_only_response_becomes_empty():
    assert prepare_text_for_speech(
        "*nods slowly*"
    ) == ""


def test_empty_text_stays_empty():
    assert prepare_text_for_speech("   ") == ""
