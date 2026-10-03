from dataclasses import (
    dataclass,
    field,
    replace,
)

from app.creator.draft import (
    CompanionCreationDraft,
)
from app.creator.prompt_renderer import (
    render_runtime_prompt,
)
from app.creator.synthesis import (
    PersonaSynthesisResult,
    SYNTHESIS_RESULT_FIELDS,
)
from app.creator.voice_selection import (
    VoiceSelection,
)


@dataclass(frozen=True)
class CompanionCreationReview:
    """
    Editable pre-persistence representation of one new companion.

    The structured questionnaire draft remains authoritative for
    Starting Context and other non-synthesized creation data.

    Synthesized persona prose can be reviewed and edited independently.

    The runtime prompt is derived on demand so it can never drift from
    the reviewed synthesis.
    """

    draft: CompanionCreationDraft
    synthesis: PersonaSynthesisResult
    voice_selection: VoiceSelection | None = None

    synthesis_edited: bool = False

    schema_version: int = field(
        default=1,
        init=False,
    )

    def __post_init__(self):
        if not isinstance(
            self.draft,
            CompanionCreationDraft,
        ):
            raise TypeError(
                "draft must be a CompanionCreationDraft"
            )

        if not isinstance(
            self.synthesis,
            PersonaSynthesisResult,
        ):
            raise TypeError(
                "synthesis must be a PersonaSynthesisResult"
            )

        if (
            self.voice_selection is not None
            and not isinstance(
                self.voice_selection,
                VoiceSelection,
            )
        ):
            raise TypeError(
                "voice_selection must be an existing, "
                "cloned, or deferred voice selection"
            )

        if not isinstance(
            self.synthesis_edited,
            bool,
        ):
            raise TypeError(
                "synthesis_edited must be boolean"
            )

    @property
    def display_name(
        self,
    ):
        return self.draft.display_name

    @property
    def context(
        self,
    ):
        return self.draft.context

    @property
    def presentation(
        self,
    ):
        return self.draft.presentation

    @property
    def prompt_template(
        self,
    ):
        return render_runtime_prompt(
            self.draft.display_name,
            self.synthesis,
        )

    @property
    def voice_setup_resolved(
        self,
    ):
        """
        True after the user has made an explicit Voice Setup choice.

        None means Voice Setup is still unresolved. Existing, cloned,
        and deferred selections are all explicit completed decisions.
        """

        return (
            self.voice_selection
            is not None
        )

    @property
    def has_voice_selection(
        self,
    ):
        """
        Backward-compatible alias for an explicit Voice Setup choice.
        """

        return self.voice_setup_resolved

    def with_voice_selection(
        self,
        voice_selection,
    ):
        if not isinstance(
            voice_selection,
            VoiceSelection,
        ):
            raise TypeError(
                "voice_selection must be an existing, "
                "cloned, or deferred voice selection"
            )

        return replace(
            self,
            voice_selection=voice_selection,
        )

    def without_voice_selection(
        self,
    ):
        return replace(
            self,
            voice_selection=None,
        )

    def with_synthesis_result(
        self,
        synthesis,
    ):
        """
        Replace the full synthesis with a newly generated result.

        A fresh model result is not considered manually edited.
        """

        if not isinstance(
            synthesis,
            PersonaSynthesisResult,
        ):
            raise TypeError(
                "synthesis must be a PersonaSynthesisResult"
            )

        return replace(
            self,
            synthesis=synthesis,
            synthesis_edited=False,
        )

    def with_synthesis_edits(
        self,
        **changes,
    ):
        """
        Apply human review edits to one or more synthesized sections.

        Unknown section names fail closed. PersonaSynthesisResult
        performs the same normalization and reserved-marker validation
        used for model output.
        """

        unknown = (
            set(changes)
            - set(
                SYNTHESIS_RESULT_FIELDS
            )
        )

        if unknown:
            field_name = sorted(
                unknown
            )[0]

            raise ValueError(
                "Unknown synthesis review field: "
                f"{field_name!r}"
            )

        values = (
            self.synthesis.to_mapping()
        )

        values.update(
            changes
        )

        synthesis = (
            PersonaSynthesisResult.from_mapping(
                values
            )
        )

        return replace(
            self,
            synthesis=synthesis,
            synthesis_edited=True,
        )
