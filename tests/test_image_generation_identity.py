"""Increment 4a identity plumbing tests: uploads, canon, gate, identity mode."""

import json

import pytest

from app.image_generation.canon import (
    CanonImage,
    CanonSet,
    CanonSetError,
    MAX_CANON_IMAGES,
)
from app.image_generation.comfyui import (
    IDENTITY_WORKFLOW_VERSION,
    ComfyUIConfig,
    ComfyUIProvider,
)
from app.image_generation.contract import (
    ImageContractError,
    ImageRequest,
    ImageSize,
)
from app.image_generation.identity_gate import (
    GATE_FLAG,
    GATE_PASS,
    GATE_UNAVAILABLE,
    ArcFaceGate,
    DEFAULT_ARCFACE_THRESHOLD,
    cosine_similarity,
)
from app.image_generation.uploads import (
    resolve_reference_images,
    upload_reference_images,
)


ENDPOINT = "http://comfy.test:8189"

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"0" * 32


class FakeTransport:
    """Scripted transport with multipart support for identity tests."""

    def __init__(self):
        self.post_outcomes = []
        self.multipart_outcomes = []
        self.get_outcomes = []
        self.calls = []

    def post_json(self, url, payload):
        self.calls.append(("POST", url, payload))
        outcome = self.post_outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    def post_multipart(self, url, fields, filename, filedata):
        self.calls.append(("MULTIPART", url, filename, len(filedata)))
        outcome = self.multipart_outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    def get(self, url):
        self.calls.append(("GET", url, None))
        outcome = self.get_outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class FakeStore:
    """Minimal store double: load_record/read_bytes by id."""

    def __init__(self, records):
        self._records = records  # artifact_id -> (filename, bytes)

    def load_record(self, artifact_id):
        entry = self._records.get(artifact_id)
        if entry is None:
            return None

        class Record:
            filename = entry[0]

        return Record()

    def read_bytes(self, artifact_id):
        entry = self._records.get(artifact_id)
        return None if entry is None else entry[1]


def make_request(**overrides):
    payload = {
        "companion_id": "test-companion",
        "prompt": "portrait",
        "size": ImageSize(1024, 1024),
    }
    payload.update(overrides)
    return ImageRequest(**payload)


IDENTITY_TEMPLATE = {
    "1": {
        "class_type": "CheckpointLoaderSimple",
        "inputs": {"ckpt_name": "juggernautXL_ragnarok.safetensors"},
    },
    "2": {"class_type": "CLIPTextEncode", "inputs": {"text": "__PROMPT__"}},
    "3": {
        "class_type": "CLIPTextEncode",
        "inputs": {"text": "__NEGATIVE_PROMPT__"},
    },
    "10": {"class_type": "LoadImage", "inputs": {"image": "__REFERENCE_0__"}},
    "20": {
        "class_type": "KSampler",
        "inputs": {"seed": "__SEED__", "steps": 35},
    },
    "30": {
        "class_type": "InstantIDApply",
        "inputs": {"weight": "__INSTANTID_WEIGHT__"},
    },
    "40": {
        "class_type": "FaceDetailer",
        "inputs": {"denoise": "__FACEDETAILER_DENOISE__"},
    },
}


def identity_config(**overrides):
    payload = {
        "endpoint": ENDPOINT,
        "workflow_mode": IDENTITY_WORKFLOW_VERSION,
        "supports_reference_images": True,
        "max_reference_images": 4,
        "identity_workflow": IDENTITY_TEMPLATE,
    }
    payload.update(overrides)
    return ComfyUIConfig(**payload)


# -- uploads ----------------------------------------------------------


def test_resolve_reference_images_returns_pairs_in_order():
    store = FakeStore(
        {
            "a1": ("one.png", b"AAA"),
            "a2": ("two.png", b"BBB"),
        }
    )

    resolved = resolve_reference_images(store, ("a1", "a2"))

    assert resolved == (("one.png", b"AAA"), ("two.png", b"BBB"))


def test_resolve_reference_images_missing_record_fails_closed():
    store = FakeStore({"a1": ("one.png", b"AAA")})

    with pytest.raises(ImageContractError, match="not found"):
        resolve_reference_images(store, ("a1", "missing"))


def test_resolve_reference_images_missing_bytes_fails_closed():
    store = FakeStore({"a1": ("one.png", None)})

    with pytest.raises(ImageContractError, match="bytes missing"):
        resolve_reference_images(store, ("a1",))


def test_upload_reference_images_returns_names_with_subfolder():
    transport = FakeTransport()
    transport.multipart_outcomes = [
        (200, json.dumps({"name": "one.png", "subfolder": "ref"}).encode()),
        (200, json.dumps({"name": "two.png"}).encode()),
    ]

    names = upload_reference_images(
        transport,
        ENDPOINT,
        (("one.png", b"AAA"), ("two.png", b"BBB")),
    )

    assert names == ("ref/one.png", "two.png")
    assert transport.calls[0][1] == f"{ENDPOINT}/upload/image"


def test_upload_reference_images_rejection_raises():
    transport = FakeTransport()
    transport.multipart_outcomes = [(500, b"boom")]

    with pytest.raises(ImageContractError, match="rejected"):
        upload_reference_images(
            transport, ENDPOINT, (("one.png", b"AAA"),)
        )


# -- canon set ---------------------------------------------------------


def test_canon_add_list_roundtrip(tmp_path):
    canon = CanonSet("test-companion", root=tmp_path)

    entry = canon.add_image(
        data=PNG_BYTES, format="png", source="gallery:art-1"
    )

    entries = canon.list_images()
    assert len(entries) == 1
    assert entries[0].entry_id == entry.entry_id
    assert entries[0].source == "gallery:art-1"
    assert canon.read_bytes(entry.entry_id) == PNG_BYTES


def test_canon_rejects_bad_format_and_empty_bytes(tmp_path):
    canon = CanonSet("test-companion", root=tmp_path)

    with pytest.raises(CanonSetError, match="format"):
        canon.add_image(data=PNG_BYTES, format="webp", source="upload:x")

    with pytest.raises(CanonSetError, match="bytes"):
        canon.add_image(data=b"", format="png", source="upload:x")


def test_canon_enforces_max_size(tmp_path):
    canon = CanonSet("test-companion", root=tmp_path)

    for index in range(MAX_CANON_IMAGES):
        canon.add_image(
            data=PNG_BYTES, format="png", source=f"gallery:{index}"
        )

    with pytest.raises(CanonSetError, match="full"):
        canon.add_image(
            data=PNG_BYTES, format="png", source="gallery:overflow"
        )


def test_canon_remove_and_missing_bytes_detection(tmp_path):
    canon = CanonSet("test-companion", root=tmp_path)
    entry = canon.add_image(
        data=PNG_BYTES, format="png", source="gallery:art-1"
    )

    assert canon.remove_image(entry.entry_id) is True
    assert canon.remove_image(entry.entry_id) is False
    assert canon.list_images() == ()

    entry2 = canon.add_image(
        data=PNG_BYTES, format="png", source="gallery:art-2"
    )
    (tmp_path / "identity" / entry2.filename).unlink()
    with pytest.raises(CanonSetError, match="missing bytes"):
        canon.read_bytes(entry2.entry_id)


def test_canon_resolve_filenames(tmp_path):
    canon = CanonSet("test-companion", root=tmp_path)
    entry = canon.add_image(
        data=PNG_BYTES, format="png", source="gallery:art-1"
    )

    assert canon.resolve_filenames((entry.entry_id,)) == (entry.filename,)

    with pytest.raises(CanonSetError, match="not found"):
        canon.resolve_filenames(("nope",))


# -- identity gate ------------------------------------------------------


def test_cosine_similarity_basic():
    assert cosine_similarity((1.0, 0.0), (1.0, 0.0)) == pytest.approx(1.0)
    assert cosine_similarity((1.0, 0.0), (0.0, 1.0)) == pytest.approx(0.0)

    with pytest.raises(ImageContractError):
        cosine_similarity((1.0,), (1.0, 2.0))


def test_gate_pass_and_flag():
    gate = ArcFaceGate(
        embedder=lambda data: (1.0, 0.0),
        threshold=DEFAULT_ARCFACE_THRESHOLD,
    )

    passed = gate.evaluate(b"img", [(0.99, 0.01), (0.1, 0.9)])
    assert passed.outcome == GATE_PASS
    assert passed.score == pytest.approx(
        cosine_similarity((1.0, 0.0), (0.99, 0.01))
    )

    flagged = gate.evaluate(b"img", [(0.0, 1.0)])
    assert flagged.outcome == GATE_FLAG
    assert "below threshold" in flagged.reason


def test_gate_unavailable_paths():
    assert (
        ArcFaceGate(embedder=lambda d: None).evaluate(b"x", [(1.0)]).outcome
        == GATE_UNAVAILABLE
    )
    assert (
        ArcFaceGate(embedder=lambda d: (1.0,)).evaluate(b"x", ()).outcome
        == GATE_UNAVAILABLE
    )

    def broken(_):
        raise RuntimeError("boom")

    result = ArcFaceGate(embedder=broken).evaluate(b"x", [(1.0)])
    assert result.outcome == GATE_UNAVAILABLE
    assert "embedder error" in result.reason


def test_gate_rejects_bad_threshold():
    with pytest.raises(ImageContractError):
        ArcFaceGate(threshold=2.0)


# -- provider identity mode ---------------------------------------------


def test_identity_capabilities_are_config_driven():
    provider = ComfyUIProvider(identity_config())

    assert provider.capabilities.supports_reference_images is True
    assert provider.capabilities.max_reference_images == 4
    assert provider.workflow_version == IDENTITY_WORKFLOW_VERSION


def test_text2image_mode_still_rejects_refs():
    provider = ComfyUIProvider(ComfyUIConfig(endpoint=ENDPOINT))

    with pytest.raises(ImageContractError, match="reference images"):
        provider.submit(make_request(reference_images=("art-1",)))


def test_identity_mode_requires_template():
    with pytest.raises(ImageContractError, match="identity_workflow"):
        ComfyUIConfig(endpoint=ENDPOINT, workflow_mode=IDENTITY_WORKFLOW_VERSION)


def test_identity_mode_requires_resolver():
    provider = ComfyUIProvider(identity_config())

    with pytest.raises(ImageContractError, match="reference_resolver"):
        provider.submit(make_request(reference_images=("art-1",)))


def test_identity_submit_uploads_and_substitutes():
    transport = FakeTransport()
    transport.multipart_outcomes = [
        (200, json.dumps({"name": "canon.png", "subfolder": ""}).encode())
    ]
    transport.post_outcomes = [
        (200, json.dumps({"prompt_id": "p-1"}).encode())
    ]

    def resolver(ids):
        assert ids == ("art-1",)
        return (("canon.png", PNG_BYTES),)

    provider = ComfyUIProvider(
        identity_config(),
        transport=transport,
        reference_resolver=resolver,
    )

    job = provider.submit(
        make_request(seed=7, reference_images=("art-1",))
    )

    assert job.state == "queued"

    # Upload happened before queueing.
    assert transport.calls[0][0] == "MULTIPART"

    submitted = transport.calls[1][2]["prompt"]
    assert submitted["2"]["inputs"]["text"] == "portrait"
    assert submitted["10"]["inputs"]["image"] == "canon.png"
    assert submitted["20"]["inputs"]["seed"] == 7
    assert submitted["30"]["inputs"]["weight"] == 0.8
    assert submitted["40"]["inputs"]["denoise"] == 0.35


def test_identity_template_unresolved_placeholder_fails_closed():
    template = dict(IDENTITY_TEMPLATE)
    template["50"] = {"class_type": "X", "inputs": {"v": "__REFERENCE_9__"}}

    transport = FakeTransport()
    transport.multipart_outcomes = [
        (200, json.dumps({"name": "canon.png"}).encode())
    ]

    provider = ComfyUIProvider(
        identity_config(identity_workflow=template),
        transport=transport,
        reference_resolver=lambda ids: (("canon.png", PNG_BYTES),),
    )

    with pytest.raises(ImageContractError, match="unresolved placeholder"):
        provider.submit(make_request(reference_images=("art-1",)))

    # Failed before any /prompt queueing.
    assert all(call[1] != f"{ENDPOINT}/prompt" for call in transport.calls)
