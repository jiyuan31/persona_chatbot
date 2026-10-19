from typing import Any, Protocol, TypeVar

import httpx
from google import genai
from google.genai import types
from pydantic import BaseModel, ValidationError


T = TypeVar("T", bound=BaseModel)
ModelContents = str | list[str | types.Part | types.Content]

RETRYABLE_STATUS_CODES = {408, 429, 500, 502, 503, 504}
NON_RETRYABLE_STATUS_CODES = {400, 401, 403, 404, 422}
STATUS_NAMES = {
    "DEADLINE_EXCEEDED": 504,
    "INTERNAL": 500,
    "RESOURCE_EXHAUSTED": 429,
    "UNAVAILABLE": 503,
}


class LLMProviderError(RuntimeError):
    """Base exception for errors returned by a model provider."""


class RetryableLLMError(LLMProviderError):
    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        retry_after_seconds: float | None = None,
    ) -> None:
        self.status_code = status_code
        self.retry_after_seconds = retry_after_seconds
        super().__init__(message)


class NonRetryableLLMError(LLMProviderError):
    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
    ) -> None:
        self.status_code = status_code
        super().__init__(message)


class InvalidModelOutputError(LLMProviderError):
    """Raised when a successful provider response violates its output contract."""


class LLMProvider(Protocol):
    async def generate_structured(
        self,
        *,
        model: str,
        contents: ModelContents,
        system_instruction: str,
        response_schema: type[T],
        temperature: float,
    ) -> T: ...

    async def generate_text(
        self,
        *,
        model: str,
        contents: ModelContents,
        temperature: float,
    ) -> str: ...


def _status_code(exception: Exception) -> int | None:
    response = getattr(exception, "response", None)
    for value in (
        getattr(exception, "status_code", None),
        getattr(exception, "code", None),
        getattr(response, "status_code", None),
    ):
        if isinstance(value, int):
            return value
        if isinstance(value, str) and value.upper() in STATUS_NAMES:
            return STATUS_NAMES[value.upper()]
        enum_value = getattr(value, "value", None)
        if isinstance(enum_value, int):
            return enum_value
    return None


def _retry_after_seconds(exception: Exception) -> float | None:
    response = getattr(exception, "response", None)
    headers = (
        getattr(exception, "headers", None)
        or getattr(response, "headers", None)
    )
    if headers is None:
        return None

    value = headers.get("retry-after")
    if value is None:
        return None
    try:
        return max(0.0, float(value))
    except (TypeError, ValueError):
        return None


def translate_provider_error(exception: Exception) -> LLMProviderError:
    if isinstance(exception, LLMProviderError):
        return exception

    status_code = _status_code(exception)
    if status_code in RETRYABLE_STATUS_CODES:
        return RetryableLLMError(
            "The model is temporarily unavailable.",
            status_code=status_code,
            retry_after_seconds=_retry_after_seconds(exception),
        )
    if status_code in NON_RETRYABLE_STATUS_CODES:
        return NonRetryableLLMError(
            "The model request was rejected.",
            status_code=status_code,
        )
    if isinstance(
        exception,
        (
            TimeoutError,
            ConnectionError,
            httpx.TimeoutException,
            httpx.TransportError,
        ),
    ):
        return RetryableLLMError(
            "The model request timed out or was interrupted."
        )
    return NonRetryableLLMError(
        "The model provider returned an unexpected error."
    )


class GeminiProvider:
    def __init__(self, *, client: genai.Client) -> None:
        self.client = client

    async def generate_structured(
        self,
        *,
        model: str,
        contents: ModelContents,
        system_instruction: str,
        response_schema: type[T],
        temperature: float,
    ) -> T:
        try:
            response = await self.client.aio.models.generate_content(
                model=model,
                contents=contents,
                config=types.GenerateContentConfig(
                    system_instruction=system_instruction,
                    temperature=temperature,
                    response_mime_type="application/json",
                    response_schema=response_schema,
                ),
            )
        except Exception as exc:
            raise translate_provider_error(exc) from exc

        try:
            parsed: Any = getattr(response, "parsed", None)
            if parsed is not None:
                return response_schema.model_validate(parsed)
            if not response.text:
                raise InvalidModelOutputError(
                    "The model returned no structured content."
                )
            return response_schema.model_validate_json(response.text)
        except ValidationError as exc:
            raise InvalidModelOutputError(
                "The model returned invalid structured content."
            ) from exc

    async def generate_text(
        self,
        *,
        model: str,
        contents: ModelContents,
        temperature: float,
    ) -> str:
        try:
            response = await self.client.aio.models.generate_content(
                model=model,
                contents=contents,
                config=types.GenerateContentConfig(
                    temperature=temperature,
                ),
            )
        except Exception as exc:
            raise translate_provider_error(exc) from exc

        text = (response.text or "").strip()
        if not text:
            raise InvalidModelOutputError(
                "The model returned no text."
            )
        return text
