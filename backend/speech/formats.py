SUPPORTED_AUDIO_TYPES = {
    "audio/wav",
    "audio/webm",
    "audio/mpeg",
    "audio/mp4",
    "audio/ogg",
    "audio/aac",
    "audio/flac",
    "audio/aiff",
    "audio/pcm",
}

MIME_ALIASES = {
    "pcm16": "audio/pcm",
    "audio/pcm16": "audio/pcm",
    "audio/x-wav": "audio/wav",
    "audio/wave": "audio/wav",
    "audio/x-m4a": "audio/mp4",
    "audio/m4a": "audio/mp4",
    "audio/opus": "audio/ogg",
    "audio/mp3": "audio/mpeg",
    "audio/l16": "audio/pcm",
    "audio/x-pcm": "audio/pcm",
}


def detect_audio_mime_type(content: bytes) -> str | None:
    if content.startswith(b"RIFF") and content[8:12] == b"WAVE":
        return "audio/wav"
    if content.startswith(b"\x1a\x45\xdf\xa3"):
        return "audio/webm"
    if content.startswith(b"OggS"):
        return "audio/ogg"
    if content.startswith(b"fLaC"):
        return "audio/flac"
    if content.startswith(b"FORM") and content[8:12] in {b"AIFF", b"AIFC"}:
        return "audio/aiff"
    if len(content) >= 12 and content[4:8] == b"ftyp":
        return "audio/mp4"
    if content.startswith(b"ID3") or (
        len(content) >= 2
        and content[0] == 0xFF
        and content[1] & 0xE0 == 0xE0
    ):
        return "audio/mpeg"
    return None


def resolve_audio_mime_type(
    declared_type: str | None,
    content: bytes,
) -> str | None:
    declared = (declared_type or "").split(";", maxsplit=1)[0].strip().lower()
    declared = MIME_ALIASES.get(declared, declared)
    if declared in SUPPORTED_AUDIO_TYPES:
        if declared == "audio/pcm":
            return "audio/pcm;rate=24000"
        return declared
    detected = detect_audio_mime_type(content)
    if detected is not None:
        return detected

    if (
        declared in {"application/octet-stream", "application/binary"}
        and len(content) >= 960
        and len(content) % 2 == 0
    ):
        return "audio/pcm;rate=24000"
    return None