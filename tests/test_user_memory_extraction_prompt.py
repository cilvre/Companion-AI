import app.memory_extraction as memory_extraction


class FakeResponse:
    def raise_for_status(self):
        pass

    def json(self):
        return {
            "choices": [
                {
                    "message": {
                        "content": "[]",
                    }
                }
            ]
        }


def test_user_memory_prompt_requires_subject_attribution():
    captured = {}

    def fake_post(
        url,
        *,
        json,
        timeout,
    ):
        captured["payload"] = json
        return FakeResponse()

    saved = []

    memory_extraction.extract_user_memories(
        (
            "I'm testing the volume control, so if "
            "you could tell me if you are ok with "
            "blues and purples, that would help."
        ),
        "Test Companion",
        "http://example.invalid",
        "test-model",
        lambda category, key, value: saved.append(
            (category, key, value)
        ),
        fake_post,
    )

    prompt = " ".join(
        captured["payload"]["messages"][1]["content"]
        .lower()
        .split()
    )

    assert (
        '"user" means the person who wrote user message'
        in prompt
    )

    assert (
        "second-person terms"
        in prompt
    )

    assert (
        "refer to test companion"
        in prompt
    )

    assert (
        "identify whose fact, preference, trait"
        in prompt
    )

    assert (
        "only if the user is clearly the subject"
        in prompt
    )

    assert (
        "never rewrite a fact or preference about "
        "test companion"
        in prompt
    )

    assert (
        "embedded questions and indirect requests "
        "still count as questions"
        in prompt
    )

    assert (
        "if ownership or subject attribution is "
        "ambiguous, reject"
        in prompt
    )

    assert saved == []


def test_user_memory_rejects_out_of_contract_category():
    class InvalidCategoryResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {
                "choices": [
                    {
                        "message": {
                            "content": (
                                '[{"category":"request",'
                                '"key":"companion_preference_inquiry",'
                                '"value":"wants to know whether the '
                                'companion likes blue"}]'
                            ),
                        }
                    }
                ]
            }

    saved = []

    memory_extraction.extract_user_memories(
        "Do you like blue?",
        "Test Companion",
        "http://example.invalid",
        "test-model",
        lambda category, key, value: saved.append(
            (category, key, value)
        ),
        lambda *args, **kwargs: InvalidCategoryResponse(),
    )

    assert saved == []
