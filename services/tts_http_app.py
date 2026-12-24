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


def create_app(
    service,
):
    """
    Build the FastAPI transport around an already loaded runtime service.

    Any engine exposing the runtime service contract is accepted
    (QwenRuntimeService and FasterQwenRuntimeService); the streaming
    endpoint is only served by engines that implement synthesize_stream.
    """

    for required in (
        "synthesize",
        "provision_voice",
        "health_payload",
    ):
        if not callable(
            getattr(service, required, None)
        ):
            raise TypeError(
                "service must implement the "
                "runtime service contract"
            )

    from fastapi import (
        FastAPI,
        HTTPException,
        Response,
    )
    from starlette.responses import (
        StreamingResponse,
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

    @app.post(
        "/api/synthesize/stream"
    )
    def synthesize_stream(
        payload: dict,
    ):
        synthesize_stream_impl = (
            getattr(
                service,
                "synthesize_stream",
                None,
            )
        )

        if not callable(
            synthesize_stream_impl
        ):
            raise HTTPException(
                status_code=501,
                detail=(
                    "The resident runtime engine"
                    " does not support token"
                    " streaming"
                ),
            )

        try:
            events = (
                synthesize_stream_impl(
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

        def ndjson():
            import json

            for event in events:
                yield (
                    json.dumps(
                        event,
                        separators=(",", ":"),
                    )
                    + "\n"
                )

        return StreamingResponse(
            ndjson(),
            media_type="application/x-ndjson",
        )

    return app
