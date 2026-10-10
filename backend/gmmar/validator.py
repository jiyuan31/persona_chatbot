from .models import GMMARStage, ResponseDraft, Suggestion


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


def create_fallback_draft(
    stage: GMMARStage,
) -> ResponseDraft:
    """Create a safe fallback draft when generation fails or produces invalid output."""
    if stage == GMMARStage.GREETING:
        return ResponseDraft(
            main_response=(
                "Hello. I’m here to help with general "
                "wellness support."
            ),
            question="What would you like to talk about?",
        )

    if stage == GMMARStage.MIRROR:
        return ResponseDraft(
            acknowledgment=(
                "Thank you for telling me. "
                "I understand that this matters to you."
            )
        )

    if stage == GMMARStage.ASK:
        return ResponseDraft(
            question=(
                "Would you like to tell me a little more?"
            )
        )

    if stage == GMMARStage.RECOMMEND:
        return ResponseDraft(
            main_response=(
                "Here is one optional next step."
            ),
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

    return ResponseDraft(
        main_response=(
            "Thank you. I’ll keep the response clear "
            "and focused on what you shared."
        )
    )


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
