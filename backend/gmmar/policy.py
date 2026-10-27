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


# Feelings strong enough to meet before offering any help: these turns are
# mirrored first even when suggestions could help.
DISTRESSED_AFFECTS = {
    Affect.WORRIED,
    Affect.SAD,
    Affect.FRUSTRATED,
    Affect.ANGRY,
}


def select_gmmar_stage(
    *,
    analysis: TurnAnalysis,
    state: ConversationState,
    ask_before_advice: bool = True,
) -> GMMARStage:
    """Select the best GMMAR stage for the current conversation turn.

    ``ask_before_advice`` is the persona setting "Ask permission before
    ordinary advice": with it, a difficulty the user mentions without asking
    for help gets Ask ("Would you like a few ideas?"); without it, Recommend.
    """

    if analysis.possible_safety_concern:
        return GMMARStage.ASK

    if not state.greeted:
        return GMMARStage.GREETING

    if (
        analysis.rejects_previous_advice
        or analysis.intent == UserIntent.REFUSAL
    ):
        return GMMARStage.MIRROR

    # Asked for help, or said yes to an offer of it: give it, whatever the
    # tone. "I'm exhausted, what can I do to sleep better?" used to be only
    # mirrored; the Recommend acknowledgment meets the feeling first.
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
        analysis.could_use_suggestions
        and not analysis.explicitly_requests_advice
        and not analysis.needs_clarification
        and analysis.affect not in DISTRESSED_AFFECTS
        and not state.awaiting_advice_permission
    ):
        if state.advice_permission_granted or not ask_before_advice:
            return GMMARStage.RECOMMEND
        return GMMARStage.ASK

    if (
        analysis.intent
        == UserIntent.EMOTIONAL_DISCLOSURE
        or analysis.affect in EMOTIONAL_AFFECTS
    ):
        return GMMARStage.MIRROR

    if (
        analysis.needs_clarification
        or not analysis.has_enough_information
    ):
        return GMMARStage.ASK

    # Everything else (small talk, news, answers) is matched. Asking whether
    # the user wants advice is only for difficulties advice could help with
    # (above): "I planted tomatoes" does not need "Would you like some tips?".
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
