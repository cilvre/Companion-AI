import re

import requests

from app.lmstudio_model_catalog import (
    LMStudioModelCatalog,
)
from app.llamacpp_model_catalog import (
    LlamaCppModelCatalog,
)
from app.vllm_model_catalog import (
    VllmModelCatalog,
)
from app.model_catalog import (
    ModelCatalogUnavailable,
)
from app.config import (
    CHAT_PROVIDER_ID,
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


_SENTENCE_END_PATTERN = re.compile(r"(?<=[.!?])\s+(?=[\"'\(\[]?[A-Z0-9])")


def _trim_to_last_complete_sentence(answer):
    """
    Drop the trailing fragment of a reply cut off by the token cap.

    max_tokens is a hard stop the model cannot see, so a length-capped
    reply usually dies mid-sentence. Keep every sentence that ended
    before the cut; if none did, keep the text as-is rather than
    returning nothing.
    """

    sentences = _SENTENCE_END_PATTERN.split(answer)
    if len(sentences) <= 1:
        return answer

    trimmed = " ".join(sentences[:-1]).strip()
    return trimmed if trimmed else answer


def _chat_provider_id():
    if CHAT_PROVIDER_ID not in ("lmstudio", "llamacpp", "vllm"):
        raise RuntimeError(
            "Unsupported COMPANION_CHAT_PROVIDER: "
            f"{CHAT_PROVIDER_ID!r} "
            "(expected 'lmstudio', 'llamacpp', or 'vllm')."
        )

    return CHAT_PROVIDER_ID


def _chat_catalog_factory(
    provider_id,
):
    if provider_id == "llamacpp":
        return LlamaCppModelCatalog

    if provider_id == "vllm":
        return VllmModelCatalog

    return LMStudioModelCatalog


def _thinking_disable_payload_fields(
    provider_id,
):
    """
    Provider-specific fields that force a non-reasoning chat turn.

    LM Studio ignores chat_template_kwargs (verified live 2026-11-07:
    enable_thinking=false still emitted reasoning tokens; reasoning_effort=
    'none' suppressed them). llama.cpp likewise defaults Qwen3.5/3.6 GGUFs
    to thinking mode and returns empty content with reasoning_content
    populated unless reasoning_effort='none' is sent (verified live on
    b12110). Both spellings are sent so vLLM-style providers stay covered.
    """

    if provider_id == "llamacpp":
        # llama.cpp maps reasoning_effort="none" to thinking-off for
        # Qwen chat templates, but the mapping is unreliable for other
        # architectures (observed live 2026-12-18: gemma4 occasionally
        # emitted the whole reply into reasoning_content with empty
        # content despite reasoning_effort). Send the template-kwarg
        # spelling too so templates gated on enable_thinking are
        # covered directly.
        return {
            "reasoning_effort": "none",
            "chat_template_kwargs": {
                "enable_thinking": False
            },
        }

    if provider_id == "vllm":
        # vLLM honors the chat_template_kwargs spelling (verified live
        # 2026-12-09 on vLLM 0.35.0); reasoning_effort is not its field.
        return {
            "chat_template_kwargs": {
                "enable_thinking": False
            },
        }

    return {
        "reasoning_effort": "none",
        "chat_template_kwargs": {
            "enable_thinking": False
        },
    }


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

    provider_id = _chat_provider_id()

    if catalog_factory is None:
        catalog_factory = (
            _chat_catalog_factory(
                provider_id
            )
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
            == provider_id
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
        if model.loadable:
            # llama.cpp router mode: the model is registered with
            # served config but not resident. The generation request
            # itself triggers the router's lazy load; the request
            # timeout already covers load latency.
            return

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
    }
    request_payload.update(
        _thinking_disable_payload_fields(
            _chat_provider_id()
        )
    )
    request_payload.update(_sampling_payload())

    answer, reasoning = _post_and_extract(request_payload)

    if answer is None and not reasoning:
        # Observed live on gpt-oss (Harmony channel): the model
        # occasionally closes the assistant turn with both content
        # and reasoning empty. A fresh generation usually recovers,
        # so retry once before the turn is recorded as no-response.
        answer, reasoning = _post_and_extract(request_payload)

    return answer, reasoning


def _post_and_extract(request_payload):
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

        if reasoning:
            # Some thinking-capable templates (observed live on
            # gemma4) occasionally place the entire reply in
            # reasoning_content and leave content empty. Prefer
            # rescuing that text as the reply over dropping the
            # turn: the user would otherwise see no response at all.
            answer = reasoning
        else:
            return None, reasoning

    if choice.get("finish_reason") == "length":
        # The reply hit the token cap; drop the mid-sentence tail so
        # the companion never ends on a fragment (and so speech does
        # not synthesize a truncated clause).
        answer = _trim_to_last_complete_sentence(answer)

    # Final safeguard against em dashes. Replace the dash together
    # with any surrounding whitespace so "word — word" becomes
    # "word, word" and never leaves a dangling "word , word".
    answer = re.sub(r"\s*—\s*", ", ", answer)

    return answer, None
