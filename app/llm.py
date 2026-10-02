import requests

from app.config import (
    LM_MODEL,
    LM_STUDIO_URL,
    LLM_MAX_RESPONSE_TOKENS,
)


def _log_generation_result(
    data,
    choice,
):
    usage = data.get("usage") or {}

    finish_reason = choice.get(
        "finish_reason"
    )

    prompt_tokens = usage.get(
        "prompt_tokens"
    )

    completion_tokens = usage.get(
        "completion_tokens"
    )

    total_tokens = usage.get(
        "total_tokens"
    )

    print(
        "LLM generation:"
        f" finish_reason={finish_reason!r}"
        f" prompt_tokens={prompt_tokens!r}"
        f" completion_tokens={completion_tokens!r}"
        f" total_tokens={total_tokens!r}"
    )

    if finish_reason == "length":
        print(
            "WARNING: LM Studio reported that the "
            "companion response ended at a length limit."
        )


def generate_response(messages):
    response = requests.post(
        LM_STUDIO_URL,
        json={
            "model": LM_MODEL,
            "messages": messages,
            "temperature": 0.7,
            "max_tokens": (
                LLM_MAX_RESPONSE_TOKENS
            ),
            "stream": False,
            "chat_template_kwargs": {
                "enable_thinking": False
            },
        },
        timeout=120,
    )

    response.raise_for_status()

    data = response.json()

    choices = data.get("choices")

    if not isinstance(choices, list) or not choices:
        raise RuntimeError(
            "LM Studio returned no response choices."
        )

    choice = choices[0]

    _log_generation_result(
        data,
        choice,
    )

    message = choice.get("message")

    if not isinstance(message, dict):
        raise RuntimeError(
            "LM Studio returned no response message."
        )

    answer = (
        message.get("content") or ""
    ).strip()

    if not answer:
        reasoning = (
            message.get("reasoning_content") or ""
        ).strip()

        return None, reasoning

    # Final safeguard against em dashes.
    answer = answer.replace(
        "—",
        ", "
    )

    return answer, None
