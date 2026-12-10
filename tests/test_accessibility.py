import asyncio
from io import BytesIO

import pytest
from fastapi import UploadFile
from starlette.datastructures import Headers
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.accessibility.definition import get_accessibility_defaults
from backend.accessibility.repository import AccessibilityRepository
from backend.accessibility.validation import (
    AccessibilityValidationError,
    validate_accessibility_values,
)
from backend.database.base import Base
from backend.database.models import User
from backend.speech.formats import resolve_audio_mime_type
from backend.speech.transcription import prepare_audio_for_gemini
from backend.speech.policy import voice_transcript_requires_confirmation


def test_accessibility_validation_returns_safe_defaults():
    values = validate_accessibility_values({})
    assert values == get_accessibility_defaults()
    assert values["font_size"] == "large"
    assert values["high_contrast"] is False
    assert values["voice_input_enabled"] is True
    assert values["spoken_responses_enabled"] is False
    assert values["confirm_voice_transcript"] is True


@pytest.mark.parametrize(
    "submitted",
    [
        {"font_size": "tiny"},
        {"high_contrast": 1},
        {"unknown": True},
        {"spoken_responses_enabled": "yes"},
    ],
)
def test_accessibility_validation_rejects_unsupported_values(submitted):
    with pytest.raises(AccessibilityValidationError):
        validate_accessibility_values(submitted)


def test_spoken_replies_can_be_turned_on():
    values = validate_accessibility_values(
        {"spoken_responses_enabled": True, "speech_rate": "very_slow"}
    )
    assert values["spoken_responses_enabled"] is True
    assert values["speech_rate"] == "very_slow"


def test_voice_transcript_confirmation_policy():
    assert voice_transcript_requires_confirmation(
        text="I would like to go for a walk",
        preferences={"confirm_voice_transcript": False},
    ) is False
    assert voice_transcript_requires_confirmation(
        text="I took metformin today",
        preferences={"confirm_voice_transcript": False},
    ) is True
    assert voice_transcript_requires_confirmation(
        text="hello",
        preferences={},
    ) is True


def test_accessibility_preferences_persist_per_user():
    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        repository = AccessibilityRepository()
        submitted = validate_accessibility_values(
            {"font_size": "extra_large", "confirm_voice_transcript": False}
        )

        async with sessions() as session:
            async with session.begin():
                session.add(User(id="accessibility-user"))
            async with session.begin():
                saved = await repository.save_for_user(
                    session=session,
                    user_id="accessibility-user",
                    values=submitted,
                )
            async with session.begin():
                loaded = await repository.get_by_user(
                    session=session,
                    user_id="accessibility-user",
                )

        assert saved["version"] == 1
        assert loaded["values"]["font_size"] == "extra_large"
        assert loaded["values"]["confirm_voice_transcript"] is False
        await engine.dispose()

    asyncio.run(run())


def test_transcription_endpoint_returns_text_only(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    import backend.main as main

    class FakeTranscriber:
        def __init__(self):
            self.call = None

        async def transcribe(self, **kwargs):
            self.call = kwargs
            return SpeechTranscript(text="I feel dizzy", language=kwargs["language"])

    from backend.speech.models import SpeechTranscript

    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        provider = FakeTranscriber()
        monkeypatch.setattr(main, "speech_to_text_provider", provider)

        async with sessions() as session:
            response = await main.transcribe_speech(
                audio=UploadFile(
                    filename="voice.webm",
                    file=BytesIO(b"\x1a\x45\xdf\xa3raw webm bytes"),
                    headers=Headers({"content-type": "pcm16"}),
                ),
                # Sent by a page opened before the voice languages became
                # en-US and zh-CN: still accepted, as en-US.
                language="en-SG",
                user_id="voice-user",
                session=session,
            )

        assert response.text == "I feel dizzy"
        assert response.language == "en-US"
        assert provider.call["audio"] == b"\x1a\x45\xdf\xa3raw webm bytes"
        assert provider.call["mime_type"] == "audio/pcm;rate=24000"
        await engine.dispose()

    asyncio.run(run())


@pytest.mark.parametrize(
    ("declared", "content", "expected"),
    [
        ("audio/webm;codecs=opus", b"", "audio/webm"),
        ("application/octet-stream", b"OggSrest", "audio/ogg"),
        ("pcm16", b"\x00\x00" * 2400, "audio/pcm;rate=24000"),
        ("audio/pcm", b"\x00\x00" * 2400, "audio/pcm;rate=24000"),
        ("application/octet-stream", b"\x00\x00" * 2400, "audio/pcm;rate=24000"),
        ("application/octet-stream", b"not audio", None),
    ],
)
def test_audio_mime_resolution(declared, content, expected):
    actual = resolve_audio_mime_type(declared, content)
    if expected is None:
        assert actual is None
    else:
        assert actual == expected


def test_pcm_is_wrapped_as_wav_with_its_sample_rate():
    import wave

    audio = b"\x00\x00" * 2400
    wav_bytes, mime_type = prepare_audio_for_gemini(
        audio=audio,
        mime_type="audio/pcm;rate=24000",
    )

    with wave.open(BytesIO(wav_bytes), "rb") as wav_file:
        assert wav_file.getnchannels() == 1
        assert wav_file.getsampwidth() == 2
        assert wav_file.getframerate() == 24000
        assert wav_file.readframes(wav_file.getnframes()) == audio
    assert mime_type == "audio/wav"

def test_the_old_voice_message_language_is_dropped_not_refused():
    # "Which language will you speak in voice messages?" was withdrawn: a page
    # still showing it, or settings saved with it, save without it.
    values = validate_accessibility_values({"language": "zh-CN", "font_size": "large"})
    assert "language" not in values and values["font_size"] == "large"
    with pytest.raises(AccessibilityValidationError):
        validate_accessibility_values({"no_such_setting": True})


def test_voice_messages_are_written_in_the_language_spoken():
    from backend.speech.transcription import TRANSCRIPTION_INSTRUCTION

    assert "in the language it was" in TRANSCRIPTION_INSTRUCTION
    assert "Never translate" in TRANSCRIPTION_INSTRUCTION
    assert "requested language" not in TRANSCRIPTION_INSTRUCTION


def test_a_saved_option_that_was_withdrawn_reads_as_the_default():
    # A value saved before its option was withdrawn (as spoken replies once
    # were) made every GET /users/me/accessibility for that user fail with a
    # 500. Here: a speech rate and a contrast value that are not offered.
    saved = {
        "font_size": "extra_large",
        "speech_rate": "very_fast",
        "high_contrast": "no",
    }
    values = validate_accessibility_values(
        saved, reject_unknown_fields=False, invalid_as_default=True
    )
    assert values["speech_rate"] == "slow"
    assert values["high_contrast"] is False
    assert values["font_size"] == "extra_large"
    # Saving it again is still refused.
    with pytest.raises(AccessibilityValidationError):
        validate_accessibility_values(saved)
