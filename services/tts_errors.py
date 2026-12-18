"""Error types raised by the Qwen TTS sidecar service."""



class QwenServiceRequestError(
    ValueError
):
    """
    The HTTP request does not satisfy the runtime synthesis contract.
    """


class QwenVoiceAssetNotFound(
    FileNotFoundError
):
    """
    The requested canonical Qwen voice asset does not exist.
    """


class QwenVoiceAssetError(
    ValueError
):
    """
    A canonical Qwen voice asset exists but is invalid.
    """


class QwenVoiceProvisioningConflict(
    ValueError
):
    """
    One operation_id was replayed with different canonical source material.
    """


class QwenVoiceProvisioningError(
    RuntimeError
):
    """
    Provider-owned Qwen runtime voice assets could not be durably provisioned.
    """


class QwenRuntimeModelMismatch(
    ValueError
):
    """
    Request configuration does not match the resident runtime model.
    """


class QwenRuntimeSynthesisError(
    RuntimeError
):
    """
    Qwen runtime synthesis failed after request validation.
    """
