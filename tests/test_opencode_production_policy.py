import inspect

from harness.backends.opencode import (
    OpenCodeEventParser,
    run_opencode_agent,
)


def test_parser_legacy_guards_remain_available_for_isolated_tests(
    tmp_path,
):
    parser = OpenCodeEventParser(
        role="CODER",
        root=tmp_path,
    )

    assert parser._progress_guard is not None
    assert parser._checkpoint_guard is not None


def test_production_backend_defaults_legacy_guards_off():
    signature = inspect.signature(
        run_opencode_agent
    )

    assert (
        signature.parameters[
            "enable_progress_guard"
        ].default
        is False
    )

    assert (
        signature.parameters[
            "enable_checkpoint_guard"
        ].default
        is False
    )


def test_production_backend_uses_requested_guard_settings():
    source = inspect.getsource(
        run_opencode_agent
    )

    assert (
        "enable_progress_guard=("
        in source
    )

    assert (
        "enable_checkpoint_guard=("
        in source
    )


def test_production_backend_no_longer_injects_repair_snapshots():
    source = inspect.getsource(
        run_opencode_agent
    )

    assert (
        "append_repair_target_context("
        not in source
    )

    assert "prompt=prompt," in source
    assert "prompt=effective_prompt," not in source
