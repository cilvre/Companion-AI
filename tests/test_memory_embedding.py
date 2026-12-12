import json

import pytest

from app.memory_embedding import cosine, embed_texts
from app.memory_retrieval import (
    _fuse_rankings,
    retrieve_shared_history,
)
from app.memory_shared import save_shared_memory


CONTEXT_CATEGORIES = frozenset(
    {
        "relationship_state",
        "shared_context",
    }
)


@pytest.fixture()
def memory_db():
    from app import memory as memory_module

    return memory_module.MEMORY_DB


def fake_embed_factory(pairs):
    """
    Deterministic stand-in for the HTTP embedder.

    Maps exact texts to unit-ish vectors; unknown texts get a fixed
    unrelated vector. Returns None for the sentinel "DOWN" endpoint.
    """

    def embed_fn(texts, endpoint_url, *, timeout_seconds=30.0):
        if endpoint_url == "http://down.test":
            return None

        vectors = []

        for text in texts:
            vectors.append(pairs.get(text, [0.0, 1.0, 0.0]))

        return vectors

    return embed_fn


def test_cosine_degenerate_inputs():
    assert cosine([], []) is None
    assert cosine([1], [1, 2]) is None
    assert cosine([0, 0], [1, 1]) is None
    assert cosine([3, 0], [6, 0]) == pytest.approx(1.0)


def test_embed_texts_rejects_malformed_payload(monkeypatch):
    class DeadResponse:
        def read(self):
            return json.dumps({"data": []}).encode()

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def fake_urlopen(request, timeout=None):
        return DeadResponse()

    monkeypatch.setattr(
        "app.memory_embedding.urllib.request.urlopen",
        fake_urlopen,
    )

    # Wrong count -> None, never a partial list.
    assert embed_texts(["a", "b"], "http://x.test") is None


def test_embed_texts_unreachable_returns_none(monkeypatch):
    def fake_urlopen(request, timeout=None):
        raise OSError("connection refused")

    monkeypatch.setattr(
        "app.memory_embedding.urllib.request.urlopen",
        fake_urlopen,
    )

    assert embed_texts(["a"], "http://x.test") is None


def test_semantic_layer_finds_lexical_miss(memory_db):
    # "tore ACL" shares no query terms with "knee ... soccer" beyond
    # 'soccer'; give the semantic scorer a vector that matches the
    # query vector while the lexical scorer cannot see it at all.
    save_shared_memory(
        memory_db,
        "shared_history",
        "injury",
        "tore ACL playing football in March",
    )

    embed_fn = fake_embed_factory(
        {
            "knee check-in": [1.0, 0.0, 0.0],
            "injury: tore ACL playing football in March": [
                0.9,
                0.1,
                0.0,
            ],
        }
    )

    rows = retrieve_shared_history(
        memory_db,
        "knee check-in",
        excluded_categories=CONTEXT_CATEGORIES,
        char_budget=2000,
        embed_endpoint="http://embed.test",
        embed_fn=embed_fn,
    )

    assert [row[1] for row in rows] == ["injury"]


def test_embedding_failure_falls_back_to_lexical(memory_db):
    save_shared_memory(
        memory_db,
        "shared_history",
        "trip",
        "hiking in Vermont last summer",
    )

    rows = retrieve_shared_history(
        memory_db,
        "hiking Vermont",
        excluded_categories=CONTEXT_CATEGORIES,
        char_budget=2000,
        embed_endpoint="http://down.test",
        embed_fn=fake_embed_factory({}),
    )

    # Lexical ranking still works with the embedder down.
    assert [row[1] for row in rows] == ["trip"]


def test_vectors_persist_across_calls(memory_db):
    save_shared_memory(
        memory_db,
        "shared_history",
        "trip",
        "hiking in Vermont last summer",
    )

    calls = []

    def counting_embed(texts, endpoint_url, *, timeout_seconds=30.0):
        calls.append(list(texts))

        return fake_embed_factory(
            {
                "hiking query": [1.0, 0.0, 0.0],
                "trip: hiking in Vermont last summer": [
                    0.95,
                    0.05,
                    0.0,
                ],
            }
        )(texts, endpoint_url)

    retrieve_shared_history(
        memory_db,
        "hiking query",
        excluded_categories=CONTEXT_CATEGORIES,
        char_budget=2000,
        embed_endpoint="http://embed.test",
        embed_fn=counting_embed,
    )

    first_calls = len(calls)

    retrieve_shared_history(
        memory_db,
        "hiking query",
        excluded_categories=CONTEXT_CATEGORIES,
        char_budget=2000,
        embed_endpoint="http://embed.test",
        embed_fn=counting_embed,
    )

    # Second call embeds only the query; the row vector came from the
    # side table.
    second_calls = calls[first_calls:]

    assert len(second_calls) == 1
    assert second_calls[0] == ["hiking query"]


def test_fuse_rankings_rewards_both_scorers():
    rows = [
        (1, "c", "k1", "v"),
        (2, "c", "k2", "v"),
        (3, "c", "k3", "v"),
    ]

    fused = _fuse_rankings([1, 2], [3, 2], rows)

    # Row 2 appears in both rankings -> strongest fused score.
    assert fused[0] == 2
    assert set(fused) == {1, 2, 3}
