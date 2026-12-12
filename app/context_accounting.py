"""
Provider-neutral conversation context accounting.

The LM Studio path uses LMStudioContextAdapter for exact token counts
(apply_prompt_template + tokenize over the WebSocket SDK). Bare
llama.cpp and vLLM endpoints expose no equivalent exact-token surface the
app can rely on, so this module supplies a conservative fallback with the
SAME call interface (get_context_length / count_context_tokens) that
build_conversation_context expects.

Design contract:
  - get_context_length() -> int   window budget in tokens
  - count_context_tokens(messages) -> int   conservative estimate

The estimate is intentionally generous (over-counts) so the durable
budget never under-reserves and overflow a turn. It never raises on a
provider hiccup; callers get a working heuristic or a safe default.
"""

from urllib.parse import urlsplit

import requests


# Conservative default window when a provider exposes no served n_ctx.
DEFAULT_CONTEXT_WINDOW_TOKENS = 8192

# Characters-per-token for the heuristic. Modern tokenizers average
# ~4 chars/token for English/European prose; matching that rate keeps the
# estimate close to the real count so legitimate prompts are not spuriously
# rejected. The safety margin against denser content is provided by the
# caller's safety_tokens budget, not by inflating this divisor.
_CHARS_PER_TOKEN = 4.0

DEFAULT_TIMEOUT_SECONDS = 10.0


def _default_http_get(
    url,
    timeout_seconds,
):
    response = requests.get(
        url,
        timeout=timeout_seconds,
    )

    response.raise_for_status()

    return response.json()


def _server_root(
    endpoint_url,
):
    parsed = urlsplit(endpoint_url)

    path = parsed.path or "/"

    for suffix in (
        "/v1/chat/completions",
        "/chat/completions",
        "/v1",
    ):
        if path.endswith(suffix):
            path = path[: -len(suffix)]
            break

    return f"{parsed.scheme}://{parsed.netloc}{path.rstrip('/')}"


def _message_content(
    message,
):
    """
    Extract (role, content) from either a ContextMessage record or a
    serialized {role, content} dict. Returns (role, content) or None.
    """

    if isinstance(message, dict):
        return message.get("role"), message.get("content")

    role = getattr(message, "role", None)
    content = getattr(message, "content", None)

    if role is None and content is None:
        return None

    return role, content


def _estimate_tokens(
    messages,
):
    """
    Over-count tokens for a message list.

    Accepts ContextMessage records (role/content attributes) as passed to
    the durable builder's count_context_tokens, and serialized provider
    dicts where content is a string OR a multimodal parts list. Image
    parts are charged a flat allowance so an attached image always
    reserves budget.
    """

    total = 0.0

    for message in messages:
        extracted = _message_content(message)

        if extracted is None:
            continue

        _role, content = extracted

        if isinstance(content, str):
            total += len(content) / _CHARS_PER_TOKEN
        elif isinstance(content, list):
            for part in content:
                if not isinstance(part, dict):
                    continue

                if part.get("type") == "text":
                    total += len(part.get("text") or "") / _CHARS_PER_TOKEN
                elif part.get("type") == "image_url":
                    # Flat reservation for one image regardless of size.
                    total += 1024

        # Per-message framing overhead (role, delimiters).
        total += 8

    return int(total) + 1


class HeuristicContextAccountant:
    """
    Provider-neutral context accountant for OpenAI-compatible backends.

    window_tokens is the budget reported to the durable builder. When
    None, a conservative default is used. count_context_tokens is a pure
    heuristic and never touches the network.
    """

    def __init__(
        self,
        window_tokens=None,
    ):
        if window_tokens is None:
            window_tokens = DEFAULT_CONTEXT_WINDOW_TOKENS

        if (
            isinstance(window_tokens, bool)
            or not isinstance(window_tokens, int)
            or window_tokens <= 0
        ):
            raise ValueError(
                "window_tokens must be a positive integer"
            )

        self._window_tokens = window_tokens

    def get_context_length(self):
        return self._window_tokens

    def count_context_tokens(
        self,
        messages,
    ):
        return _estimate_tokens(messages)


def _props_n_ctx(
    props,
):
    """
    Extract a positive served n_ctx from a llama.cpp /props payload.
    """

    if not isinstance(props, dict):
        return None

    generation = props.get("default_generation_settings")

    if not isinstance(generation, dict):
        return None

    n_ctx = generation.get("n_ctx")

    if (
        isinstance(n_ctx, bool)
        or not isinstance(n_ctx, int)
        or n_ctx <= 0
    ):
        return None

    return n_ctx


def _llamacpp_served_n_ctx(
    endpoint_url,
    *,
    http_get,
    timeout_seconds,
    model_name=None,
):
    """
    Read llama.cpp served n_ctx from /props. Returns None on any failure.

    Router-mode endpoints report n_ctx 0 at the top level; when a
    model_name is given, the served window is read from
    /props?model=X instead (answers even while the model is unloaded).
    """

    try:
        props = http_get(
            f"{_server_root(endpoint_url)}/props",
            timeout_seconds,
        )
    except Exception:
        return None

    if (
        isinstance(props, dict)
        and props.get("role") == "router"
        and model_name
    ):
        try:
            from urllib.parse import quote

            props = http_get(
                f"{_server_root(endpoint_url)}/props"
                f"?model={quote(model_name, safe='')}",
                timeout_seconds,
            )
        except Exception:
            return None

    return _props_n_ctx(props)


def build_context_accountant(
    provider_id,
    *,
    endpoint_url=None,
    http_get=None,
    timeout_seconds=DEFAULT_TIMEOUT_SECONDS,
    model_name=None,
):
    """
    Return a context accountant for a chat provider.

    lmstudio callers should keep using LMStudioContextAdapter directly
    (exact counts); this factory is for the OpenAI-compatible fallbacks.
    llamacpp reads served n_ctx from /props when reachable; vllm and any
    unknown provider fall back to the conservative default window.
    """

    if http_get is None:
        http_get = _default_http_get

    if provider_id == "llamacpp" and endpoint_url:
        window = _llamacpp_served_n_ctx(
            endpoint_url,
            http_get=http_get,
            timeout_seconds=timeout_seconds,
            model_name=model_name,
        )
        return HeuristicContextAccountant(window_tokens=window)

    return HeuristicContextAccountant()
