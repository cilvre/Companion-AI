"""Deterministic tests for the image generation contract and
durable artifact foundations (increment 1: no provider, no network).
"""

from datetime import datetime, timezone

import pytest

from app.image_generation import (
    CompanionGallery,
    ImageArtifactError,
    ImageArtifactStore,
    ImageContractError,
    ImageJob,
    ImageProvenance,
    ImageRequest,
    ImageSize,
    ProviderCapabilities,
    validate_request,
)


PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
JPEG_MAGIC = b"\xff\xd8\xff"


def png_bytes(payload=b"fake-image-body"):
    return PNG_MAGIC + payload


def jpeg_bytes(payload=b"fake-jpeg-body"):
    return JPEG_MAGIC + payload


def make_request(**overrides):
    values = {
        "companion_id": "test-companion",
        "prompt": "a quiet morning by the window",
        "size": ImageSize(1024, 1024),
    }
    values.update(overrides)
    return ImageRequest(**values)


def make_capabilities(**overrides):
    values = {
        "provider_id": "comfyui-bazzite",
        "endpoint": "http://192.168.1.50:8188",
        "supported_sizes": (ImageSize(1024, 1024),),
    }
    values.update(overrides)
    return ProviderCapabilities(**values)


def make_provenance(**overrides):
    values = {
        "provider_id": "comfyui-bazzite",
        "model": "sdxl-base",
        "workflow_version": "v1",
        "prompt": "a quiet morning by the window",
    }
    values.update(overrides)
    return ImageProvenance(**values)


# --- ImageSize ---------------------------------------------------------


def test_image_size_requires_positive_integers():
    ImageSize(1, 1)

    for bad in (0, -1, True, "10", 1.5, None):
        with pytest.raises(ImageContractError):
            ImageSize(bad, 1024)
        with pytest.raises(ImageContractError):
            ImageSize(1024, bad)


# --- ImageRequest ------------------------------------------------------


def test_image_request_requires_companion_prompt_and_size():
    make_request()

    with pytest.raises(ImageContractError):
        make_request(companion_id="  ")

    with pytest.raises(ImageContractError):
        make_request(prompt="")

    with pytest.raises(ImageContractError):
        make_request(size="1024x1024")


def test_image_request_reference_images_must_be_clean_tuple():
    make_request(reference_images=("artifact-1",))

    with pytest.raises(ImageContractError):
        make_request(reference_images=["artifact-1"])

    with pytest.raises(ImageContractError):
        make_request(reference_images=("",))

    with pytest.raises(ImageContractError):
        make_request(reference_images=("ok", ""))

    with pytest.raises(ImageContractError):
        make_request(
            reference_images=tuple(f"a-{index}" for index in range(9))
        )


def test_image_request_presentation_state_and_seed():
    make_request(presentation_state="warm_happy", seed=4404)

    with pytest.raises(ImageContractError):
        make_request(presentation_state=7)

    with pytest.raises(ImageContractError):
        make_request(seed=-1)

    with pytest.raises(ImageContractError):
        make_request(seed=True)


# --- ProviderCapabilities ---------------------------------------------


def test_capabilities_require_declared_endpoint_and_sizes():
    make_capabilities()

    with pytest.raises(ImageContractError):
        make_capabilities(endpoint="  ")

    with pytest.raises(ImageContractError):
        make_capabilities(supported_sizes=())

    with pytest.raises(ImageContractError):
        make_capabilities(supported_sizes=("1024",))


def test_capabilities_reference_image_consistency():
    make_capabilities(
        supports_reference_images=True,
        max_reference_images=4,
    )

    # Declaring support without capacity is invalid.
    with pytest.raises(ImageContractError):
        make_capabilities(
            supports_reference_images=True,
            max_reference_images=0,
        )


# --- ImageJob state machine -------------------------------------------


def test_job_states_are_validated():
    ImageJob(
        job_id="job-1",
        request=make_request(),
        provider_id="comfyui-bazzite",
        state="queued",
    )

    with pytest.raises(ImageContractError):
        ImageJob(
            job_id="job-1",
            request=make_request(),
            provider_id="comfyui-bazzite",
            state="generating",
        )


def test_failed_job_requires_error_code_and_no_artifact():
    ImageJob(
        job_id="job-1",
        request=make_request(),
        provider_id="comfyui-bazzite",
        state="failed",
        error_code="provider_unreachable",
    )

    with pytest.raises(ImageContractError):
        ImageJob(
            job_id="job-1",
            request=make_request(),
            provider_id="comfyui-bazzite",
            state="failed",
        )

    with pytest.raises(ImageContractError):
        ImageJob(
            job_id="job-1",
            request=make_request(),
            provider_id="comfyui-bazzite",
            state="failed",
            error_code="not_a_real_code",
        )

    with pytest.raises(ImageContractError):
        ImageJob(
            job_id="job-1",
            request=make_request(),
            provider_id="comfyui-bazzite",
            state="failed",
            error_code="timeout",
            artifact_id="artifact-1",
        )


def test_completed_job_requires_artifact_and_rejects_errors():
    ImageJob(
        job_id="job-1",
        request=make_request(),
        provider_id="comfyui-bazzite",
        state="completed",
        artifact_id="artifact-1",
    )

    with pytest.raises(ImageContractError):
        ImageJob(
            job_id="job-1",
            request=make_request(),
            provider_id="comfyui-bazzite",
            state="completed",
        )

    with pytest.raises(ImageContractError):
        ImageJob(
            job_id="job-1",
            request=make_request(),
            provider_id="comfyui-bazzite",
            state="running",
            artifact_id="artifact-1",
        )

    with pytest.raises(ImageContractError):
        ImageJob(
            job_id="job-1",
            request=make_request(),
            provider_id="comfyui-bazzite",
            state="queued",
            error_code="queue_full",
        )


# --- validate_request --------------------------------------------------


def test_validate_request_accepts_compatible_request():
    request = make_request()
    assert validate_request(request, make_capabilities()) is request


def test_validate_request_rejects_unsupported_size():
    request = make_request(size=ImageSize(512, 512))

    with pytest.raises(ImageContractError, match="size"):
        validate_request(request, make_capabilities())


def test_validate_request_rejects_reference_images_when_unsupported():
    request = make_request(reference_images=("artifact-1",))

    with pytest.raises(ImageContractError, match="reference"):
        validate_request(request, make_capabilities())


def test_validate_request_enforces_reference_capacity():
    capabilities = make_capabilities(
        supports_reference_images=True,
        max_reference_images=2,
    )

    validate_request(
        make_request(reference_images=("a", "b")),
        capabilities,
    )

    with pytest.raises(ImageContractError, match="too many"):
        validate_request(
            make_request(reference_images=("a", "b", "c")),
            capabilities,
        )


# --- Artifact store ----------------------------------------------------


def test_store_round_trips_bytes_and_record(tmp_path):
    store = ImageArtifactStore("test-companion", root=tmp_path)

    data = png_bytes()
    record = store.store(
        data=data,
        width=1024,
        height=1024,
        provenance=make_provenance(),
    )

    assert record.format == "png"
    assert record.byte_size == len(data)
    assert record.companion_id == "test-companion"

    loaded = store.load_record(record.artifact_id)
    assert loaded == record
    assert store.read_bytes(record.artifact_id) == data


def test_store_detects_jpeg_format(tmp_path):
    store = ImageArtifactStore("ava", root=tmp_path)

    record = store.store(
        data=jpeg_bytes(),
        width=512,
        height=768,
        provenance=make_provenance(),
    )

    assert record.format == "jpg"
    assert record.filename.endswith(".jpg")


def test_store_rejects_invalid_payloads(tmp_path):
    store = ImageArtifactStore("ava", root=tmp_path)

    with pytest.raises(ImageArtifactError):
        store.store(
            data=b"",
            width=10,
            height=10,
            provenance=make_provenance(),
        )

    with pytest.raises(ImageArtifactError):
        store.store(
            data=b"not an image at all",
            width=10,
            height=10,
            provenance=make_provenance(),
        )

    with pytest.raises(ImageArtifactError):
        store.store(
            data="png bytes as text",
            width=10,
            height=10,
            provenance=make_provenance(),
        )

    with pytest.raises(ImageArtifactError):
        store.store(
            data=png_bytes(),
            width=0,
            height=10,
            provenance=make_provenance(),
        )


def test_store_rejects_duplicate_artifact_id(tmp_path):
    store = ImageArtifactStore("ava", root=tmp_path)

    store.store(
        data=png_bytes(),
        width=10,
        height=10,
        provenance=make_provenance(),
        artifact_id="fixed-id",
    )

    with pytest.raises(ImageArtifactError):
        store.store(
            data=png_bytes(b"other"),
            width=10,
            height=10,
            provenance=make_provenance(),
            artifact_id="fixed-id",
        )


def test_load_record_detects_tampered_bytes(tmp_path):
    store = ImageArtifactStore("ava", root=tmp_path)

    record = store.store(
        data=png_bytes(),
        width=10,
        height=10,
        provenance=make_provenance(),
    )

    image_path = tmp_path / "images" / record.filename
    image_path.write_bytes(png_bytes(b"tampered"))

    with pytest.raises(ImageArtifactError, match="do not match"):
        store.load_record(record.artifact_id)


def test_load_record_detects_missing_bytes(tmp_path):
    store = ImageArtifactStore("ava", root=tmp_path)

    record = store.store(
        data=png_bytes(),
        width=10,
        height=10,
        provenance=make_provenance(),
    )

    (tmp_path / "images" / record.filename).unlink()

    with pytest.raises(ImageArtifactError, match="missing bytes"):
        store.load_record(record.artifact_id)


def test_list_artifacts_is_newest_first(tmp_path):
    store = ImageArtifactStore("ava", root=tmp_path)

    base = datetime(2026, 10, 26, 12, 0, tzinfo=timezone.utc)

    first = store.store(
        data=png_bytes(b"one"),
        width=10,
        height=10,
        provenance=make_provenance(),
        created_at=base,
    )
    second = store.store(
        data=png_bytes(b"two"),
        width=10,
        height=10,
        provenance=make_provenance(),
        created_at=base.replace(minute=5),
    )

    listed = store.list_artifacts()

    assert [artifact.artifact_id for artifact in listed] == [
        second.artifact_id,
        first.artifact_id,
    ]


def test_list_artifacts_on_missing_directory_is_empty(tmp_path):
    store = ImageArtifactStore("ava", root=tmp_path / "nothing")

    assert store.list_artifacts() == ()


def test_delete_removes_bytes_and_record(tmp_path):
    store = ImageArtifactStore("ava", root=tmp_path)

    record = store.store(
        data=png_bytes(),
        width=10,
        height=10,
        provenance=make_provenance(),
    )

    assert store.delete(record.artifact_id) is True
    assert store.load_record(record.artifact_id) is None
    assert store.read_bytes(record.artifact_id) is None
    assert store.delete(record.artifact_id) is False


# --- CompanionGallery --------------------------------------------------


def test_gallery_stores_lists_and_deletes(tmp_path):
    gallery = CompanionGallery("test-companion", root=tmp_path)

    record = gallery.store_image(
        data=png_bytes(),
        width=1024,
        height=1024,
        provenance=make_provenance(),
    )

    listed = gallery.list_images()
    assert [item.artifact_id for item in listed] == [
        record.artifact_id
    ]

    assert gallery.get_image(record.artifact_id) == record
    assert gallery.read_image_bytes(record.artifact_id) == png_bytes()

    assert gallery.delete_image(record.artifact_id) is True
    assert gallery.list_images() == ()


def test_galleries_are_isolated_per_companion(tmp_path):
    first = CompanionGallery(
        "test-companion", root=tmp_path / "first"
    )
    other = CompanionGallery(
        "other-companion", root=tmp_path / "other"
    )

    record = first.store_image(
        data=png_bytes(),
        width=10,
        height=10,
        provenance=make_provenance(),
    )

    assert first.list_images()
    assert other.list_images() == ()
    assert other.get_image(record.artifact_id) is None
