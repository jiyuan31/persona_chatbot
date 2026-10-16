from pydantic import BaseModel, Field


class SpeechTranscript(BaseModel):
    text: str = Field(min_length=1, max_length=10_000)
    language: str