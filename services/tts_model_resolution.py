"""Model device/dtype/resource resolution for the TTS service."""


import os

from tts_constants import (
    SUPPORTED_DTYPES,
)


def resolve_model_device(
    device,
    *,
    cuda_available,
):
    """
    Resolve a service deployment device without making CUDA mandatory.

    "auto" prefers CUDA when the installed PyTorch runtime exposes it and
    otherwise falls back to CPU. Explicit non-CUDA device strings are passed
    through so other PyTorch backends can be qualified independently.
    """

    if not isinstance(
        cuda_available,
        bool,
    ):
        raise TypeError(
            "cuda_available must be a boolean"
        )

    if not isinstance(
        device,
        str,
    ):
        raise TypeError(
            "device must be a string"
        )

    device = device.strip()

    if not device:
        raise ValueError(
            "device is required"
        )

    if device == "auto":
        return (
            "cuda:0"
            if cuda_available
            else "cpu"
        )

    if (
        device == "cuda"
        or device.startswith(
            "cuda:"
        )
    ):
        if not cuda_available:
            raise RuntimeError(
                "CUDA device was requested but "
                "the installed PyTorch runtime "
                "does not expose CUDA"
            )

    return device


RDNA_AUTO_FP16_PREFIXES = ("gfx11", "gfx12")


def resolve_gcn_arch_name(
    *,
    current_device,
    get_device_properties,
):
    """
    Read the GCN/ gfx architecture name of the active CUDA device.

    ROCm builds of PyTorch expose ``gcnArchName`` (e.g. "gfx1201:...")
    on device properties; NVIDIA builds do not expose the attribute at
    all. Returns None whenever the name cannot be read, so callers can
    treat it as "not known to be AMD".
    """

    try:
        properties = get_device_properties(current_device())
    except Exception:
        return None

    arch = getattr(properties, "gcnArchName", None)

    if isinstance(arch, str) and arch:
        return arch

    return None


def is_rdna_gcn_arch(
    gcn_arch_name,
):
    """True for RDNA3/RDNA4 gfx targets (gfx11xx/gfx12xx).

    These consumer targets emulate bfloat16 in the shader path, so
    float16 is the fast half-precision dtype there. RDNA2 and older are
    deliberately not included: untested territory.
    """

    if not isinstance(gcn_arch_name, str):
        return False

    return gcn_arch_name.startswith(RDNA_AUTO_FP16_PREFIXES)


def resolve_model_dtype(
    dtype,
    *,
    device,
    gcn_arch_name=None,
):
    """
    Resolve model precision for the selected deployment device.

    CUDA defaults to bfloat16, except on RDNA3/RDNA4 (gfx11xx/gfx12xx)
    where bfloat16 is shader-emulated and float16 is the fast path;
    pass ``gcn_arch_name`` (see resolve_gcn_arch_name) to enable that
    detection. CPU defaults to float32 for broad compatibility.
    Explicit dtype choices remain available for deployments that have
    been qualified separately.
    """

    if not isinstance(
        dtype,
        str,
    ):
        raise TypeError(
            "dtype must be a string"
        )

    dtype = dtype.strip().lower()

    if dtype not in SUPPORTED_DTYPES:
        raise ValueError(
            "dtype must be one of: "
            + ", ".join(
                sorted(
                    SUPPORTED_DTYPES
                )
            )
        )

    if dtype == "auto":
        if (
            device == "cuda"
            or device.startswith(
                "cuda:"
            )
        ):
            if is_rdna_gcn_arch(gcn_arch_name):
                return "float16"
            return "bfloat16"

        return "float32"

    aliases = {
        "bf16": "bfloat16",
        "fp16": "float16",
        "fp32": "float32",
    }

    return aliases.get(
        dtype,
        dtype,
    )


def resolve_model_resource_id(
    device,
    *,
    cuda_available,
    hip_available=False,
    current_device=None,
    get_device_properties=None,
):
    """
    Resolve the stable compute-resource identity for a Qwen deployment.

    CUDA identity is read from PyTorch's own CUDA runtime after deployment
    device resolution. The UUID is normalized to the same provider-neutral
    resource_id convention used by Companion AI hardware telemetry. HIP
    (ROCm) runtimes receive the rocm: prefix so a persisted identity never
    mislabels AMD hardware as NVIDIA.

    Non-CUDA backends return None until they have an equally stable,
    explicitly characterized resource identity.
    """

    resolved_device = (
        resolve_model_device(
            device,
            cuda_available=(
                cuda_available
            ),
        )
    )

    if not (
        resolved_device == "cuda"
        or resolved_device.startswith(
            "cuda:"
        )
    ):
        return None

    if not callable(
        get_device_properties
    ):
        raise TypeError(
            "get_device_properties must be "
            "callable for CUDA resource identity"
        )

    if resolved_device == "cuda":
        if not callable(
            current_device
        ):
            raise TypeError(
                "current_device must be callable "
                "for an unindexed CUDA device"
            )

        try:
            index = int(
                current_device()
            )
        except (
            TypeError,
            ValueError,
            RuntimeError,
        ):
            return None

    else:
        raw_index = (
            resolved_device
            .partition(":")[2]
        )

        try:
            index = int(
                raw_index
            )
        except ValueError:
            return None

        if index < 0:
            return None

    try:
        properties = (
            get_device_properties(
                index
            )
        )
    except (
        TypeError,
        ValueError,
        RuntimeError,
    ):
        return None

    uuid = getattr(
        properties,
        "uuid",
        None,
    )

    if uuid is None:
        return None

    uuid = str(
        uuid
    ).strip()

    if not uuid:
        return None

    if not uuid.startswith(
        "GPU-"
    ):
        uuid = (
            "GPU-"
            + uuid
        )

    if hip_available:
        return (
            "rocm:"
            + uuid
        )

    return (
        "nvidia:"
        + uuid
    )


def resolve_cuda_device_for_resource_id(
    resource_id,
    *,
    cuda_available,
    hip_available=False,
    device_count,
    get_device_properties,
):
    """
    Resolve one stable accelerator resource identity to the current CUDA
    index.

    Companion AI persists physical accelerator identity as
    ``nvidia:GPU-...`` (``rocm:GPU-...`` on HIP runtimes) rather than as a
    positional CUDA index. CUDA indexes
    are process/runtime enumeration details and may change independently of
    the durable configuration.

    This helper therefore enumerates the CUDA devices exposed to this
    service process, derives each device's stable resource identity through
    the same normalization used by health reporting, and returns the exact
    ``cuda:N`` device matching the configured identity.

    No fallback to another CUDA device is permitted.
    """

    if not isinstance(
        cuda_available,
        bool,
    ):
        raise TypeError(
            "cuda_available must be a boolean"
        )

    if not isinstance(
        resource_id,
        str,
    ):
        raise TypeError(
            "resource_id must be a string"
        )

    resource_id = resource_id.strip()

    if (
        not resource_id.startswith(
            (
                "nvidia:GPU-",
                "rocm:GPU-",
            )
        )
        or resource_id
        in {
            "nvidia:GPU-",
            "rocm:GPU-",
        }
    ):
        raise ValueError(
            "resource_id must be a stable "
            "NVIDIA or ROCm GPU resource "
            "identity"
        )

    if not cuda_available:
        raise RuntimeError(
            "Configured accelerator resource was "
            "requested but the installed PyTorch "
            "runtime does not expose CUDA"
        )

    if not callable(
        device_count
    ):
        raise TypeError(
            "device_count must be callable"
        )

    if not callable(
        get_device_properties
    ):
        raise TypeError(
            "get_device_properties must be callable"
        )

    try:
        count = device_count()
    except (
        TypeError,
        ValueError,
        RuntimeError,
    ) as exc:
        raise RuntimeError(
            "CUDA device inventory is unavailable"
        ) from exc

    if (
        isinstance(
            count,
            bool,
        )
        or not isinstance(
            count,
            int,
        )
        or count < 0
    ):
        raise RuntimeError(
            "CUDA device inventory returned "
            "an invalid device count"
        )

    matches = []

    for index in range(
        count
    ):
        candidate = (
            resolve_model_resource_id(
                f"cuda:{index}",
                cuda_available=True,
                hip_available=hip_available,
                get_device_properties=(
                    get_device_properties
                ),
            )
        )

        if candidate == resource_id:
            matches.append(
                index
            )

    if not matches:
        raise RuntimeError(
            "Configured accelerator resource is "
            "not available to this service"
        )

    if len(matches) != 1:
        raise RuntimeError(
            "Configured accelerator resource identity "
            "is ambiguous"
        )

    return (
        f"cuda:{matches[0]}"
    )


def apply_roc_miopen_defaults(
    environ,
    *,
    hip_available,
):
    """
    Default MIOpen to its fast kernel find mode on ROCm runtimes.

    MIOpen's default find mode exhaustively searches (and caches) every
    candidate convolution kernel the first time it sees a new input
    shape. Consumer RDNA targets ship without tuned MIOpen kernels, so
    every fresh shape - and token-level streaming produces a new shape
    per decode window - pays a full solver search. Measured on an RX
    9070 XT (gfx1201) this dominated synthesis by roughly 25x (RTF
    0.04-0.10 versus 1.13 with the fast find mode).

    setdefault semantics are deliberate: an operator who exports
    MIOPEN_FIND_MODE explicitly (any value) keeps their choice.

    Returns the effective value of MIOPEN_FIND_MODE after the
    defaulting, or None when the runtime is not ROCm.
    """

    if not isinstance(
        hip_available,
        bool,
    ):
        raise TypeError(
            "hip_available must be a boolean"
        )

    if not hip_available:
        return None

    environ.setdefault(
        "MIOPEN_FIND_MODE",
        "FAST",
    )

    return environ["MIOPEN_FIND_MODE"]
