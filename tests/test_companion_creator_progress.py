import pytest

from app.creator.flow import (
    CreationStage,
    DEFAULT_CREATION_STAGES,
    QUESTIONNAIRE_STAGE_IDS,
    calculate_creation_progress,
)


def test_default_creation_flow_weights_total_100():
    assert sum(
        stage.weight
        for stage in DEFAULT_CREATION_STAGES
    ) == 100


def test_questionnaire_finishes_at_75_percent():
    questionnaire_weight = sum(
        stage.weight
        for stage in DEFAULT_CREATION_STAGES
        if stage.id in QUESTIONNAIRE_STAGE_IDS
    )

    assert questionnaire_weight == 75


def test_section_and_overall_progress_are_separate():
    progress = calculate_creation_progress(
        DEFAULT_CREATION_STAGES,
        current_stage_id="personality",
        completed_stage_ids={
            "basics",
        },
        section_completed=5,
        section_total=10,
    )

    assert progress.section_percent == 50

    # Basics contributes 6% and halfway through the 14% personality
    # stage contributes another 7%.
    assert progress.overall_percent == 13

    assert progress.stage_number == 2
    assert progress.stage_count == 12


def test_completed_section_is_full_when_revisited():
    progress = calculate_creation_progress(
        DEFAULT_CREATION_STAGES,
        current_stage_id="personality",
        completed_stage_ids={
            "basics",
            "personality",
            "conversation",
        },
        section_completed=1,
        section_total=10,
    )

    assert progress.section_percent == 100

    # Basics 6 + personality 14 + conversation 10. The revisited
    # personality stage counts complete, so its section fraction
    # adds nothing further.
    assert progress.overall_percent == 30


def test_overall_floor_prevents_backwards_jump():
    progress = calculate_creation_progress(
        DEFAULT_CREATION_STAGES,
        current_stage_id="personality",
        completed_stage_ids={
            "basics",
        },
        section_completed=1,
        section_total=10,
        overall_floor=0.40,
    )

    assert progress.section_percent == 10
    assert progress.overall_percent == 40


def test_final_creation_stage_cannot_reach_100_early():
    completed = {
        stage.id
        for stage in DEFAULT_CREATION_STAGES
        if stage.id != "creation"
    }

    progress = calculate_creation_progress(
        DEFAULT_CREATION_STAGES,
        current_stage_id="creation",
        completed_stage_ids=completed,
        section_completed=1,
        section_total=1,
    )

    assert progress.section_percent == 0
    assert progress.overall_percent == 98


def test_successful_creation_reaches_100():
    completed = {
        stage.id
        for stage in DEFAULT_CREATION_STAGES
    }

    progress = calculate_creation_progress(
        DEFAULT_CREATION_STAGES,
        current_stage_id="creation",
        completed_stage_ids=completed,
    )

    assert progress.section_percent == 100
    assert progress.overall_percent == 100


def test_unknown_current_stage_is_rejected():
    with pytest.raises(
        ValueError,
        match="Unknown current",
    ):
        calculate_creation_progress(
            DEFAULT_CREATION_STAGES,
            current_stage_id="unknown",
        )


def test_duplicate_stage_ids_are_rejected():
    stages = (
        CreationStage(
            "personality",
            "Personality",
            1,
        ),
        CreationStage(
            "personality",
            "Again",
            1,
        ),
    )

    with pytest.raises(
        ValueError,
        match="Duplicate",
    ):
        calculate_creation_progress(
            stages,
            current_stage_id="personality",
        )
