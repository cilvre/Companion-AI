import pytest

from app.deployment_topology import (
    normalize_provider_deployment,
)


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("local", "local"),
        ("  local  ", "local"),
        ("remote", "remote"),
        ("  remote  ", "remote"),
        (None, None),
    ],
)
def test_provider_deployment_normalization(
    raw,
    expected,
):
    assert (
        normalize_provider_deployment(
            raw
        )
        == expected
    )


@pytest.mark.parametrize(
    "value",
    [
        "",
        "localhost",
        "automatic",
        "unknown",
        "LOCAL",
    ],
)
def test_provider_deployment_rejects_unsupported_values(
    value,
):
    with pytest.raises(
        ValueError,
        match="local, remote",
    ):
        normalize_provider_deployment(
            value
        )


@pytest.mark.parametrize(
    "value",
    [
        True,
        1,
        {},
        [],
    ],
)
def test_provider_deployment_rejects_non_strings(
    value,
):
    with pytest.raises(
        TypeError,
        match="string or null",
    ):
        normalize_provider_deployment(
            value
        )
