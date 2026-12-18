"""FastAPI transport for the Qwen TTS service."""


from tts_errors import (
    QwenRuntimeModelMismatch,
    QwenRuntimeSynthesisError,
    QwenServiceRequestError,
    QwenVoiceAssetError,
    QwenVoiceAssetNotFound,
    QwenVoiceProvisioningConflict,
    QwenVoiceProvisioningError,
)
from tts_runtime import (
    QwenRuntimeService,
)


def create_app(
    service,
):
    """
    Build the FastAPI transport around an already loaded runtime service.
    """

    if not isinstance(
        service,
        QwenRuntimeService,
    ):
        raise TypeError(
            "service must be a "
            "QwenRuntimeService"
        )

    from fastapi import (
        FastAPI,
        HTTPException,
        Response,
    )

    app = FastAPI(
        title="Companion AI Qwen TTS Service",
        version="1",
    )

    @app.get(
        "/health"
    )
    def health():
        return (
            service.health_payload()
        )

    @app.post(
        "/api/voices/provision"
    )
    def provision_voice(
        payload: dict,
    ):
        try:
            return (
                service
                .provision_voice(
                    payload
                )
            )

        except QwenVoiceProvisioningConflict as exc:
            raise HTTPException(
                status_code=409,
                detail=str(exc),
            ) from exc

        except QwenServiceRequestError as exc:
            raise HTTPException(
                status_code=400,
                detail=str(exc),
            ) from exc

        except (
            QwenVoiceAssetError,
            QwenVoiceAssetNotFound,
            QwenVoiceProvisioningError,
        ) as exc:
            raise HTTPException(
                status_code=503,
                detail=str(exc),
            ) from exc

    @app.post(
        "/api/synthesize"
    )
    def synthesize(
        payload: dict,
    ):
        try:
            content = (
                service.synthesize(
                    payload
                )
            )

        except QwenVoiceAssetNotFound as exc:
            raise HTTPException(
                status_code=404,
                detail=str(exc),
            ) from exc

        except (
            QwenServiceRequestError,
            QwenVoiceAssetError,
        ) as exc:
            raise HTTPException(
                status_code=400,
                detail=str(exc),
            ) from exc

        except QwenRuntimeModelMismatch as exc:
            raise HTTPException(
                status_code=409,
                detail=str(exc),
            ) from exc

        except QwenRuntimeSynthesisError as exc:
            raise HTTPException(
                status_code=503,
                detail=str(exc),
            ) from exc

        return Response(
            content=content,
            media_type="audio/wav",
        )

    return app
