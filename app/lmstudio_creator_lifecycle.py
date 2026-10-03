from copy import deepcopy
from threading import RLock

import lmstudio as lms

from app.lmstudio_context import (
    lmstudio_api_host_from_url,
)
from app.model_selection import (
    ModelSelection,
)


LMSTUDIO_PROVIDER_ID = "lmstudio"


def _handle_model_key(
    handle,
):
    info = handle.get_info()

    value = getattr(
        info,
        "model_key",
        None,
    )

    if (
        not isinstance(
            value,
            str,
        )
        or not value.strip()
    ):
        raise RuntimeError(
            "LM Studio loaded model is missing "
            "its model_key"
        )

    return value.strip()


def _handle_identifier(
    handle,
):
    value = getattr(
        handle,
        "identifier",
        None,
    )

    if (
        not isinstance(
            value,
            str,
        )
        or not value.strip()
    ):
        raise RuntimeError(
            "LM Studio loaded model is missing "
            "its instance identifier"
        )

    return value.strip()


def _handle_load_config(
    handle,
):
    config = handle.get_load_config()

    to_dict = getattr(
        config,
        "to_dict",
        None,
    )

    if not callable(
        to_dict
    ):
        raise RuntimeError(
            "LM Studio loaded model configuration "
            "cannot be serialized"
        )

    value = to_dict()

    if not isinstance(
        value,
        dict,
    ):
        raise RuntimeError(
            "LM Studio loaded model configuration "
            "must serialize to an object"
        )

    return deepcopy(
        value
    )


class LMStudioCreatorResourceLifecycle:
    """
    Managed lifecycle for one explicitly selected LM Studio Creator Model.

    Ownership is process-local and conservative:

    - a matching instance already loaded before ensure() is pre-existing and
      is never considered owned by this adapter;
    - only an instance returned by this adapter's own load_new_instance()
      call becomes managed;
    - release only ever targets that exact managed instance identifier.

    Release policy is intentionally external. Without a release_decider,
    should_release_creator_resources() returns False. A later resource-planning
    layer can inject the existing headroom planner without teaching this
    provider adapter about TTS workloads or GPU policy.
    """

    def __init__(
        self,
        selection,
        *,
        client_factory=None,
        release_decider=None,
        selection_recorder=None,
    ):
        selection = (
            ModelSelection.from_value(
                selection
            )
        )

        if (
            selection.provider_id
            != LMSTUDIO_PROVIDER_ID
        ):
            raise ValueError(
                "LM Studio Creator lifecycle requires "
                "provider_id='lmstudio'"
            )

        if selection.endpoint_url is None:
            raise ValueError(
                "LM Studio Creator lifecycle requires "
                "an endpoint_url"
            )

        if client_factory is None:
            client_factory = lms.Client

        if not callable(
            client_factory
        ):
            raise TypeError(
                "client_factory must be callable"
            )

        if (
            release_decider is not None
            and not callable(
                release_decider
            )
        ):
            raise TypeError(
                "release_decider must be callable "
                "or None"
            )

        if (
            selection_recorder is not None
            and not callable(
                selection_recorder
            )
        ):
            raise TypeError(
                "selection_recorder must be callable "
                "or None"
            )

        self._selection = selection

        self.api_host = (
            lmstudio_api_host_from_url(
                selection.endpoint_url
            )
        )

        self._client_factory = (
            client_factory
        )

        self._release_decider = (
            release_decider
        )

        self._selection_recorder = (
            selection_recorder
        )

        self._managed_instance_identifier = (
            None
        )

        self._lock = RLock()

    @property
    def selection(
        self,
    ):
        with self._lock:
            return deepcopy(
                self._selection
            )

    @property
    def managed_instance_identifier(
        self,
    ):
        with self._lock:
            return (
                self
                ._managed_instance_identifier
            )

    def _matching_loaded_handles(
        self,
        client,
    ):
        matches = []

        for handle in (
            client.llm.list_loaded()
        ):
            if (
                _handle_model_key(
                    handle
                )
                == self._selection.model_key
            ):
                matches.append(
                    handle
                )

        return tuple(
            matches
        )

    def _rollback_loaded_instance(
        self,
        client,
        identifier,
    ):
        try:
            client.llm.unload(
                identifier
            )
        except Exception:
            # Preserve the original ensure failure. The instance is not
            # recorded as managed unless post-load validation succeeds.
            pass

    def ensure_creator_resources(
        self,
    ):
        with self._lock:
            client = None

            try:
                client = self._client_factory(
                    self.api_host
                )

                loaded = tuple(
                    client.llm.list_loaded()
                )

                managed_identifier = (
                    self
                    ._managed_instance_identifier
                )

                if (
                    managed_identifier
                    is not None
                ):
                    for handle in loaded:
                        if (
                            _handle_identifier(
                                handle
                            )
                            != managed_identifier
                        ):
                            continue

                        if (
                            _handle_model_key(
                                handle
                            )
                            != self._selection.model_key
                        ):
                            raise RuntimeError(
                                "Managed Creator Model "
                                "instance changed model identity"
                            )

                        return

                    # The managed instance disappeared outside this adapter.
                    # Re-establish the requirement rather than claiming that
                    # resources are still present.
                    self._managed_instance_identifier = (
                        None
                    )

                matches = tuple(
                    handle
                    for handle in loaded
                    if (
                        _handle_model_key(
                            handle
                        )
                        == self._selection.model_key
                    )
                )

                if len(matches) > 1:
                    raise RuntimeError(
                        "Selected Creator Model has multiple "
                        "loaded LM Studio instances"
                    )

                if len(matches) == 1:
                    # Pre-existing instance: usable, but deliberately not
                    # owned by Companion AI.
                    return

                requested_config = deepcopy(
                    self._selection.load_config
                )

                handle = (
                    client.llm.load_new_instance(
                        self._selection.model_key,
                        instance_identifier=(
                            self
                            ._selection
                            .instance_identifier
                        ),
                        ttl=None,
                        # None explicitly delegates configuration choice to
                        # LM Studio rather than copying another model's config.
                        config=requested_config,
                    )
                )

                identifier = (
                    _handle_identifier(
                        handle
                    )
                )

                try:
                    if (
                        _handle_model_key(
                            handle
                        )
                        != self._selection.model_key
                    ):
                        raise RuntimeError(
                            "LM Studio loaded the wrong "
                            "Creator Model"
                        )

                    resolved_config = (
                        _handle_load_config(
                            handle
                        )
                    )

                    resolved_selection = (
                        ModelSelection(
                            provider_id=(
                                self
                                ._selection
                                .provider_id
                            ),
                            endpoint_url=(
                                self
                                ._selection
                                .endpoint_url
                            ),
                            model_key=(
                                self
                                ._selection
                                .model_key
                            ),
                            instance_identifier=(
                                identifier
                            ),
                            load_config=(
                                resolved_config
                            ),
                        )
                    )

                    recorder = (
                        self
                        ._selection_recorder
                    )

                    if recorder is not None:
                        recorder(
                            resolved_selection
                        )

                except Exception:
                    self._rollback_loaded_instance(
                        client,
                        identifier,
                    )
                    raise

                self._selection = (
                    resolved_selection
                )

                self._managed_instance_identifier = (
                    identifier
                )

            finally:
                if client is not None:
                    client.close()

    def should_release_creator_resources(
        self,
    ):
        with self._lock:
            if (
                self
                ._managed_instance_identifier
                is None
            ):
                # Pre-existing resources are not ours to release.
                return False

            decider = (
                self._release_decider
            )

        if decider is None:
            # Release requires an explicit external resource-policy decision.
            return False

        decision = decider()

        if not isinstance(
            decision,
            bool,
        ):
            raise TypeError(
                "release_decider must return boolean"
            )

        return decision

    def release_creator_resources(
        self,
    ):
        with self._lock:
            identifier = (
                self
                ._managed_instance_identifier
            )

            if identifier is None:
                return

            client = None

            try:
                client = self._client_factory(
                    self.api_host
                )

                matches = tuple(
                    handle
                    for handle
                    in client.llm.list_loaded()
                    if (
                        _handle_identifier(
                            handle
                        )
                        == identifier
                    )
                )

                if not matches:
                    self._managed_instance_identifier = (
                        None
                    )
                    return

                if len(matches) != 1:
                    raise RuntimeError(
                        "Managed Creator Model instance "
                        "identifier is ambiguous"
                    )

                if (
                    _handle_model_key(
                        matches[0]
                    )
                    != self._selection.model_key
                ):
                    # Our managed instance disappeared and its identifier
                    # was reused externally. Relinquish stale ownership
                    # rather than unloading an instance we did not create.
                    self._managed_instance_identifier = (
                        None
                    )
                    return

                client.llm.unload(
                    identifier
                )

                self._managed_instance_identifier = (
                    None
                )

            finally:
                if client is not None:
                    client.close()
