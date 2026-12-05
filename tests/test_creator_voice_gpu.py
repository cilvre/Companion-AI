"""Tests for the VoiceDesign subflow GPU swap coordinator and triggers."""

import json
import subprocess
import time

import pytest

import app.companion_chooser as chooser
from app.creator.section_synthesis import SectionSynthesisResult
from app.creator.synthesis import (
    SynthesisReadiness,
    SynthesisReadinessFailureKind,
)
from app.creator_voice_gpu import (
    CreatorVoiceGpuSwapError,
    CreatorVoiceGpuSwapCoordinator,
    swap_config,
)


class MinimalSynthesisBackend:
    """Satisfies SynthesisReadinessBackend + SectionSynthesisBackend."""

    def __init__(self):
        self.synthesis_calls = []

    def check_readiness(self):
        return SynthesisReadiness(
            ready=True,
            requested_model="test-model",
            reported_model="test-model",
            elapsed_seconds=0.01,
        )

    def synthesize_section(self, request):
        self.synthesis_calls.append(request.output)
        return SectionSynthesisResult(
            output=request.output,
            text="Generated section.",
        )


def _completed(returncode=0, stderr=""):
    return subprocess.CompletedProcess(
        args=["cmd"], returncode=returncode, stdout="", stderr=stderr
    )


class FakeCoordinator:
    def __init__(self, resident=False, fail_swap=False):
        self.calls = []
        self._resident = resident
        self.fail_swap = fail_swap

    def is_design_resident(self):
        return self._resident

    def swap(self, direction, progress_callback=None):
        self.calls.append(direction)
        if self.fail_swap:
            raise CreatorVoiceGpuSwapError("swap boom")
        self._resident = direction == "to-design"


class TestSwapConfig:
    def test_absent_command_is_off(self):
        assert swap_config({}) is None
        assert swap_config({"endpoint_url": "x"}) is None
        assert swap_config(None) is None

    def test_defaults(self, tmp_path):
        cfg = swap_config({"swap_command": ["swap.sh"]})
        assert cfg["swap_command"] == ["swap.sh"]
        assert cfg["swap_timeout_seconds"] == 300.0
        assert cfg["swap_marker_path"].endswith("voice_design_gpu.json")

    def test_bad_command_rejected(self):
        with pytest.raises(ValueError, match="swap_command"):
            swap_config({"swap_command": "swap.sh"})
        with pytest.raises(ValueError, match="swap_command"):
            swap_config({"swap_command": []})

    def test_bad_timeout_rejected(self):
        with pytest.raises(ValueError, match="swap_timeout_seconds"):
            swap_config(
                {"swap_command": ["s"], "swap_timeout_seconds": 0}
            )


class TestCoordinator:
    def _coord(self, tmp_path, run=None):
        marker = tmp_path / "state" / "marker.json"
        return CreatorVoiceGpuSwapCoordinator(
            config={
                "swap_command": ["swap.sh"],
                "swap_marker_path": str(marker),
            },
            subprocess_run=run or (lambda *a, **k: _completed()),
        ), marker

    def test_swap_to_design_writes_marker(self, tmp_path):
        coord, marker = self._coord(tmp_path)
        assert not coord.is_design_resident()
        coord.swap("to-design")
        assert coord.is_design_resident()
        payload = json.loads(marker.read_text())
        assert payload["resident"] == "design"

    def test_swap_to_runtime_clears_marker(self, tmp_path):
        coord, marker = self._coord(tmp_path)
        coord.swap("to-design")
        coord.swap("to-runtime")
        assert not coord.is_design_resident()
        assert not marker.exists()

    def test_direction_passed_as_argv(self, tmp_path):
        seen = {}

        def run(argv, **kwargs):
            seen["argv"] = argv
            return _completed()

        coord, _ = self._coord(tmp_path, run=run)
        coord.swap("to-design")
        assert seen["argv"][:4] == [
            "swap.sh",
            "--direction",
            "to-design",
        ]

    def test_failed_swap_keeps_marker_for_retry(self, tmp_path):
        coord, marker = self._coord(
            tmp_path, run=lambda *a, **k: _completed(1, "boom")
        )
        with pytest.raises(CreatorVoiceGpuSwapError, match="boom"):
            coord.swap("to-design")
        # Marker stays: reconciliation must still try to restore runtime.
        assert coord.is_design_resident()

    def test_reconcile_noop_without_marker(self, tmp_path):
        coord, _ = self._coord(tmp_path)
        assert coord.reconcile() is False

    def test_reconcile_swaps_back_with_marker(self, tmp_path):
        coord, _ = self._coord(tmp_path)
        coord.swap("to-design")
        assert coord.reconcile() is True
        assert not coord.is_design_resident()

    def test_bad_direction_rejected(self, tmp_path):
        coord, _ = self._coord(tmp_path)
        with pytest.raises(ValueError):
            coord.swap("sideways")


def _chooser_with_swap(coordinator):
    backend = MinimalSynthesisBackend()
    state = chooser.CompanionChooserState(
        [],
        synthesis_backend=backend,
        creator_voice_gpu_swap=coordinator,
    )
    return state


def _wait_for(predicate, timeout=5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return predicate()


class TestChooserTriggers:
    def test_none_coordinator_is_inert(self):
        state = chooser.CompanionChooserState(
            [],
            synthesis_backend=MinimalSynthesisBackend(),
        )
        state.creator_gpu_swap_back_if_needed()
        assert state.reconcile_creator_gpu_swap() is False

    def test_entering_design_swaps_to_design(self):
        fake = FakeCoordinator()
        state = _chooser_with_swap(fake)
        # String and enum forms both reach the same trigger value.
        state._trigger_voice_setup_gpu_swap("design")
        assert _wait_for(lambda: fake.calls == ["to-design"])

    def test_entering_design_accepts_enum_flow(self):
        from app.creator.voice_workspace import CreatorVoiceSetupFlow

        fake = FakeCoordinator()
        state = _chooser_with_swap(fake)
        state._trigger_voice_setup_gpu_swap(
            CreatorVoiceSetupFlow.DESIGN
        )
        assert _wait_for(lambda: fake.calls == ["to-design"])

    def test_leaving_design_swaps_back(self):
        fake = FakeCoordinator(resident=True)
        state = _chooser_with_swap(fake)
        state._trigger_voice_setup_gpu_swap(None)
        assert _wait_for(lambda: fake.calls == ["to-runtime"])
        assert _wait_for(lambda: not fake.is_design_resident())

    def test_switching_to_clone_swaps_back(self):
        fake = FakeCoordinator(resident=True)
        state = _chooser_with_swap(fake)
        state._trigger_voice_setup_gpu_swap("clone")
        assert _wait_for(lambda: fake.calls == ["to-runtime"])

    def test_entering_clone_does_not_swap(self):
        fake = FakeCoordinator()
        state = _chooser_with_swap(fake)
        state._trigger_voice_setup_gpu_swap("clone")
        time.sleep(0.2)
        assert fake.calls == []

    def test_swap_back_only_when_resident(self):
        fake = FakeCoordinator(resident=False)
        state = _chooser_with_swap(fake)
        state.creator_gpu_swap_back_if_needed()
        time.sleep(0.2)
        assert fake.calls == []

    def test_failed_swap_back_is_swallowed(self):
        fake = FakeCoordinator(resident=True, fail_swap=True)
        state = _chooser_with_swap(fake)
        state.creator_gpu_swap_back_if_needed()
        assert _wait_for(lambda: fake.calls == ["to-runtime"])

    def test_reconcile_delegates(self, tmp_path):
        marker = tmp_path / "m.json"
        coord = CreatorVoiceGpuSwapCoordinator(
            config={
                "swap_command": ["swap.sh"],
                "swap_marker_path": str(marker),
            },
            subprocess_run=lambda *a, **k: _completed(),
        )
        state = _chooser_with_swap(coord)
        coord.swap("to-design")
        assert state.reconcile_creator_gpu_swap() is True
        assert not coord.is_design_resident()

    def test_gpu_swap_kwarg_type_validation(self):
        with pytest.raises(TypeError, match="creator_voice_gpu_swap"):
            chooser.CompanionChooserState(
                [],
                synthesis_backend=MinimalSynthesisBackend(),
                creator_voice_gpu_swap=object(),
            )


class TestWebStateSwapMarkers:
    def _web_state(self):
        state = _chooser_with_swap(FakeCoordinator())
        state.start_creator()
        web = state.creator_state()

        def gpu_swap():
            return (
                web.serialized_state()["voice_setup"]["gpu_swap"]
            )

        return web, gpu_swap

    def test_begin_record_end_cycle(self):
        web, gpu_swap = self._web_state()
        assert gpu_swap() is None
        web.begin_voice_design_swap("to-design")
        web.record_voice_design_stage("starting_design")
        assert gpu_swap() == {
            "direction": "to-design",
            "stage": "starting_design",
            "failed": False,
        }
        web.end_voice_design_swap()
        assert gpu_swap() is None

    def test_record_ignored_without_begin(self):
        web, gpu_swap = self._web_state()
        web.record_voice_design_stage("extracting")
        assert gpu_swap() is None

    def test_failed_marker_lingers(self):
        web, gpu_swap = self._web_state()
        web.begin_voice_design_swap("to-runtime")
        web.end_voice_design_swap(failed=True)
        payload = gpu_swap()
        assert payload["failed"] is True
        assert payload["stage"] is None

    def test_end_without_begin_is_noop(self):
        web, gpu_swap = self._web_state()
        web.end_voice_design_swap(failed=True)
        assert gpu_swap() is None


class TestSwapScriptFailureRollback:
    """G #12 finding: the to-design swap stops the runtime speech
    service before starting VoiceDesign. If VoiceDesign never becomes
    healthy, the script must restart the runtime TTS before failing -
    otherwise the user is left with no speech at all while the banner
    claims 'Speech is still available'."""

    SCRIPT = "scripts/run-voice-design-swap.sh"

    def test_to_design_failure_rolls_back_to_runtime_tts(self):
        from pathlib import Path

        source = Path(self.SCRIPT).read_text(encoding="utf-8")
        # Locate the to-design health-wait failure branch.
        branch = source.split(
            'if ! wait_healthy "$DESIGN_HEALTH_URL"; then', 1
        )
        assert len(branch) == 2, "to-design health-wait branch missing"
        failure_body = branch[1].split("fi", 1)[0]
        # Rollback must restart the runtime TTS before exiting 1.
        assert "run-tts.sh" in failure_body
        assert "exit 1" in failure_body

    def test_to_runtime_failure_leaves_design_stopped(self):
        from pathlib import Path

        source = Path(self.SCRIPT).read_text(encoding="utf-8")
        branch = source.split(
            'if ! wait_healthy "$TTS_HEALTH_URL"; then', 1
        )
        assert len(branch) == 2, "to-runtime health-wait branch missing"
        failure_body = branch[1].split("fi", 1)[0]
        # No rollback here by design: the marker stays set so startup
        # reconciliation retries the swap-back.
        assert "run-voice-design.sh" not in failure_body
