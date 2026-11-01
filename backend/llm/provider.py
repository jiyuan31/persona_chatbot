import re
from collections.abc import Awaitable, Callable
from typing import Any, Protocol, TypeVar

import httpx
from google import genai
from google.genai import types
from pydantic import BaseModel, ValidationError


T = TypeVar("T", bound=BaseModel)
ModelContents = str | list[str | types.Part | types.Content]
# Receives the whole text generated so far, each time a chunk arrives.
TextCallback = Callable[[str], Awaitable[None]]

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
        on_text: TextCallback | None = None,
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
        on_text: TextCallback | None = None,
    ) -> T:
        if model.startswith("gemma"):
            # Gemma rejects larger schemas that carry many length and range
            # limits (400 INVALID_ARGUMENT), so it gets a simplified copy.
            # The full model still validates the reply below.
            config = types.GenerateContentConfig(
                system_instruction=system_instruction,
                temperature=temperature,
                response_mime_type="application/json",
                response_json_schema=gemma_json_schema(response_schema),
            )
        else:
            config = types.GenerateContentConfig(
                system_instruction=system_instruction,
                temperature=temperature,
                response_mime_type="application/json",
                response_schema=response_schema,
            )
        if on_text is not None:
            text = await self._stream_text(
                model=model,
                contents=contents,
                config=config,
                on_text=on_text,
            )
            return _parse_structured(text, response_schema)

        try:
            response = await self.client.aio.models.generate_content(
                model=model,
                contents=contents,
                config=config,
            )
        except Exception as exc:
            raise translate_provider_error(exc) from exc

        parsed: Any = getattr(response, "parsed", None)
        if parsed is not None:
            try:
                return response_schema.model_validate(parsed)
            except ValidationError as exc:
                raise InvalidModelOutputError(
                    "The model returned invalid structured content."
                ) from exc
        return _parse_structured(response.text, response_schema)

    async def _stream_text(
        self,
        *,
        model: str,
        contents: ModelContents,
        config: types.GenerateContentConfig,
        on_text: TextCallback,
    ) -> str:
        """Collect a streamed reply, passing the text so far to ``on_text``.

        Only provider errors are translated: an error raised by ``on_text``
        is not a model failure and must not move the request to another model.
        """
        try:
            stream = await self.client.aio.models.generate_content_stream(
                model=model,
                contents=contents,
                config=config,
            )
        except Exception as exc:
            raise translate_provider_error(exc) from exc
        text = ""
        while True:
            try:
                chunk = await anext(stream)
            except StopAsyncIteration:
                return text
            except Exception as exc:
                raise translate_provider_error(exc) from exc
            if chunk.text:
                text += chunk.text
                await on_text(text)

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


_SCHEMA_LIMITS = frozenset(
    {"maxLength", "minLength", "maximum", "minimum", "maxItems", "minItems"}
)


def gemma_json_schema(response_schema: type[BaseModel]) -> dict[str, Any]:
    """The response JSON schema with ``$ref``s inlined and limits removed."""
    schema = response_schema.model_json_schema()
    definitions = schema.pop("$defs", {})

    def simplify(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                referenced = definitions[node["$ref"].rsplit("/", 1)[-1]]
                siblings = {k: v for k, v in node.items() if k != "$ref"}
                return simplify({**referenced, **siblings})
            simplified = {}
            for key, value in node.items():
                if key == "properties":
                    # Field names, not keywords: keep every one.
                    simplified[key] = {
                        name: simplify(field) for name, field in value.items()
                    }
                elif key not in _SCHEMA_LIMITS:
                    simplified[key] = simplify(value)
            return simplified
        if isinstance(node, list):
            return [simplify(item) for item in node]
        return node

    return simplify(schema)


def _parse_structured(text: str | None, response_schema: type[T]) -> T:
    if not text:
        raise InvalidModelOutputError(
            "The model returned no structured content."
        )
    try:
        return response_schema.model_validate_json(text)
    except ValidationError as exc:
        # Some models (Gemma) wrap the JSON in a Markdown code fence, or
        # leave a stray closing fence after it, even in JSON mode.
        unfenced = _CODE_FENCE.sub("", text).strip()
        if unfenced != text.strip():
            try:
                return response_schema.model_validate_json(unfenced)
            except ValidationError:
                pass
        raise InvalidModelOutputError(
            "The model returned invalid structured content."
        ) from exc


_CODE_FENCE = re.compile(r"^\s*```[a-zA-Z]*\s*|\s*```\s*$")
