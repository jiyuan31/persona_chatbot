from io import BytesIO
import re
import wave

from google import genai
from google.genai import types

from .models import SpeechTranscript


TRANSCRIPTION_INSTRUCTION = """
Transcribe the supplied audio into text in the requested language.
Return only the words that were spoken. Preserve negation, uncertainty,
names, and medication names exactly as heard. Do not answer, summarize,
correct, or provide advice. If speech cannot be understood, return no text.
"""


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
    def __init__(self, *, client: genai.Client, model: str) -> None:
        self.client = client
        self.model = model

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
        response = await self.client.aio.models.generate_content(
            model=self.model,
            contents=[
                f"{TRANSCRIPTION_INSTRUCTION}\nLanguage: {language}.",
                types.Part.from_bytes(
                    data=prepared_audio,
                    mime_type=prepared_mime_type,
                ),
            ],
            config=types.GenerateContentConfig(temperature=0.0),
        )
        text = (response.text or "").strip()
        if not text:
            raise ValueError("No speech could be transcribed.")
        return SpeechTranscript(text=text, language=language)