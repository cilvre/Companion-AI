import pytest

from harness.runner import Harness


@pytest.fixture
def harness():
    # _validate_role_changes does not depend on initialized
    # Harness state, so avoid filesystem/Git setup here.
    return Harness.__new__(Harness)


@pytest.mark.parametrize(
    ("role", "artifact"),
    [
        ("ORCHESTRATOR", ".orchestrator/plan.md"),
        ("CODER", ".orchestrator/implementation.md"),
        ("REPAIR_CODER", ".orchestrator/implementation.md"),
        ("REVIEWER", ".orchestrator/review.md"),
    ],
)
def test_role_requires_fresh_artifact(
    harness,
    role,
    artifact,
):
    with pytest.raises(
        RuntimeError,
        match="did not update required artifact",
    ):
        harness._validate_role_changes(
            role,
            set(),
        )

    harness._validate_role_changes(
        role,
        {artifact},
    )


def test_coder_source_change_without_report_fails(harness):
    with pytest.raises(
        RuntimeError,
        match="did not update required artifact",
    ):
        harness._validate_role_changes(
            "CODER",
            {"app/example.py"},
        )


def test_coder_source_and_report_are_allowed(harness):
    harness._validate_role_changes(
        "CODER",
        {
            "app/example.py",
            ".orchestrator/implementation.md",
        },
    )


def test_harness_owned_changes_do_not_satisfy_artifact_contract(
    harness,
):
    with pytest.raises(
        RuntimeError,
        match="did not update required artifact",
    ):
        harness._validate_role_changes(
            "CODER",
            {
                ".orchestrator/status.json",
                ".orchestrator/logs/coder.log",
            },
        )
