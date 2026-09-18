import pytest

from app.alltalk_voice_catalog import (
    AllTalkVoiceCatalog,
)
from app.voice_catalog import (
    AvailableVoice,
    VoiceCatalogUnavailable,
)


class FakeResponse:
    def __init__(
        self,
        payload,
    ):
        self.payload = payload

    def raise_for_status(
        self,
    ):
        return None

    def json(
        self,
    ):
        return self.payload


def fake_get_for(
    payload,
):
    def fake_get(
        url,
        *,
        timeout,
    ):
        assert (
            url
            == "http://speech.test/api/voices"
        )

        assert timeout == 10.0

        return FakeResponse(
            payload
        )

    return fake_get


def test_alltalk_catalog_maps_installed_voices():
    catalog = AllTalkVoiceCatalog(
        "http://speech.test/api/voices",
        get=fake_get_for(
            {
                "status": "success",
                "voices": [
                    "female_01.wav",
                    "Ava.wav",
                ],
            }
        ),
    )

    assert catalog.list_voices() == (
        AvailableVoice(
            provider_id="alltalk",
            voice_id="female_01.wav",
            display_name="female 01",
        ),
        AvailableVoice(
            provider_id="alltalk",
            voice_id="Ava.wav",
            display_name="Ava",
        ),
    )


def test_alltalk_catalog_rejects_failed_status():
    catalog = AllTalkVoiceCatalog(
        "http://speech.test/api/voices",
        get=fake_get_for(
            {
                "status": "error",
                "voices": [],
            }
        ),
    )

    with pytest.raises(
        VoiceCatalogUnavailable,
        match="did not report success",
    ):
        catalog.list_voices()


def test_alltalk_catalog_rejects_paths():
    catalog = AllTalkVoiceCatalog(
        "http://speech.test/api/voices",
        get=fake_get_for(
            {
                "status": "success",
                "voices": [
                    "../voice.wav",
                ],
            }
        ),
    )

    with pytest.raises(
        VoiceCatalogUnavailable,
        match="must not contain paths",
    ):
        catalog.list_voices()


def test_alltalk_catalog_rejects_duplicate_ids():
    catalog = AllTalkVoiceCatalog(
        "http://speech.test/api/voices",
        get=fake_get_for(
            {
                "status": "success",
                "voices": [
                    "voice.wav",
                    "voice.wav",
                ],
            }
        ),
    )

    with pytest.raises(
        VoiceCatalogUnavailable,
        match="duplicate",
    ):
        catalog.list_voices()
