from enum import Enum
from typing import Generic, TypeVar

from pydantic import BaseModel, Field


class LLMTask(str, Enum):
    SAFETY_CLASSIFICATION = "safety_classification"
    GMMAR_ANALYSIS = "gmmar_analysis"
    CHAT_RESPONSE = "chat_response"
    MEMORY_EXTRACTION = "memory_extraction"
    SUMMARIZATION = "summarization"
    ACTIVITY_SELECTION = "activity_selection"
    AUDIO_TRANSCRIPTION = "audio_transcription"
    REMINDER_EXTRACTION = "reminder_extraction"


class FailureType(str, Enum):
    RETRYABLE = "retryable"
    NON_RETRYABLE = "non_retryable"
    INVALID_OUTPUT = "invalid_output"


class ModelRoute(BaseModel):
    provider: str = "gemini"
    model: str = Field(min_length=1)
    priority: int = Field(default=1, ge=1)
    timeout_seconds: float = Field(default=30.0, gt=0)
    maximum_attempts: int = Field(default=1, ge=1, le=2)
    maximum_concurrency: int = Field(default=10, ge=1)
    enabled: bool = True
    capabilities: set[str] = Field(
        default_factory=lambda: {"text", "structured_output"}
    )


class RoutingAttempt(BaseModel):
    provider: str
    model: str
    succeeded: bool
    latency_ms: int = Field(ge=0)
    failure_type: FailureType | None = None
    error_code: int | None = None


T = TypeVar("T")


class RoutedResult(BaseModel, Generic[T]):
    value: T
    provider: str
    model: str
    attempts: list[RoutingAttempt] = Field(default_factory=list)
