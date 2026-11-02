"""ArcFace identity quality gate (identity design D5).

An optional, flag-only quality signal: a generated image's face is
compared against the canon reference set via ArcFace embedding
cosine similarity. Below-threshold images still land in the gallery;
they are only flagged in provenance. Nothing here blocks or deletes.

The embedder is injectable so tests are deterministic and the runtime
degrades gracefully: when insightface/onnxruntime are not installed
on the companion host, the gate reports "unavailable" instead of
failing generation. Per identity research, InsightFace must run with
provider=CPU on this stack (onnxruntime ROCm EP deprecated; CPU cost
is negligible).
"""

from dataclasses import dataclass

from app.image_generation.contract import ImageContractError


DEFAULT_ARCFACE_THRESHOLD = 0.55

# Gate outcomes: "pass", "flag" (below threshold), "unavailable"
# (no embedder / no face found / no canon set). Flag-only policy:
# every outcome is informational.
GATE_PASS = "pass"
GATE_FLAG = "flag"
GATE_UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class IdentityGateResult:
    """Outcome of one identity gate evaluation, for provenance."""

    outcome: str
    score: float | None = None
    reason: str = ""

    def as_dict(self):
        return {
            "outcome": self.outcome,
            "score": self.score,
            "reason": self.reason,
        }


def cosine_similarity(vec_a, vec_b):
    """Cosine similarity between two equal-length numeric vectors."""

    if len(vec_a) != len(vec_b):
        raise ImageContractError(
            "embedding dimensions do not match"
        )

    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = sum(a * a for a in vec_a) ** 0.5
    norm_b = sum(b * b for b in vec_b) ** 0.5

    if norm_a == 0 or norm_b == 0:
        return 0.0

    return dot / (norm_a * norm_b)


class ArcFaceGate:
    """Cosine-similarity identity gate against a canon embedding set.

    ``embedder`` maps image bytes -> embedding (sequence of floats)
    or None when no face is found. The default embedder lazily tries
    insightface on CPU and reports unavailable when it is missing.
    """

    def __init__(self, embedder=None, threshold=DEFAULT_ARCFACE_THRESHOLD):
        if embedder is not None and not callable(embedder):
            raise ImageContractError("embedder must be callable or None")

        if (
            isinstance(threshold, bool)
            or not isinstance(threshold, (int, float))
            or not -1.0 <= float(threshold) <= 1.0
        ):
            raise ImageContractError(
                "threshold must be a number between -1.0 and 1.0"
            )

        self._embedder = embedder
        self.threshold = float(threshold)

    def _default_embedder(self):
        """Lazy CPU InsightFace embedder; None when unavailable."""

        try:
            import insightface  # type: ignore
            import numpy as np  # type: ignore
        except ImportError:
            return None

        app = insightface.app.FaceAnalysis(
            name="buffalo_l", allowed_modules=["detection", "recognition"]
        )
        app.prepare(ctx_id=-1, det_size=(640, 640))  # ctx_id=-1 => CPU

        def embed(data):
            import cv2  # type: ignore
            import numpy as np  # type: ignore

            array = np.frombuffer(data, dtype=np.uint8)
            image = cv2.imdecode(array, cv2.IMREAD_COLOR)
            if image is None:
                return None
            faces = app.get(image)
            if not faces:
                return None
            # Largest face wins (primary subject).
            face = max(
                faces,
                key=lambda f: (f.bbox[2] - f.bbox[0]) * (f.bbox[3] - f.bbox[1]),
            )
            return tuple(float(x) for x in face.normed_embedding)

        return embed

    def evaluate(self, image_bytes, canon_embeddings):
        """Compare one generated image against canon embeddings.

        Returns an IdentityGateResult. Never raises for low scores —
        flag-only policy (D5).
        """

        if not canon_embeddings:
            return IdentityGateResult(
                GATE_UNAVAILABLE, reason="no canon embeddings"
            )

        embedder = self._embedder or self._default_embedder()

        if embedder is None:
            return IdentityGateResult(
                GATE_UNAVAILABLE,
                reason="identity embedder unavailable",
            )

        try:
            embedding = embedder(image_bytes)
        except Exception as exc:  # embedder runtime errors are flags
            return IdentityGateResult(
                GATE_UNAVAILABLE,
                reason=f"embedder error: {type(exc).__name__}",
            )

        if embedding is None:
            return IdentityGateResult(
                GATE_UNAVAILABLE, reason="no face detected"
            )

        best = None
        for canon in canon_embeddings:
            score = cosine_similarity(tuple(embedding), tuple(canon))
            if best is None or score > best:
                best = score

        if best >= self.threshold:
            return IdentityGateResult(GATE_PASS, score=best)

        return IdentityGateResult(
            GATE_FLAG,
            score=best,
            reason=f"below threshold {self.threshold}",
        )
