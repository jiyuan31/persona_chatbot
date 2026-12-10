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
    # A sample reply in this option's way of speaking, to the field's
    # example_message: shown in setup so the choice is heard, not guessed.
    example: str | None = None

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

    # What the user says in the sample exchange that each option's example
    # answers (the same message for every option, so they can be compared).
    example_message: str | None = None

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
        # Hand-written, not generated: each follows its prompt_value and the
        # defaults (one question at most, no advice before asking).
        example_message="I didn't sleep well last night.",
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
                example=(
                    "I'm sorry to hear that. A poor night can make the "
                    "whole day feel heavy, so there's no rush today. "
                    "Would you like to tell me what kept you awake?"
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
                example=(
                    "Oh, I'm sorry you had a rough night! The good news is "
                    "that tonight is a fresh start. Would you like a couple "
                    "of ideas that might help you sleep better?"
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
                example=(
                    "That sounds tiring. Was it trouble falling asleep, or "
                    "waking up in the night? The answer changes what helps."
                ),
            ),
        ),
    ),
    PersonaField(
        key="response_length",
        field_type="choice",
        # Balanced, not Short: Short's 50 words had to hold the calm style's
        # reassurance, the acknowledgment and a follow-up question, and the
        # limit then cut those first, so replies came out curt; information
        # and caregiving answers had no room for a reason or steps. Balanced
        # keeps simple chat to a sentence or two (its prompt_value below).
        default="balanced",
        # "Your assistant", as in the page's other questions. Not "You can
        # change this later.": on Settings that was already the place to.
        question="How long should your assistant’s replies be?",
        instruction="Shorter replies are quicker to read; longer ones explain more.",
        prompt_label="Answer length",
        options=(
            # The numbers live in ANSWER_LENGTHS below; the prompt and the
            # check in gmmar/length.py both read them from there.
            PersonaOption(
                value="short",
                label="Short",
                description="A few sentences.",
                prompt_value="Short: the answer in 1 to 3 sentences.",
            ),
            PersonaOption(
                value="balanced",
                label="Balanced",
                description="A short explanation.",
                prompt_value=(
                    "Balanced: when the message asks for an answer or "
                    "explanation, the answer plus one short explanation or "
                    "example, in 3 to 5 sentences. Simple chat, such as a "
                    "greeting or thanks, stays to one or two sentences."
                ),
            ),
            PersonaOption(
                value="detailed",
                label="Detailed",
                description="A fuller explanation with examples.",
                prompt_value=(
                    "Detailed: the answer, the reason, and examples or "
                    "numbered steps, in 2 or 3 short paragraphs, when the "
                    "message calls for an explanation. Simple chat stays brief."
                ),
            ),
        ),
    ),
    PersonaField(
        key="ask_before_advice",
        field_type="boolean",
        default=True,
        question=(
            "Should your assistant ask you before giving advice?"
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
                description="Your assistant asks first.",
            ),
            PersonaOption(
                value=False,
                label="No, suggestions are okay",
                description="Your assistant may offer suggestions.",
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


@dataclass(frozen=True)
class AnswerLength:
    """Words for one response_length setting: the range the model aims for,
    and the limit the reply is held to (gmmar/length.py). The acknowledgment,
    main response and question count; suggestion cards do not."""
    low: int
    high: int
    limit: int


# Sized for a chat bubble read on a phone at large text sizes: Short fits
# without scrolling; Detailed explains without becoming a wall of text.
ANSWER_LENGTHS: dict[str, AnswerLength] = {
    "short": AnswerLength(low=25, high=40, limit=50),
    "balanced": AnswerLength(low=50, high=80, limit=100),
    "detailed": AnswerLength(low=100, high=150, limit=180),
}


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