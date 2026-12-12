from app.context_accounting import (
    DEFAULT_CONTEXT_WINDOW_TOKENS,
    HeuristicContextAccountant,
    build_context_accountant,
    _estimate_tokens,
)
from app.context_builder import ContextMessage


class FakeHttp:
    def __init__(self, responses):
        self.responses = responses
        self.urls = []

    def __call__(self, url, timeout):
        self.urls.append(url)
        for marker, value in self.responses:
            if url.endswith(marker):
                if isinstance(value, Exception):
                    raise value
                return value
        raise AssertionError(f"unexpected URL {url}")


def test_default_window():
    acct = HeuristicContextAccountant()
    assert acct.get_context_length() == DEFAULT_CONTEXT_WINDOW_TOKENS


def test_explicit_window():
    acct = HeuristicContextAccountant(window_tokens=4096)
    assert acct.get_context_length() == 4096


def test_invalid_window_rejected():
    for bad in (0, -1, True, "8192", 1.5):
        try:
            HeuristicContextAccountant(window_tokens=bad)
            raise AssertionError(f"expected reject {bad!r}")
        except (ValueError, TypeError):
            pass


def test_estimate_overcounts_vs_char_length():
    text = "hello world this is a test of token estimation"
    msgs = [{"role": "user", "content": text}]
    # Over-count: at least len/4 (real tokenizer) and includes framing.
    assert _estimate_tokens(msgs) >= len(text) // 4


def test_estimate_accepts_context_message_records():
    records = [
        ContextMessage(role="system", content="you are a companion", source="system"),
        ContextMessage(role="user", content="hi there", source="user"),
    ]
    tokens = _estimate_tokens(records)
    assert tokens > 0


def test_estimate_image_reserves_flat_allowance():
    text_only = [{"role": "user", "content": "what is this"}]
    with_image = [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "what is this"},
                {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAA"}},
            ],
        }
    ]
    assert _estimate_tokens(with_image) > _estimate_tokens(text_only) + 512


def test_llamacpp_reads_props_n_ctx():
    http = FakeHttp(
        [
            (
                "/props",
                {"default_generation_settings": {"n_ctx": 16384}},
            )
        ]
    )
    acct = build_context_accountant(
        "llamacpp",
        endpoint_url="http://127.0.0.1:10001/v1/chat/completions",
        http_get=http,
    )
    assert acct.get_context_length() == 16384
    assert http.urls == ["http://127.0.0.1:10001/props"]


def test_llamacpp_props_failure_falls_back_default():
    http = FakeHttp([("/props", ConnectionError("down"))])
    acct = build_context_accountant(
        "llamacpp",
        endpoint_url="http://127.0.0.1:10001",
        http_get=http,
    )
    assert acct.get_context_length() == DEFAULT_CONTEXT_WINDOW_TOKENS


def test_llamacpp_bad_props_shape_falls_back():
    http = FakeHttp([("/props", {"default_generation_settings": {}})])
    acct = build_context_accountant(
        "llamacpp",
        endpoint_url="http://127.0.0.1:10001",
        http_get=http,
    )
    assert acct.get_context_length() == DEFAULT_CONTEXT_WINDOW_TOKENS


def test_vllm_uses_default_window_no_network():
    # No http_get passed: vllm must not touch the network.
    acct = build_context_accountant("vllm", endpoint_url="http://127.0.0.1:10003")
    assert acct.get_context_length() == DEFAULT_CONTEXT_WINDOW_TOKENS


def test_unknown_provider_default_window():
    acct = build_context_accountant("mystery")
    assert acct.get_context_length() == DEFAULT_CONTEXT_WINDOW_TOKENS


def test_llamacpp_router_served_n_ctx_uses_per_model_props():
    seen = []

    def http_get(url, timeout):
        seen.append(url)

        if url.endswith("/props"):
            return {
                "role": "router",
                "default_generation_settings": {"n_ctx": 0},
            }

        if "/props?model=" in url:
            return {
                "default_generation_settings": {"n_ctx": 8192},
            }

        raise AssertionError(url)

    accountant = build_context_accountant(
        "llamacpp",
        endpoint_url="http://router.test:10005",
        http_get=http_get,
        model_name="qwen",
    )

    assert accountant.get_context_length() == 8192
    assert any("model=qwen" in url for url in seen)


def test_llamacpp_router_without_model_name_falls_back_default():
    def http_get(url, timeout):
        return {
            "role": "router",
            "default_generation_settings": {"n_ctx": 0},
        }

    accountant = build_context_accountant(
        "llamacpp",
        endpoint_url="http://router.test:10005",
        http_get=http_get,
    )

    # n_ctx 0 is not a usable window; the conservative default applies.
    assert accountant.get_context_length() == 8192
