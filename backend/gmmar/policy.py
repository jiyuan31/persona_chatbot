from copy import deepcopy

from .models import (
    Affect,
    ConversationState,
    GMMARStage,
    TurnAnalysis,
    UserIntent,
)


EMOTIONAL_AFFECTS = {
    Affect.WORRIED,
    Affect.SAD,
    Affect.FRUSTRATED,
    Affect.TIRED,
    Affect.ANGRY,
    Affect.UNCERTAIN,
}


def select_gmmar_stage(
    *,
    analysis: TurnAnalysis,
    state: ConversationState,
) -> GMMARStage:
    """Select the best GMMAR stage for the current conversation turn."""

    if analysis.possible_safety_concern:
        return GMMARStage.ASK

    if not state.greeted:
        return GMMARStage.GREETING

    if (
        analysis.rejects_previous_advice
        or analysis.intent == UserIntent.REFUSAL
    ):
        return GMMARStage.MIRROR

    if (
        analysis.intent
        == UserIntent.EMOTIONAL_DISCLOSURE
        or analysis.affect in EMOTIONAL_AFFECTS
    ):
        return GMMARStage.MIRROR

    if (
        state.awaiting_advice_permission
        and (
            analysis.accepts_previous_advice
            or analysis.intent == UserIntent.ACCEPTANCE
        )
    ):
        return GMMARStage.RECOMMEND

    if (
        analysis.explicitly_requests_advice
        and analysis.has_enough_information
        and not analysis.needs_clarification
    ):
        return GMMARStage.RECOMMEND

    if (
        analysis.needs_clarification
        or not analysis.has_enough_information
    ):
        return GMMARStage.ASK

    if analysis.intent in {
        UserIntent.INFORMATION_REQUEST,
        UserIntent.ANSWER_TO_QUESTION,
        UserIntent.FEEDBACK,
    }:
        return GMMARStage.MATCH

    if not state.advice_permission_granted:
        return GMMARStage.ASK

    return GMMARStage.MATCH


def update_conversation_state(
    *,
    previous: ConversationState,
    selected_stage: GMMARStage,
    analysis: TurnAnalysis,
) -> ConversationState:
    """Apply the selected stage to the current state and update turn metadata."""
    state = deepcopy(previous)
    state.current_stage = selected_stage
    state.turn_count += 1

    if selected_stage == GMMARStage.GREETING:
        state.greeted = True

    if selected_stage == GMMARStage.ASK:
        state.awaiting_advice_permission = (
            not analysis.needs_clarification
        )

    elif selected_stage == GMMARStage.RECOMMEND:
        state.awaiting_advice_permission = False
        state.advice_permission_granted = False

    if (
        analysis.accepts_previous_advice
        or analysis.intent == UserIntent.ACCEPTANCE
    ):
        state.advice_permission_granted = True
        state.awaiting_advice_permission = False

    if (
        analysis.rejects_previous_advice
        or analysis.intent == UserIntent.REFUSAL
    ):
        state.advice_permission_granted = False
        state.awaiting_advice_permission = False

    return state
