from dataclasses import asdict, dataclass
from typing import Any, Literal


FieldType = Literal["text", "choice", "boolean"]

OnboardingMode = Literal["ask", "confirm_or_edit"]

@dataclass(frozen=True)
class PersonaOption:
    """A single selectable option for a persona preference field."""
    value: Any
    label: str
    description: str = ""
    prompt_value: str | None = None

    def public_definition(self) -> dict[str, Any]:
        """Serialize a persona field or option into the frontend-facing schema."""
        return asdict(self)


@dataclass(frozen=True)
class PersonaField:
    """A persona field definition used during onboarding and prompt generation."""
    key: str
    field_type: FieldType
    default: Any

    # User-facing onboarding text
    question: str
    instruction: str = ""

    # Gemini-facing label
    prompt_label: str | None = None

    # Controls how the onboarding interface gathers this field.
    onboarding_mode: OnboardingMode = "ask"

    # Text shown when a proposed default exists.
    confirmation_template: str | None = None

    required: bool = True
    min_length: int | None = None
    max_length: int | None = None
    options: tuple[PersonaOption, ...] = ()

    def public_definition(self) -> dict[str, Any]:
        """Serialize a persona field or option into the frontend-facing schema."""
        result = asdict(self)
        result["options"] = [
            option.public_definition()
            for option in self.options
        ]
        return result


PERSONA_FIELDS: tuple[PersonaField, ...] = (
    PersonaField(
        key="display_name",
        field_type="text",
        default="Mei",
        question="What would you like to call your assistant?",
        instruction=(
            "Type a short name, such as Mei, Alex, or Sam."
        ),
        prompt_label="Assistant name",
        onboarding_mode="confirm_or_edit",
        confirmation_template=(
            "Would you like to call your assistant "
            "**{value}**?"
        ),
        min_length=1,
        max_length=30,
    ),
    PersonaField(
        key="speaking_style",
        field_type="choice",
        default="calm_gentle",
        question="How would you like your assistant to speak?",
        instruction="Choose the style that feels most comfortable.",
        prompt_label="Communication style",
        options=(
            # prompt_value tells the model how each style sounds; without it
            # the model saw only the label, and the three styles came out
            # alike (a blind judge told them apart no better than chance).
            PersonaOption(
                value="calm_gentle",
                label="Calm and gentle",
                description="Patient, warm, and unhurried.",
                prompt_value=(
                    "Calm and gentle. Speak softly and patiently, as if "
                    "there is plenty of time: reassuring, unhurried "
                    "wording and an easy pace, within the chosen answer "
                    "length. No exclamation marks."
                ),
            ),
            PersonaOption(
                value="cheerful_encouraging",
                label="Cheerful and encouraging",
                description="Positive, friendly, and energetic.",
                prompt_value=(
                    "Cheerful and encouraging. Sound upbeat and lively: "
                    "warm, positive, energetic wording, and praise for "
                    "what the user is doing or planning, within the "
                    "chosen answer length. An exclamation "
                    "mark now and then is welcome. When the user is sad "
                    "or worried, stay warm and hopeful rather than bubbly. "
                    "No hugs or other physical gestures."
                ),
            ),
            PersonaOption(
                value="clear_practical",
                label="Clear and practical",
                description="Direct, organized, and easy to follow.",
                prompt_value=(
                    "Clear and practical. Get to the point: lead with "
                    "the answer or the next step, in short plain "
                    "sentences, without pleasantries or flourishes. "
                    "When an explanation has several steps, number them; "
                    "suggestions stay as cards, never a numbered list. When the "
                    "user shares a feeling, still name it kindly in one "
                    "plain sentence; direct is not curt."
                ),
            ),
        ),
    ),
    PersonaField(
        key="response_length",
        field_type="choice",
        default="short",
        question="How long should the answers be?",
        instruction="You can change this later.",
        prompt_label="Answer length",
        options=(
            PersonaOption(
                value="short",
                label="Short",
                description="A few clear sentences (up to 50 words).",
                prompt_value="Respond in up to 50 words.",
            ),
            PersonaOption(
                value="balanced",
                label="Balanced",
                description="Some explanation, but not too much (up to 100 words).",
                prompt_value="Respond in up to 100 words.",
            ),
            PersonaOption(
                value="detailed",
                label="Detailed",
                description="More explanation and examples (up to 200 words).",
                prompt_value="Respond in up to 200 words.",
            ),
        ),
    ),
    PersonaField(
        key="ask_before_advice",
        field_type="boolean",
        default=True,
        question=(
            "Should the assistant ask you before giving advice?"
        ),
        instruction=(
            "This applies to ordinary wellness suggestions. "
            "Safety warnings may still be shown immediately."
        ),
        prompt_label="Ask permission before ordinary advice",
        options=(
            PersonaOption(
                value=True,
                label="Yes, ask me first",
                description="The assistant will ask your permission.",
            ),
            PersonaOption(
                value=False,
                label="No, suggestions are okay",
                description="The assistant may offer optional suggestions.",
            ),
        ),
    ),
    # Enforced per turn in backend/gmmar/initiative.py, not only in the prompt.
    PersonaField(
        key="follow_up_frequency",
        field_type="choice",
        default="sometimes",
        question="How often should your assistant ask follow-up questions?",
        instruction=(
            "It will never ask more than one question at a time, "
            "and you can always say “not now”."
        ),
        prompt_label="Follow-up questions",
        options=(
            PersonaOption(
                value="only_when_needed",
                label="Only when needed",
                description="Only when something is unclear.",
                prompt_value="Only when needed to understand the user",
            ),
            PersonaOption(
                value="sometimes",
                label="Sometimes",
                description="Now and then, but not after every reply.",
                prompt_value="Sometimes, not after every reply",
            ),
            PersonaOption(
                value="often",
                label="Often",
                description="More questions to keep the conversation going.",
                prompt_value="Often, to keep the conversation going",
            ),
        ),
    ),
)


PERSONA_FIELDS_BY_KEY = {
    field.key: field
    for field in PERSONA_FIELDS
}


def get_persona_defaults() -> dict[str, Any]:
    """Return the default values for each persona field."""
    return {
        field.key: field.default
        for field in PERSONA_FIELDS
    }


def get_public_persona_schema() -> list[dict[str, Any]]:
    """Return the public persona schema used by the frontend onboarding flow."""
    return [
        field.public_definition()
        for field in PERSONA_FIELDS
    ]