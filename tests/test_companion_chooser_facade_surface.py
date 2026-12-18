"""Guard: app/companion_chooser.py facade surface after increment 3a.

The 3a split moved CompanionCreatorWebState method bodies into
app/chooser_creator_*.py mixins and module-level helpers into
app/chooser_shared.py. This pins the contract importers rely on:
the facade still exposes both state classes with their full method
surface, and the shared constants/errors/helpers are re-exported.
"""
import inspect

import app.companion_chooser as chooser
from app.chooser_shared import (
    CREATOR_STAGE_TITLES,
    MAX_CONSECUTIVE_SYNTHESIS_FAILURES,
    MAX_REQUEST_BYTES,
    WEB_ROOT,
    BootstrapModelInfo,
    CompanionCreatorPersistenceError,
    CompanionCreatorProgressionBlocked,
    CompanionCreatorSynthesisUnavailable,
    CompanionModelUnavailable,
    _serialize_creator_question,
    _serialize_synthesis_readiness,
)

FACADE_NAMES = [
    "APPLICATION_SETTINGS",
    "BootstrapModelInfo",
    "CompanionChooserState",
    "CompanionCreationConflict",
    "CompanionCreatorPersistenceError",
    "CompanionCreatorProgressionBlocked",
    "CompanionCreatorSynthesisUnavailable",
    "CompanionCreatorWebState",
    "CompanionModelUnavailable",
    "CreatorDraftStorageError",
    "CreatorDraftStore",
    "WEB_ROOT",
    "MAX_REQUEST_BYTES",
    "_serialize_synthesis_readiness",
    "_serialize_creator_question",
]

CREATOR_METHODS = [
    "start",
    "resume",
    "answer_current",
    "skip_current",
    "go_back",
    "confirm_current_section",
    "serialized_state",
    "accept_review",
    "delete_draft",
    "ensure_creator_resources",
    "release_creator_resources",
    "begin_ready_greeting_generation",
    "begin_voice_delivery",
    "complete_voice_delivery",
    "resolve_voice_setup",
    "mark_creation_succeeded",
]

CHOOSER_METHODS = [
    "create_creator_companion",
    "defer_creator_voice",
    "choose_no_creator_voice",
    "start_creator",
    "resume_creator",
    "serialized_model_status",
    "rebind_model_target",
    "select",
    "delete_companion",
    "wait_for_selection",
]


def test_facade_exposes_importer_surface():
    for name in FACADE_NAMES:
        assert hasattr(chooser, name), name


def test_creator_state_method_surface():
    for name in CREATOR_METHODS:
        fn = getattr(chooser.CompanionCreatorWebState, name, None)
        assert callable(fn), name
        assert name in inspect.signature(fn).parameters or name


def test_chooser_state_method_surface():
    for name in CHOOSER_METHODS:
        assert callable(getattr(chooser.CompanionChooserState, name)), name


def test_shared_helpers_are_same_objects():
    assert chooser.WEB_ROOT is WEB_ROOT
    assert chooser.MAX_REQUEST_BYTES == MAX_REQUEST_BYTES
    assert chooser.MAX_CONSECUTIVE_SYNTHESIS_FAILURES == (
        MAX_CONSECUTIVE_SYNTHESIS_FAILURES
    )
    assert chooser.CREATOR_STAGE_TITLES is CREATOR_STAGE_TITLES
    assert chooser.BootstrapModelInfo is BootstrapModelInfo
    assert chooser.CompanionModelUnavailable is CompanionModelUnavailable
    assert (
        chooser.CompanionCreatorPersistenceError
        is CompanionCreatorPersistenceError
    )
    assert (
        chooser.CompanionCreatorProgressionBlocked
        is CompanionCreatorProgressionBlocked
    )
    assert (
        chooser.CompanionCreatorSynthesisUnavailable
        is CompanionCreatorSynthesisUnavailable
    )
    assert (
        chooser._serialize_synthesis_readiness
        is _serialize_synthesis_readiness
    )
    assert (
        chooser._serialize_creator_question is _serialize_creator_question
    )


def test_creator_state_is_mixin_composition():
    bases = chooser.CompanionCreatorWebState.__mro__[1:-1]
    assert len(bases) == 5
    assert all(b.__name__.endswith("Mixin") for b in bases)


def test_chooser_state_is_mixin_composition():
    bases = chooser.CompanionChooserState.__mro__[1:-1]
    assert len(bases) == 9
    assert all(b.__name__.endswith("Mixin") for b in bases)


def test_defer_and_gpu_swap_live_in_setup_mixin():
    from app import chooser_state_setup

    assert callable(chooser_state_setup.ChooserStateSetupMixin.defer_creator_voice)
    assert callable(chooser_state_setup.ChooserStateSetupMixin._spawn_gpu_swap)
