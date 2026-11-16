from dataclasses import asdict, dataclass
from typing import Any, Literal


FieldType = Literal["choice", "boolean"]


@dataclass(frozen=True)
class AccessibilityOption:
    value: Any
    label: str
    description: str = ""


@dataclass(frozen=True)
class AccessibilityField:
    key: str
    field_type: FieldType
    default: Any
    question: str
    instruction: str = ""
    options: tuple[AccessibilityOption, ...] = ()

    def public_definition(self) -> dict[str, Any]:
        result = asdict(self)
        result["options"] = [asdict(option) for option in self.options]
        return result


ACCESSIBILITY_FIELDS: tuple[AccessibilityField, ...] = (
    AccessibilityField(
        key="font_size",
        field_type="choice",
        default="large",
        question="How large should text appear?",
        instruction="Choose the size that is easiest to read.",
        options=(
            AccessibilityOption("normal", "Normal"),
            AccessibilityOption("large", "Large"),
            AccessibilityOption("extra_large", "Extra large"),
        ),
    ),
    AccessibilityField(
        key="high_contrast",
        field_type="boolean",
        default=True,
        question="Use stronger text and control contrast?",
        options=(
            AccessibilityOption(True, "Yes, use stronger contrast"),
            AccessibilityOption(False, "Use standard contrast"),
        ),
    ),
    AccessibilityField(
        key="voice_input_enabled",
        field_type="boolean",
        default=True,
        question="Allow push-to-talk voice messages?",
        instruction=(
            "Recording starts only after you press the microphone control. "
            "Typing is always available."
        ),
        options=(
            AccessibilityOption(True, "Yes, allow voice messages"),
            AccessibilityOption(False, "No, use text only"),
        ),
    ),
    AccessibilityField(
        key="spoken_responses_enabled",
        field_type="boolean",
        default=False,
        question="Read replies aloud?",
        # Spoken by the browser's own voices (frontend-next/lib/speech.ts):
        # no audio is generated on the server and nothing more is sent.
        instruction=(
            "Each new reply is read aloud, and every reply gets a Listen "
            "button. Replies stay visible as text. This uses your device's "
            "voices."
        ),
        options=(
            AccessibilityOption(True, "Yes, read replies aloud"),
            AccessibilityOption(False, "No, text only"),
        ),
    ),
    AccessibilityField(
        key="speech_rate",
        field_type="choice",
        default="slow",
        question="How fast should replies be read?",
        options=(
            AccessibilityOption("very_slow", "Very slowly"),
            AccessibilityOption("slow", "Slowly"),
            AccessibilityOption("normal", "Normal speed"),
        ),
    ),
    AccessibilityField(
        key="language",
        field_type="choice",
        default="en-US",
        question="Which language will you speak in voice messages?",
        # Only for transcription. Replies are written, and read aloud, in the
        # profile's language (About you), which may differ: someone may read
        # Chinese best and still speak English, or the other way round.
        instruction=(
            "This is the language you speak. Replies are written and read "
            "aloud in the language you chose in About you."
        ),
        # Singapore English and Chinese until the app focused on the United
        # States; saved values are converted by LEGACY_VALUES (validation.py).
        options=(
            AccessibilityOption("en-US", "English"),
            AccessibilityOption("zh-CN", "Chinese (中文)"),
        ),
    ),
    AccessibilityField(
        key="confirm_voice_transcript",
        field_type="boolean",
        default=True,
        question="Check the transcript before sending voice messages?",
        instruction=(
            "Voice transcripts are always shown. This setting controls "
            "whether you must confirm before sending."
        ),
        options=(
            AccessibilityOption(True, "Yes, ask me to confirm"),
            AccessibilityOption(False, "No, send after showing the transcript"),
        ),
    ),
)

ACCESSIBILITY_FIELDS_BY_KEY = {
    field.key: field for field in ACCESSIBILITY_FIELDS
}


def get_accessibility_defaults() -> dict[str, Any]:
    return {field.key: field.default for field in ACCESSIBILITY_FIELDS}


def get_public_accessibility_schema() -> list[dict[str, Any]]:
    return [field.public_definition() for field in ACCESSIBILITY_FIELDS]