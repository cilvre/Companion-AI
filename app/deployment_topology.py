VALID_PROVIDER_DEPLOYMENTS = frozenset(
    {
        "local",
        "remote",
    }
)


def normalize_provider_deployment(
    value,
    *,
    field_name="deployment",
):
    """
    Normalize explicit provider deployment topology.

    local means the configured workload runs on the Companion AI host.
    remote means it runs elsewhere.

    None deliberately means topology has not been declared. Companion AI
    must never infer deployment from endpoint URL, hostname, reachability,
    provider identity, or currently running processes.
    """

    if value is None:
        return None

    if not isinstance(
        value,
        str,
    ):
        raise TypeError(
            f"{field_name} must be a string or null"
        )

    value = value.strip()

    if value not in VALID_PROVIDER_DEPLOYMENTS:
        raise ValueError(
            f"{field_name} must be one of: "
            + ", ".join(
                sorted(
                    VALID_PROVIDER_DEPLOYMENTS
                )
            )
        )

    return value
