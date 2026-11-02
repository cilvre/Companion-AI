import requests

from app.lmstudio_model_catalog import (
    LMStudioModelCatalog,
)
from app.model_catalog import (
    ModelCatalogUnavailable,
)
from app.config import (
    LM_MODEL,
    LM_STUDIO_URL,
    LLM_MAX_RESPONSE_TOKENS,
    LLM_TEMPERATURE,
    LLM_TOP_P,
    LLM_TOP_K,
    LLM_MIN_P,
    LLM_REPEAT_PENALTY,
    LLM_SEED,
    LLM_EXTRA_SAMPLING,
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


def _require_loaded_chat_model(
    *,
    catalog_factory=None,
):
    """
    Confirm the configured Chat Model is already available in LM Studio.

    Discovery is read-only. This guard deliberately runs before the
    OpenAI-compatible generation request so Companion AI cannot rely on
    LM Studio's implicit get-or-load behavior.
    """

    if catalog_factory is None:
        catalog_factory = (
            LMStudioModelCatalog
        )

    try:
        catalog = catalog_factory(
            LM_STUDIO_URL
        )

        models = tuple(
            catalog.list_models()
        )

    except ModelCatalogUnavailable as exc:
        raise requests.ConnectionError(
            "Chat Model availability "
            "could not be checked."
        ) from exc

    matches = tuple(
        model
        for model in models
        if (
            model.provider_id
            == "lmstudio"
            and model.model_key
            == LM_MODEL
        )
    )

    if len(matches) != 1:
        raise requests.ConnectionError(
            "Selected Chat Model is not "
            "available from LM Studio."
        )

    model = matches[0]

    if (
        model.loaded_instance_count
        == 0
    ):
        raise requests.ConnectionError(
            "Selected Chat Model is not loaded. "
            "Automatic loading is disabled."
        )

    if (
        model.loaded_instance_count
        != 1
    ):
        raise requests.ConnectionError(
            "Selected Chat Model has multiple "
            "loaded instances. Automatic instance "
            "selection is disabled."
        )


def _sampling_payload():
    """
    Build the explicit sampling block for a chat request.

    Every parameter the companion considers meaningful is sent on
    every request so companion output (including emotion tags)
    never depends on the chat provider's hidden per-model
    defaults. Provider-specific extras merge last.
    """

    payload = {
        "temperature": LLM_TEMPERATURE,
        "top_p": LLM_TOP_P,
        "top_k": LLM_TOP_K,
        "min_p": LLM_MIN_P,
        "repeat_penalty": LLM_REPEAT_PENALTY,
    }

    if LLM_SEED is not None:
        payload["seed"] = LLM_SEED

    payload.update(LLM_EXTRA_SAMPLING)

    return payload


def generate_response(messages):
    _require_loaded_chat_model()

    request_payload = {
        "model": LM_MODEL,
        "messages": messages,
        "max_tokens": (
            LLM_MAX_RESPONSE_TOKENS
        ),
        "stream": False,
        "chat_template_kwargs": {
            "enable_thinking": False
        },
    }
    request_payload.update(_sampling_payload())

    response = requests.post(
        LM_STUDIO_URL,
        json=request_payload,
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
