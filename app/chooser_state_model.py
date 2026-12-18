"""Increment 3b split of app/companion_chooser.py: ChooserStateModelMixin."""

from app.chooser_shared import (
    CompanionCreatorSynthesisUnavailable,
    _serialize_synthesis_readiness,
)


class ChooserStateModelMixin:
    """Concern mixin split out of CompanionChooserState."""

    def serialized_model_status(
        self,
    ):
        with self._lock:
            info = self._model_info
            readiness = self._model_readiness
            error = self._model_error

        if readiness is not None:
            readiness_payload = (
                _serialize_synthesis_readiness(
                    readiness
                )
            )
        else:
            readiness_payload = {
                "ready": False,
                "requested_model": (
                    info.requested_model
                    if info is not None
                    else None
                ),
                "reported_model": None,
                "elapsed_seconds": None,
                "failure_kind": None,
                "message": error,
            }

        if readiness is not None and readiness.ready:
            state = "ready"
        elif readiness is not None or error is not None:
            state = "unavailable"
        else:
            state = "unchecked"

        return {
            "state": state,
            "ready": bool(
                readiness is not None
                and readiness.ready
            ),
            "provider_id": (
                info.provider_id
                if info is not None
                else None
            ),
            "host": (
                info.host
                if info is not None
                else None
            ),
            "endpoint": (
                info.endpoint
                if info is not None
                else None
            ),
            "requested_model": (
                readiness_payload[
                    "requested_model"
                ]
            ),
            "reported_model": (
                readiness_payload[
                    "reported_model"
                ]
            ),
            "elapsed_seconds": (
                readiness_payload[
                    "elapsed_seconds"
                ]
            ),
            "failure_kind": (
                readiness_payload[
                    "failure_kind"
                ]
            ),
            "message": (
                readiness_payload[
                    "message"
                ]
                or error
            ),
        }

    def rebind_model_target(
        self,
    ):
        """
        Rebuild the Creator Model binding from saved settings.

        System Setup saves settings without restarting the chooser, so
        the startup-time model binding goes stale. This rebuilds the
        model info, synthesis backend, and greeting generator from the
        current settings and resets readiness to unchecked only when
        the target actually changed. No-op when no factory is wired.
        """

        factory = self._model_target_factory

        if factory is None:
            return self.serialized_model_status()

        try:
            model_info, synthesis_backend, greeting_generator = (
                factory()
            )
        except Exception as exc:
            message = str(exc).strip() or "factory failed"
            with self._lock:
                self._model_readiness = None
                self._model_error = (
                    "Creator Model rebind failed: "
                    + message
                )
            return self.serialized_model_status()

        with self._lock:
            unchanged = (
                self._model_info is not None
                and model_info is not None
                and self._model_info.host == model_info.host
                and self._model_info.endpoint
                == model_info.endpoint
                and self._model_info.requested_model
                == model_info.requested_model
                and self._model_info.provider_id
                == model_info.provider_id
            )
            if not unchanged:
                self._model_info = model_info
                self._creator_ready_greeting_generator = (
                    greeting_generator
                )
                self._model_readiness = None
                self._model_error = None

        if not unchanged:
            self._creator_state.set_synthesis_backend(
                synthesis_backend
            )

        return self.serialized_model_status()

    def refresh_model_readiness(
        self,
    ):
        try:
            readiness = (
                self._creator_state
                .require_synthesis_readiness()
            )
        except CompanionCreatorSynthesisUnavailable as exc:
            with self._lock:
                self._model_readiness = (
                    exc.readiness
                )
                self._model_error = str(
                    exc
                )

            return self.serialized_model_status()

        with self._lock:
            self._model_readiness = readiness
            self._model_error = None

        return self.serialized_model_status()

    def model_ready(
        self,
    ) -> bool:
        with self._lock:
            return bool(
                self._model_readiness
                is not None
                and self._model_readiness.ready
            )
