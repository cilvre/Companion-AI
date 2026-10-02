from urllib.parse import urlsplit

import lmstudio as lms

from app.context_builder import (
    ContextMessage,
)


SYSTEM_SEPARATOR = "\n\n"


class LMStudioContextError(RuntimeError):
    """
    Raised when exact LM Studio context accounting cannot be established.
    """


def _required_identifier(
    value,
    *,
    label,
):
    if not isinstance(
        value,
        str,
    ):
        raise TypeError(
            f"{label} must be a string"
        )

    cleaned = value.strip()

    if not cleaned:
        raise ValueError(
            f"{label} must not be blank"
        )

    return cleaned


def lmstudio_api_host_from_url(
    value,
):
    """
    Derive the SDK host:port from an LM Studio HTTP API URL.

    The REST transport and SDK must target the same server. Unsupported
    URL forms fail closed rather than silently selecting another host.
    """

    value = _required_identifier(
        value,
        label="LM Studio URL",
    )

    parsed = urlsplit(
        value
    )

    if parsed.scheme != "http":
        raise ValueError(
            "LM Studio URL must use http"
        )

    if parsed.hostname is None:
        raise ValueError(
            "LM Studio URL must contain a hostname"
        )

    try:
        port = parsed.port
    except ValueError as exc:
        raise ValueError(
            "LM Studio URL must contain a valid port"
        ) from exc

    if port is None:
        port = 80

    hostname = parsed.hostname

    if ":" in hostname:
        hostname = (
            f"[{hostname}]"
        )

    return (
        f"{hostname}:{port}"
    )


def serialize_lmstudio_context(
    messages,
):
    """
    Convert internal context messages to LM Studio's chat shape.

    Internal system fragments remain distinct inside the context builder
    for provenance and budgeting decisions. LM Studio's Python Chat
    representation accepts one leading system prompt, so consecutive
    leading system messages are joined here with an explicit separator.

    A system message appearing after conversation has begun is rejected
    rather than silently reordered.
    """

    messages = tuple(
        messages
    )

    if not messages:
        raise ValueError(
            "messages must not be empty"
        )

    if not all(
        isinstance(
            message,
            ContextMessage,
        )
        for message in messages
    ):
        raise TypeError(
            "messages must contain "
            "ContextMessage records"
        )

    system_contents = []
    conversation = []
    conversation_started = False

    for message in messages:
        if message.role == "system":
            if conversation_started:
                raise LMStudioContextError(
                    "system messages must precede "
                    "conversation messages"
                )

            system_contents.append(
                message.content
            )

            continue

        conversation_started = True

        conversation.append(
            message.to_provider_message()
        )

    serialized = []

    if system_contents:
        serialized.append(
            {
                "role": "system",
                "content": (
                    SYSTEM_SEPARATOR.join(
                        system_contents
                    )
                ),
            }
        )

    serialized.extend(
        conversation
    )

    return tuple(
        serialized
    )


def _loaded_model_matches(
    handle,
    model_key,
):
    if handle.identifier == model_key:
        return True

    info = handle.get_info()

    return (
        getattr(
            info,
            "model_key",
            None,
        )
        == model_key
    )


class LMStudioContextAdapter:
    """
    Exact context accounting for one already-loaded LM Studio LLM.

    Construction is intentionally lookup-only. It lists loaded models
    and never calls the SDK get-or-load or load-new-instance surfaces.
    """

    def __init__(
        self,
        *,
        api_host,
        model_key,
        client_factory=None,
    ):
        self.api_host = (
            _required_identifier(
                api_host,
                label="api_host",
            )
        )

        self.model_key = (
            _required_identifier(
                model_key,
                label="model_key",
            )
        )

        if client_factory is None:
            client_factory = lms.Client

        if not callable(
            client_factory
        ):
            raise TypeError(
                "client_factory must be callable"
            )

        self._client = None
        self._model = None
        self._closed = False

        client = client_factory(
            self.api_host
        )

        self._client = client

        try:
            loaded = tuple(
                client.llm.list_loaded()
            )

            matches = tuple(
                handle
                for handle in loaded
                if _loaded_model_matches(
                    handle,
                    self.model_key,
                )
            )

            if len(matches) != 1:
                raise LMStudioContextError(
                    "expected exactly one "
                    "already-loaded configured LLM "
                    f"{self.model_key!r}; "
                    f"found {len(matches)}"
                )

            self._model = matches[0]

        except BaseException:
            self.close()
            raise

    @property
    def loaded_identifier(self):
        return self._model.identifier

    def get_context_length(self):
        value = (
            self._model.get_context_length()
        )

        if (
            isinstance(
                value,
                bool,
            )
            or not isinstance(
                value,
                int,
            )
        ):
            raise LMStudioContextError(
                "LM Studio context length "
                "must be an integer"
            )

        if value <= 0:
            raise LMStudioContextError(
                "LM Studio context length "
                "must be positive"
            )

        return value

    def count_context_tokens(
        self,
        messages,
    ):
        provider_messages = (
            serialize_lmstudio_context(
                messages
            )
        )

        chat = lms.Chat.from_history(
            {
                "messages": list(
                    provider_messages
                ),
            }
        )

        formatted = (
            self._model.apply_prompt_template(
                chat
            )
        )

        tokens = self._model.tokenize(
            formatted
        )

        return len(
            tokens
        )

    def close(self):
        if self._closed:
            return

        self._closed = True

        if self._client is not None:
            self._client.close()

    def __enter__(self):
        return self

    def __exit__(
        self,
        _exc_type,
        _exc_value,
        _traceback,
    ):
        self.close()
