from io import BytesIO
import re
import wave

from google.genai import types

from ..llm.models import LLMTask
from ..llm.router import ModelRouter
from .models import SpeechTranscript


# The language spoken, not a chosen one: asked to write "in the requested
# language", the model could translate, and the user would review words they
# never said. The user's preferred language (About you) goes along only as a
# hint for short or unclear clips.
TRANSCRIPTION_INSTRUCTION = """
Transcribe the supplied audio exactly as spoken, in the language it was
spoken in. Never translate: Chinese stays Chinese (simplified characters),
English stays English, and a mix stays a mix. The language hint is only the
user's usual language, for a clip too short or unclear to tell.
Return only the words that were spoken. Preserve negation, uncertainty,
names, and medication names exactly as heard. Do not answer, summarize,
correct, or provide advice. If speech cannot be understood, return no text.
"""

# "<noise>", "[silence]", "(inaudible)": the model labelling the sound, not
# words the user said. Treated as no words, so nothing is sent.
_SOUND_LABEL = re.compile(r"^\s*(?:[<\[(][^<>\[\]()]{0,40}[>\])]\s*)+$")


def spoken_words(text: str) -> str:
    """The transcript, or "" when it is only labels for sounds."""
    return "" if _SOUND_LABEL.match(text) else text.strip()


def prepare_audio_for_gemini(
    *,
    audio: bytes,
    mime_type: str,
) -> tuple[bytes, str]:
    if not mime_type.startswith("audio/pcm"):
        return audio, mime_type
    if len(audio) % 2:
        raise ValueError("16-bit PCM audio must have an even byte count.")

    rate_match = re.search(r"rate=(\d+)", mime_type)
    sample_rate = int(rate_match.group(1)) if rate_match else 24_000
    output = BytesIO()
    with wave.open(output, "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(audio)
    return output.getvalue(), "audio/wav"


class GeminiSpeechToText:
    def __init__(self, *, router: ModelRouter) -> None:
        self.router = router

    async def transcribe(
        self,
        *,
        audio: bytes,
        mime_type: str,
        language: str,
    ) -> SpeechTranscript:
        prepared_audio, prepared_mime_type = prepare_audio_for_gemini(
            audio=audio,
            mime_type=mime_type,
        )
        routed = await self.router.generate_text(
            task=LLMTask.AUDIO_TRANSCRIPTION,
            contents=[
                f"{TRANSCRIPTION_INSTRUCTION}\nLanguage hint: {language}.",
                types.Part.from_bytes(
                    data=prepared_audio,
                    mime_type=prepared_mime_type,
                ),
            ],
            temperature=0.0,
            required_capabilities={"text", "audio"},
        )
        return SpeechTranscript(text=spoken_words(routed.value), language=language)