"""Increment 3b split of app/companion_chooser.py: ChooserStateCreationMixin."""
from app.companion import CompanionProfile, load_companion
from app.creator.creator_draft_storage import (
    CreatorDraftStorageError,
    CreatorDraftStore,
)
from app.creator.voice_canonicalization import (
    CreatorVoiceCanonicalAssetSource,
    CreatorVoiceCanonicalAssetSourceUnavailable,
    CreatorVoiceCanonicalAssetStager,
    CreatorVoiceCanonicalizationUnavailable,
)
from pathlib import Path
from app.runtime_conversation import (
    RuntimeConversationStore,
)
from app.speech_artifacts import (
    SpeechArtifactStore,
    SpeechProvenance,
)
from app.speech_provider import (
    RuntimeSpeechProviderUnavailable,
    SpeechSynthesisRequest,
    resolve_runtime_speech_provider,
)
from app.companion_creation import (
    CompanionCreationConflict,
    create_companion,
)
from app.creator.finalize import (
    finalize_creation_review,
)
from app.speech_text import (
    prepare_text_for_speech,
)


class ChooserStateCreationMixin:
    """Concern mixin split out of CompanionChooserState."""

    def _register_created_companion_locked(
        self,
        companion,
    ):
        if not isinstance(
            companion,
            CompanionProfile,
        ):
            raise TypeError(
                "companion creator must return "
                "a CompanionProfile"
            )

        if companion.id in self._profiles:
            raise RuntimeError(
                "Created companion already exists "
                "in chooser state"
            )

        self._profiles[
            companion.id
        ] = companion

        self._ordered = tuple(
            sorted(
                (
                    *self._ordered,
                    companion,
                ),
                key=lambda item: (
                    item.display_name.casefold(),
                    item.id,
                ),
            )
        )

    def _cleanup_created_draft_locked(
        self,
    ):
        draft_id = self._created_draft_id

        if draft_id is None:
            self._creator_cleanup_warning = None
            return None

        try:
            self._creator_state.delete_draft(
                draft_id
            )
        except FileNotFoundError:
            # Already absent is equivalent to successful cleanup.
            pass
        except (
            OSError,
            CreatorDraftStorageError,
        ):
            warning = (
                "The companion was created, but "
                "the completed creator draft "
                "could not be removed."
            )

            self._creator_cleanup_warning = (
                warning
            )

            return warning

        self._created_draft_id = None
        self._creator_cleanup_warning = None

        return None

    def create_creator_companion(
        self,
        application_settings=None,
    ):
        """
        Cross the final browser-creator persistence boundary exactly once.

        Repeated requests in this chooser process return the already-created
        profile rather than attempting a second filesystem creation.
        """

        with self._lock:
            if self._selected is not None:
                raise RuntimeError(
                    "A companion has already "
                    "been selected"
                )

            if self._created_companion is not None:
                warning = (
                    self
                    ._cleanup_created_draft_locked()
                )

                return (
                    self._created_companion,
                    warning,
                )

            review = (
                self._creator_state
                .review()
            )

            if review is None:
                raise RuntimeError(
                    "Companion review is not ready"
                )

            session = (
                self._creator_state
                .session()
            )

            if (
                session is None
                or session.current_stage.id
                != "voice_setup"
            ):
                raise RuntimeError(
                    "Creator voice setup is not "
                    "ready for creation"
                )

            voice_resolution = (
                self._creator_state
                .voice_setup_resolution()
            )

            if not voice_resolution.resolved:
                raise ValueError(
                    "Complete Voice Setup, choose "
                    "Not now, or choose No voice "
                    "before creating the companion"
                )

            ready_greeting_state = (
                self._creator_state
                .ready_greeting_state()
            )

            ready_greeting = (
                self._creator_state
                .ready_greeting()
            )

            if (
                not ready_greeting_state.ready
                or ready_greeting is None
            ):
                raise RuntimeError(
                    "The companion's first greeting "
                    "must be ready before creation"
                )

            voice_delivery_state = (
                self._creator_state
                .voice_delivery_state()
            )

            seed = finalize_creation_review(
                review,
                voice_resolution=(
                    voice_resolution
                ),
                voice_delivery_state=(
                    voice_delivery_state
                ),
            )

            if seed.canonical_voice is None:
                companion = create_companion(
                    seed,
                )
            else:
                publisher = (
                    self
                    ._creator_voice_canonical_asset_stager
                )

                if publisher is None:
                    raise (
                        CreatorVoiceCanonicalizationUnavailable(
                            "Canonical voice creation "
                            "storage is not configured"
                        )
                    )

                companion = create_companion(
                    seed,
                    canonical_voice_asset_publisher=(
                        publisher
                    ),
                )

            if not isinstance(
                companion,
                CompanionProfile,
            ):
                raise TypeError(
                    "create_companion() did not "
                    "return a CompanionProfile"
                )

            self._register_created_companion_locked(
                companion
            )

            self._created_companion = companion
            self._created_draft_id = (
                self._creator_state
                .draft_id()
            )

            self._creator_state.mark_creation_succeeded()

            self._created_ready_greeting = (
                ready_greeting
            )

            self._created_ready_audio_path = None
            self._created_ready_greeting_message_id = None

            self._seed_created_ready_greeting(
                companion,
                ready_greeting,
            )

            if application_settings is not None:
                self._attach_created_ready_greeting_audio(
                    application_settings,
                )

            warning = (
                self
                ._cleanup_created_draft_locked()
            )

            return (
                companion,
                warning,
            )

    def _seed_created_ready_greeting(
        self,
        companion,
        greeting,
    ):
        """
        Seed the Ready greeting as the new companion's first message.

        Runs while the creation lock is held, immediately after
        create_companion() succeeded. Seeding failure never unwinds a
        successful creation: the greeting stays on the completion
        screen instead, so failures are logged and swallowed.
        """

        try:
            record = (
                RuntimeConversationStore(
                    companion.runtime_db_path
                )
                .seed_greeting_message(
                    greeting,
                )
            )
        except Exception:
            return

        message = record.messages[0]

        self._created_ready_greeting_message_id = (
            message.message_id
        )

    def _attach_created_ready_greeting_audio(
        self,
        application_settings,
    ):
        """
        Synthesize and retain the seeded greeting's audio for replay.

        Fail-soft: without audio the seeded greeting still renders as
        text in the conversation. Synthesis reuses the completion
        screen's cached audio seam, so the completion screen's autoplay
        then reads the same cached file.
        """

        message_id = (
            self._created_ready_greeting_message_id
        )

        if message_id is None:
            return

        try:
            audio_path = (
                self.created_ready_greeting_audio(
                    application_settings
                )
            )

            data = Path(audio_path).read_bytes()

            with self._lock:
                companion = self._created_companion

            if companion is None:
                return

            self._store_and_attach_greeting_audio(
                companion,
                message_id,
                data,
            )
        except Exception:
            return

    def _store_and_attach_greeting_audio(
        self,
        companion,
        message_id,
        data,
    ):
        """Retain greeting audio and link it to the seeded message."""

        artifact = SpeechArtifactStore(
            companion.id
        ).store(
            data=data,
            provenance=SpeechProvenance(
                provider_id=(
                    companion.voice_provider
                    or "unknown"
                ),
                model=(
                    companion.voice_name
                    or "unknown"
                ),
                voice_id=(
                    companion.voice_name
                    or "unknown"
                ),
            ),
        )

        RuntimeConversationStore(
            companion.runtime_db_path
        ).attach_message_speech(
            message_id,
            artifact.artifact_id,
        )

        return artifact.artifact_id

    def created_companion(
        self,
    ) -> CompanionProfile | None:
        with self._lock:
            return self._created_companion

    def serialized_creator_completion(
        self,
    ):
        """
        Return process-local finalized Creator completion state.

        The Ready greeting is intentionally separate from both the deleted
        Creator draft and runtime conversation history. Creation does not
        select or activate the companion.
        """

        with self._lock:
            companion = (
                self._created_companion
            )

            greeting = (
                self._created_ready_greeting
            )

            warning = (
                self._creator_cleanup_warning
            )

            if (
                companion is None
                or greeting is None
            ):
                return None

            return {
                "created": {
                    "id": companion.id,
                    "display_name": (
                        companion.display_name
                    ),
                },
                "ready_greeting": greeting,
                "audio_available": bool(
                    companion.voice_provider
                    and companion.voice_name
                ),
                "draft_cleanup_warning": (
                    warning
                ),
            }

    def created_ready_greeting_audio(
        self,
        application_settings,
    ) -> Path:
        """
        Synthesize the finalized Creator Ready greeting without activation.

        The created CompanionProfile owns provider/runtime voice identity.
        Application settings own provider transport/configuration.
        """

        with self._lock:
            companion = (
                self._created_companion
            )

            greeting = (
                self._created_ready_greeting
            )

            cached = (
                self._created_ready_audio_path
            )

        if (
            companion is None
            or greeting is None
        ):
            raise LookupError(
                "Creator completion is not available"
            )

        if cached is not None:
            cached_path = Path(
                cached
            ).expanduser()

            if cached_path.is_file():
                self._ensure_ready_greeting_attached(
                    companion, cached_path
                )
                return cached_path

        if (
            companion.voice_provider is None
            or companion.voice_name is None
        ):
            raise ValueError(
                "This companion does not have "
                "a finalized voice"
            )

        spoken_text = prepare_text_for_speech(
            greeting
        )

        if not spoken_text:
            raise ValueError(
                "The Ready greeting contains "
                "no speakable text"
            )

        settings = (
            application_settings.state()
        )

        provider = (
            resolve_runtime_speech_provider(
                companion.voice_provider,
                settings.speech_provider,
                fast_speech=settings.fast_speech,
            )
        )

        request = SpeechSynthesisRequest(
            text=spoken_text,
            companion_id=companion.id,
            voice_id=companion.voice_name,
        )

        output = provider.synthesize(
            request
        )

        if not output:
            raise RuntimeError(
                "Speech provider returned no "
                "Ready greeting audio"
            )

        output_path = Path(
            output
        ).expanduser()

        if not output_path.is_file():
            raise FileNotFoundError(
                "Ready greeting audio file "
                "was not found"
            )

        with self._lock:
            if (
                self._created_companion
                is not companion
                or self._created_ready_greeting
                != greeting
            ):
                raise RuntimeError(
                    "Creator completion changed "
                    "during greeting synthesis"
                )

            existing = (
                self._created_ready_audio_path
            )

            if existing is not None:
                existing_path = Path(
                    existing
                ).expanduser()

                if existing_path.is_file():
                    return existing_path

            self._created_ready_audio_path = (
                output_path
            )

        self._ensure_ready_greeting_attached(
            companion, output_path
        )
        return output_path

    def _ensure_ready_greeting_attached(
        self,
        companion,
        audio_path,
    ):
        """Link the Ready greeting's audio when the link is missing.

        Fail-soft and idempotent: an existing link is left alone, and
        any failure here must not break playback (the caller still
        has a valid file to serve).
        """

        with self._lock:
            message_id = (
                self._created_ready_greeting_message_id
            )

        if message_id is None:
            return

        try:
            store = RuntimeConversationStore(
                companion.runtime_db_path
            )

            if store.load_message_speech(message_id) is not None:
                return

            self._store_and_attach_greeting_audio(
                companion,
                message_id,
                Path(audio_path).read_bytes(),
            )
        except Exception:
            return
