from types import SimpleNamespace

import pytest

from app.creator.resource_lifecycle import (
    CreatorResourceLifecycle,
)
from app.lmstudio_creator_lifecycle import (
    LMStudioCreatorResourceLifecycle,
)
from app.model_selection import (
    ModelSelection,
)


class FakeLoadConfig:
    def __init__(
        self,
        value,
    ):
        self.value = value

    def to_dict(
        self,
    ):
        return self.value


class FakeHandle:
    def __init__(
        self,
        model_key,
        identifier,
        *,
        load_config=None,
    ):
        self.identifier = identifier
        self._model_key = model_key

        if load_config is None:
            load_config = {
                "providerDefault": True,
            }

        self._load_config = (
            load_config
        )

    def get_info(
        self,
    ):
        return SimpleNamespace(
            model_key=self._model_key,
        )

    def get_load_config(
        self,
    ):
        return FakeLoadConfig(
            self._load_config
        )


class FakeLlm:
    def __init__(
        self,
        loaded=(),
        *,
        provider_default_config=None,
    ):
        self.loaded = list(
            loaded
        )

        self.load_calls = []
        self.unload_calls = []

        if provider_default_config is None:
            provider_default_config = {
                "gpu": {
                    "ratio": 0.5,
                },
                "contextLength": 8192,
            }

        self.provider_default_config = (
            provider_default_config
        )

    def list_loaded(
        self,
    ):
        return tuple(
            self.loaded
        )

    def load_new_instance(
        self,
        model_key,
        instance_identifier=None,
        *,
        ttl=3600,
        config=None,
        on_load_progress=None,
    ):
        self.load_calls.append(
            {
                "model_key": model_key,
                "instance_identifier": (
                    instance_identifier
                ),
                "ttl": ttl,
                "config": config,
                "on_load_progress": (
                    on_load_progress
                ),
            }
        )

        identifier = (
            instance_identifier
            or "companion-managed-1"
        )

        resolved_config = (
            config
            if config is not None
            else self.provider_default_config
        )

        handle = FakeHandle(
            model_key,
            identifier,
            load_config=resolved_config,
        )

        self.loaded.append(
            handle
        )

        return handle

    def unload(
        self,
        identifier,
    ):
        self.unload_calls.append(
            identifier
        )

        self.loaded = [
            handle
            for handle in self.loaded
            if (
                handle.identifier
                != identifier
            )
        ]


class FakeClient:
    def __init__(
        self,
        llm,
    ):
        self.llm = llm
        self.closed = False

    def close(
        self,
    ):
        self.closed = True


class FakeClientFactory:
    def __init__(
        self,
        llm,
    ):
        self.llm = llm
        self.hosts = []
        self.clients = []

    def __call__(
        self,
        host,
    ):
        self.hosts.append(
            host
        )

        client = FakeClient(
            self.llm
        )

        self.clients.append(
            client
        )

        return client


def selection(
    *,
    model_key="creator-model",
    instance_identifier=None,
    load_config=None,
):
    return ModelSelection(
        provider_id="lmstudio",
        endpoint_url=(
            "http://models.test:5678"
        ),
        model_key=model_key,
        instance_identifier=(
            instance_identifier
        ),
        load_config=load_config,
    )


def test_lifecycle_satisfies_creator_resource_protocol():
    lifecycle = (
        LMStudioCreatorResourceLifecycle(
            selection(),
            client_factory=(
                FakeClientFactory(
                    FakeLlm()
                )
            ),
        )
    )

    assert isinstance(
        lifecycle,
        CreatorResourceLifecycle,
    )


def test_preexisting_loaded_model_is_never_owned_or_unloaded():
    handle = FakeHandle(
        "creator-model",
        "user-loaded-instance",
    )

    llm = FakeLlm(
        (
            handle,
        )
    )

    lifecycle = (
        LMStudioCreatorResourceLifecycle(
            selection(),
            client_factory=(
                FakeClientFactory(
                    llm
                )
            ),
            release_decider=lambda: True,
        )
    )

    lifecycle.ensure_creator_resources()
    lifecycle.ensure_creator_resources()

    assert llm.load_calls == []

    assert (
        lifecycle
        .managed_instance_identifier
        is None
    )

    assert (
        lifecycle
        .should_release_creator_resources()
        is False
    )

    lifecycle.release_creator_resources()

    assert llm.unload_calls == []

    assert llm.loaded == [
        handle
    ]


def test_unloaded_model_uses_saved_restore_configuration():
    llm = FakeLlm()

    factory = FakeClientFactory(
        llm
    )

    recorded = []

    lifecycle = (
        LMStudioCreatorResourceLifecycle(
            selection(
                instance_identifier=(
                    "stable-creator"
                ),
                load_config={
                    "gpu": {
                        "ratio": 0.625,
                    },
                    "contextLength": 8192,
                    "flashAttention": True,
                },
            ),
            client_factory=factory,
            selection_recorder=(
                recorded.append
            ),
        )
    )

    lifecycle.ensure_creator_resources()

    assert llm.load_calls == [
        {
            "model_key": "creator-model",
            "instance_identifier": (
                "stable-creator"
            ),
            "ttl": None,
            "config": {
                "gpu": {
                    "ratio": 0.625,
                },
                "contextLength": 8192,
                "flashAttention": True,
            },
            "on_load_progress": None,
        }
    ]

    assert (
        lifecycle
        .managed_instance_identifier
        == "stable-creator"
    )

    assert len(
        recorded
    ) == 1

    assert (
        recorded[
            0
        ].instance_identifier
        == "stable-creator"
    )

    assert (
        recorded[
            0
        ].load_config[
            "contextLength"
        ]
        == 8192
    )


def test_missing_saved_config_delegates_to_provider_default_and_records_it():
    provider_default = {
        "gpu": {
            "ratio": 0.75,
        },
        "contextLength": 12288,
        "flashAttention": True,
    }

    llm = FakeLlm(
        provider_default_config=(
            provider_default
        )
    )

    recorded = []

    lifecycle = (
        LMStudioCreatorResourceLifecycle(
            selection(),
            client_factory=(
                FakeClientFactory(
                    llm
                )
            ),
            selection_recorder=(
                recorded.append
            ),
        )
    )

    lifecycle.ensure_creator_resources()

    assert (
        llm.load_calls[
            0
        ]["config"]
        is None
    )

    assert (
        recorded[
            0
        ].load_config
        == provider_default
    )


def test_ensure_is_idempotent_for_managed_instance():
    llm = FakeLlm()

    lifecycle = (
        LMStudioCreatorResourceLifecycle(
            selection(),
            client_factory=(
                FakeClientFactory(
                    llm
                )
            ),
        )
    )

    lifecycle.ensure_creator_resources()
    lifecycle.ensure_creator_resources()

    assert len(
        llm.load_calls
    ) == 1


def test_release_only_unloads_exact_managed_instance_and_is_idempotent():
    other = FakeHandle(
        "other-model",
        "other-instance",
    )

    llm = FakeLlm(
        (
            other,
        )
    )

    lifecycle = (
        LMStudioCreatorResourceLifecycle(
            selection(),
            client_factory=(
                FakeClientFactory(
                    llm
                )
            ),
            release_decider=lambda: True,
        )
    )

    lifecycle.ensure_creator_resources()

    managed = (
        lifecycle
        .managed_instance_identifier
    )

    assert managed is not None

    assert (
        lifecycle
        .should_release_creator_resources()
        is True
    )

    lifecycle.release_creator_resources()
    lifecycle.release_creator_resources()

    assert llm.unload_calls == [
        managed
    ]

    assert [
        handle.identifier
        for handle
        in llm.loaded
    ] == [
        "other-instance"
    ]


def test_without_external_release_decision_managed_model_is_retained():
    llm = FakeLlm()

    lifecycle = (
        LMStudioCreatorResourceLifecycle(
            selection(),
            client_factory=(
                FakeClientFactory(
                    llm
                )
            ),
        )
    )

    lifecycle.ensure_creator_resources()

    assert (
        lifecycle
        .managed_instance_identifier
        is not None
    )

    assert (
        lifecycle
        .should_release_creator_resources()
        is False
    )


def test_release_decider_must_return_boolean():
    llm = FakeLlm()

    lifecycle = (
        LMStudioCreatorResourceLifecycle(
            selection(),
            client_factory=(
                FakeClientFactory(
                    llm
                )
            ),
            release_decider=(
                lambda: "yes"
            ),
        )
    )

    lifecycle.ensure_creator_resources()

    with pytest.raises(
        TypeError,
        match="must return boolean",
    ):
        (
            lifecycle
            .should_release_creator_resources()
        )


def test_multiple_preexisting_instances_fail_without_loading():
    llm = FakeLlm(
        (
            FakeHandle(
                "creator-model",
                "first",
            ),
            FakeHandle(
                "creator-model",
                "second",
            ),
        )
    )

    lifecycle = (
        LMStudioCreatorResourceLifecycle(
            selection(),
            client_factory=(
                FakeClientFactory(
                    llm
                )
            ),
        )
    )

    with pytest.raises(
        RuntimeError,
        match="multiple loaded",
    ):
        lifecycle.ensure_creator_resources()

    assert llm.load_calls == []


def test_every_sdk_client_is_closed():
    llm = FakeLlm()

    factory = FakeClientFactory(
        llm
    )

    lifecycle = (
        LMStudioCreatorResourceLifecycle(
            selection(),
            client_factory=factory,
            release_decider=lambda: True,
        )
    )

    lifecycle.ensure_creator_resources()

    assert all(
        client.closed
        for client in factory.clients
    )

    lifecycle.release_creator_resources()

    assert all(
        client.closed
        for client in factory.clients
    )



def test_release_never_unloads_externally_reused_instance_identifier():
    llm = FakeLlm()

    lifecycle = (
        LMStudioCreatorResourceLifecycle(
            selection(),
            client_factory=(
                FakeClientFactory(
                    llm
                )
            ),
            release_decider=lambda: True,
        )
    )

    lifecycle.ensure_creator_resources()

    managed_identifier = (
        lifecycle
        .managed_instance_identifier
    )

    assert managed_identifier is not None

    # Simulate the managed instance disappearing outside Companion AI,
    # followed by an external model reusing the same identifier.
    llm.loaded = [
        FakeHandle(
            "other-model",
            managed_identifier,
        ),
    ]

    lifecycle.release_creator_resources()

    assert llm.unload_calls == []

    assert [
        (
            handle.get_info().model_key,
            handle.identifier,
        )
        for handle in llm.loaded
    ] == [
        (
            "other-model",
            managed_identifier,
        ),
    ]

    assert (
        lifecycle
        .managed_instance_identifier
        is None
    )
