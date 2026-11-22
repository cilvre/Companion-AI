"""Punch #39: per-companion image identity.

Parsing, overlay merge, prompt threading, LoRA listing, and the
friendly refusals that keep a companion from rendering as someone
else.
"""

import json
import tempfile
from pathlib import Path

import pytest

from app.companion import (
    ImageIdentity,
    _parse_image_identity,
    effective_image_identity,
    image_identity_overlay_path,
    read_image_identity_overlay,
    write_image_identity_overlay,
)
from app.image_generation.comfyui import (
    ComfyUIConfig,
    ComfyUIProvider,
)
from app.image_generation.templates import compose_prompt


class TestParseImageIdentity:
    def test_absent_block_is_none(self):
        assert _parse_image_identity({}) is None

    def test_full_block(self):
        identity = _parse_image_identity(
            {
                "lora": "ava_v1.safetensors",
                "trigger": "Ava Woman",
                "strength": 0.85,
                "hair": "platinum blonde hair",
                "wardrobe": "black leather jacket",
            }
        )
        assert identity == ImageIdentity(
            lora="ava_v1.safetensors",
            trigger="ava woman",
            strength=0.85,
            hair="platinum blonde hair",
            wardrobe="black leather jacket",
        )

    def test_lora_and_trigger_are_both_required(self):
        with pytest.raises(ValueError):
            _parse_image_identity({"lora": "x.safetensors"})
        with pytest.raises(ValueError):
            _parse_image_identity({"trigger": "x woman"})

    def test_strength_bounds(self):
        with pytest.raises(ValueError):
            _parse_image_identity(
                {"lora": "x", "trigger": "t", "strength": 9}
            )
        with pytest.raises(ValueError):
            _parse_image_identity(
                {"lora": "x", "trigger": "t", "strength": -0.1}
            )
        with pytest.raises(ValueError):
            _parse_image_identity(
                {"lora": "x", "trigger": "t", "strength": "high"}
            )


class TestOverlay:
    def test_roundtrip_and_clear(self):
        with tempfile.TemporaryDirectory() as raw:
            data_dir = Path(raw)
            write_image_identity_overlay(
                data_dir,
                {
                    "lora": "v.safetensors",
                    "trigger": "ava woman",
                    "strength": 0.9,
                },
            )
            assert read_image_identity_overlay(data_dir) == {
                "lora": "v.safetensors",
                "trigger": "ava woman",
                "strength": 0.9,
            }
            write_image_identity_overlay(data_dir, None)
            assert read_image_identity_overlay(data_dir) is None
            assert not image_identity_overlay_path(data_dir).exists()

    def test_empty_values_are_dropped(self):
        with tempfile.TemporaryDirectory() as raw:
            data_dir = Path(raw)
            write_image_identity_overlay(
                data_dir,
                {"lora": "v.safetensors", "trigger": "t", "hair": "  "},
            )
            overlay = read_image_identity_overlay(data_dir)
            assert "hair" not in overlay

    def test_corrupt_overlay_reads_as_absent(self):
        with tempfile.TemporaryDirectory() as raw:
            data_dir = Path(raw)
            image_identity_overlay_path(data_dir).write_text(
                "not [ valid toml", encoding="utf-8"
            )
            assert read_image_identity_overlay(data_dir) is None

    def test_effective_identity_merges_live(self):
        with tempfile.TemporaryDirectory() as raw:
            data_dir = Path(raw)
            base = ImageIdentity(
                lora="def.safetensors",
                trigger="def trigger",
                strength=0.7,
            )
            profile = type(
                "P", (), {"image_identity": base, "data_dir": data_dir}
            )()

            assert effective_image_identity(profile) is base

            write_image_identity_overlay(
                data_dir, {"strength": 0.95, "hair": "platinum"}
            )
            merged = effective_image_identity(profile)
            assert merged.lora == "def.safetensors"
            assert merged.strength == 0.95
            assert merged.hair == "platinum"

    def test_effective_identity_overlay_alone(self):
        with tempfile.TemporaryDirectory() as raw:
            data_dir = Path(raw)
            profile = type(
                "P", (), {"image_identity": None, "data_dir": data_dir}
            )()
            assert effective_image_identity(profile) is None
            write_image_identity_overlay(
                data_dir, {"lora": "v.safetensors", "trigger": "val"}
            )
            assert effective_image_identity(profile).lora == "v.safetensors"


class TestComposePromptIdentity:
    def test_identity_trigger_replaces_default(self):
        identity = ImageIdentity(lora="x", trigger="ava woman")
        prompt = compose_prompt(identity=identity)
        assert prompt.startswith("ava woman,")
        assert "vlnry woman" not in prompt

    def test_identity_hair_replaces_default(self):
        identity = ImageIdentity(
            lora="x",
            trigger="ava woman",
            hair="platinum blonde hair in a low ponytail",
        )
        prompt = compose_prompt(identity=identity)
        assert "platinum blonde hair in a low ponytail" in prompt
        assert "messy bun" not in prompt

    def test_explicit_slot_beats_identity_default(self):
        identity = ImageIdentity(
            lora="x", trigger="ava woman", hair="platinum hair"
        )
        prompt = compose_prompt(identity=identity, hair="red braids")
        assert "red braids" in prompt
        assert "platinum" not in prompt

    def test_description_route_gets_identity_trigger(self):
        identity = ImageIdentity(lora="x", trigger="ava woman")
        prompt = compose_prompt(
            "sitting on a bench", identity=identity
        )
        assert prompt == "ava woman, sitting on a bench"

    def test_no_identity_keeps_module_fallback(self):
        prompt = compose_prompt()
        assert prompt.startswith("vlnry woman,")
        assert "messy bun" in prompt


class ScriptedListingTransport:
    def __init__(self, payload, status=200):
        self.payload = payload
        self.status = status

    def get(self, url):
        return (self.status, json.dumps(self.payload).encode("utf-8"))


def _provider(transport):
    config = ComfyUIConfig(
        endpoint="http://images.test:8189",
        workflow_mode="qwen-image-v1",
        unet="u",
        clip="c",
        vae="v",
    )
    return ComfyUIProvider(config, transport=transport)


class TestListLoras:
    def test_parses_object_info_listing(self):
        transport = ScriptedListingTransport(
            {
                "LoraLoader": {
                    "input": {
                        "required": {
                            "lora_name": [
                                ["a.safetensors", "b.safetensors"],
                                {},
                            ]
                        }
                    }
                }
            }
        )
        assert _provider(transport).list_loras() == [
            "a.safetensors",
            "b.safetensors",
        ]

    def test_bad_status_raises(self):
        from app.image_generation.contract import ImageContractError

        transport = ScriptedListingTransport({}, status=500)
        with pytest.raises(ImageContractError):
            _provider(transport).list_loras()

    def test_bad_shape_raises(self):
        from app.image_generation.contract import ImageContractError

        transport = ScriptedListingTransport({"LoraLoader": {}})
        with pytest.raises(ImageContractError):
            _provider(transport).list_loras()
