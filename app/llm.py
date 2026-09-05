import requests

from app.config import LM_STUDIO_URL, LM_MODEL


def generate_response(messages):
    response = requests.post(
        LM_STUDIO_URL,
        json={
            "model": LM_MODEL,
            "messages": messages,
            "temperature": 0.7,
            "max_tokens": 600,
            "stream": False,
            "chat_template_kwargs": {
                "enable_thinking": False
            },
        },
        timeout=120,
    )

    response.raise_for_status()

    data = response.json()

    message = data["choices"][0]["message"]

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
