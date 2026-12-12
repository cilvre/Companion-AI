"""
Embedding client for semantic memory recall.

Talks to an operator-managed llama.cpp embedding endpoint
(POST /v1/embeddings). The app never starts, stops, or reconfigures
the embed server — same ownership contract as every other provider.

Every entry point degrades to None on any failure so retrieval can
fall back to lexical ranking; a missing or unreachable embed server
must never break memory recall.
"""

import json
import urllib.request


def embed_texts(
    texts,
    endpoint_url,
    *,
    timeout_seconds=30.0,
):
    """
    Embed a batch of texts. Returns a list of float vectors in input
    order, or None when the endpoint is unavailable or malformed.
    """

    if not texts:
        return []

    payload = json.dumps({"input": list(texts)}).encode("utf-8")

    request = urllib.request.Request(
        f"{endpoint_url.rstrip('/')}/v1/embeddings",
        data=payload,
        headers={"Content-Type": "application/json"},
    )

    try:
        with urllib.request.urlopen(
            request,
            timeout=timeout_seconds,
        ) as response:
            body = json.loads(response.read().decode("utf-8"))

    except Exception:
        return None

    data = body.get("data") if isinstance(body, dict) else None

    if not isinstance(data, list) or len(data) != len(texts):
        return None

    vectors = []

    for item in data:
        vector = item.get("embedding") if isinstance(item, dict) else None

        if (
            not isinstance(vector, list)
            or not vector
            or not all(
                isinstance(component, (int, float))
                and not isinstance(component, bool)
                for component in vector
            )
        ):
            return None

        vectors.append([float(component) for component in vector])

    return vectors


def cosine(
    left,
    right,
):
    """
    Cosine similarity, or None for degenerate inputs.
    """

    if (
        not isinstance(left, list)
        or not isinstance(right, list)
        or not left
        or len(left) != len(right)
    ):
        return None

    dot = 0.0
    norm_left = 0.0
    norm_right = 0.0

    for a, b in zip(left, right):
        dot += a * b
        norm_left += a * a
        norm_right += b * b

    if norm_left <= 0.0 or norm_right <= 0.0:
        return None

    return dot / (norm_left**0.5 * norm_right**0.5)
