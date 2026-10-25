from collections.abc import Sequence

from .models import GMMARStage, ResponseDraft, Suggestion
from .repetition import pick_unused


class InvalidGMMARResponse(ValueError):
    """Raised when a generated response draft violates the active GMMAR constraints."""
    pass
def normalize_draft(
    *,
    stage: GMMARStage,
    draft: ResponseDraft,
    maximum_suggestions: int,
) -> ResponseDraft:
    """Normalize a generated draft to match the selected GMMAR stage and validation rules."""
    data = draft.model_dump()
    if stage in {
        GMMARStage.GREETING,
        GMMARStage.MIRROR,
        GMMARStage.ASK,
    }:
        data["suggestions"] = []

    if stage == GMMARStage.ASK:
        question = data.get("question")

        if not question:
            raise InvalidGMMARResponse(
                "The Ask stage requires one question."
            )

        if question.count("?") > 1:
            first_question = question.split("?")[0].strip()
            data["question"] = first_question + "?"

    if stage == GMMARStage.RECOMMEND:
        data["suggestions"] = data[
            "suggestions"
        ][:maximum_suggestions]

        if not data["suggestions"]:
            raise InvalidGMMARResponse(
                "The Recommend stage requires at least "
                "one suggestion."
            )

    if stage == GMMARStage.MIRROR:
        if not data.get("acknowledgment"):
            raise InvalidGMMARResponse(
                "The Mirror stage requires an acknowledgment."
            )

    return ResponseDraft.model_validate(data)


# Several wordings per fixed fallback, so a model outage does not send the
# same canned sentence twice in a row (see gmmar/repetition.py). The first
# of each is the original text and is used when nothing has been sent yet.
FALLBACK_GREETINGS = (
    "Hello. I’m here to help with general wellness support.",
    "Hello again. I’m here whenever you’d like to talk.",
    "Hi. It’s good to hear from you.",
)
FALLBACK_GREETING_QUESTIONS = (
    "What would you like to talk about?",
    "What’s on your mind today?",
    "Where would you like to start?",
)
FALLBACK_ACKNOWLEDGMENTS = (
    "Thank you for telling me. I understand that this matters to you.",
    "I appreciate you sharing that with me.",
    "That sounds important, and I’m glad you mentioned it.",
    "Thanks for letting me know how things are going.",
)
FALLBACK_QUESTIONS = (
    "Would you like to tell me a little more?",
    "Is there more you’d like to share about that?",
    "What part of this feels most important to you right now?",
)
FALLBACK_SUGGESTION_INTROS = (
    "Here is one optional next step.",
    "If it helps, here is one idea you could try.",
    "One option, only if it feels right for you:",
)
FALLBACK_RESPONSES = (
    "Thank you. I’ll keep the response clear and focused on what you shared.",
    "Thanks. Let’s keep this focused on what matters to you.",
    "Thank you for that. I’m listening.",
)


def create_fallback_draft(
    stage: GMMARStage,
    recent_history: Sequence[dict] = (),
) -> ResponseDraft:
    """Create a safe fallback draft when generation fails or produces invalid output.

    With ``recent_history``, each text is the wording the user has seen
    least recently.
    """
    def pick(options: Sequence[str]) -> str:
        return pick_unused(options, recent_history)

    if stage == GMMARStage.GREETING:
        return ResponseDraft(
            main_response=pick(FALLBACK_GREETINGS),
            question=pick(FALLBACK_GREETING_QUESTIONS),
        )

    if stage == GMMARStage.MIRROR:
        return ResponseDraft(acknowledgment=pick(FALLBACK_ACKNOWLEDGMENTS))

    if stage == GMMARStage.ASK:
        return ResponseDraft(question=pick(FALLBACK_QUESTIONS))

    if stage == GMMARStage.RECOMMEND:
        return ResponseDraft(
            main_response=pick(FALLBACK_SUGGESTION_INTROS),
            suggestions=[
                Suggestion(
                    title="Choose a small step",
                    explanation=(
                        "You could choose one simple action "
                        "that feels manageable today."
                    ),
                )
            ],
        )

    return ResponseDraft(main_response=pick(FALLBACK_RESPONSES))


def compose_message(
    *,
    stage: GMMARStage,
    draft: ResponseDraft,
) -> str:
    """Convert a normalized draft into the final user-facing message text."""
    sections: list[str] = []
    if draft.acknowledgment:
        sections.append(draft.acknowledgment.strip())

    if draft.main_response:
        sections.append(draft.main_response.strip())

    if stage == GMMARStage.RECOMMEND:
        for suggestion in draft.suggestions:
            sections.append(
                f"**{suggestion.title}**\n"
                f"{suggestion.explanation}"
            )

    if draft.question:
        sections.append(draft.question.strip())

    message = "\n\n".join(
        section
        for section in sections
        if section
    ).strip()

    if not message:
        raise InvalidGMMARResponse(
            "The generated response was empty."
        )

    return message
