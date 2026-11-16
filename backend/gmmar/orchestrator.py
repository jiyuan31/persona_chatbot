import logging
from collections.abc import Awaitable, Callable
from typing import Any

from ..llm.provider import LLMProviderError
from ..llm.router import AllModelsUnavailableError
from ..safety.resources import SAFETY_RESOURCES_BY_REGION
from ..safety.responses import possible_concern_response

from .session_modes import (
    MODE_INSTRUCTIONS,
    SessionType,
    adjust_stage,
    enforce_journal_limits,
    journal_reply_problems,
)
from .analyzer import TurnAnalyzer
from .caregiving import (
    CheckIn,
    SupportForm,
    SupportKind,
    adjust_stage_for_caregiving,
    caregiving_instruction,
    check_in_done,
    plan_caregiving,
    support_done,
    update_care_turn_count,
    update_support_offer,
)
from .initiative import (
    FollowUpFrequency,
    Interaction,
    decide_question_policy,
    HELP_OFFER_INSTRUCTIONS,
    HelpOffer,
    initiative_instruction,
    is_plain_yes,
    limit_questions,
    offers_suggestions,
    plan_help_offer,
    remove_questions,
    stage_without_question,
)
from .generator import ResponseGenerator
from .length import fit_length
from .identity import (
    Disclosure,
    decide_disclosure,
    disclosure_instruction,
    strip_identity_from_draft,
)
from .models import Affect, GMMARResult, GMMARStage, ResponseDraft, TurnAnalysis, UserIntent
from .policy import select_gmmar_stage, update_conversation_state
from .repetition import (
    REPEATED_WITHIN_REPLY,
    UNRESOLVED,
    find_repetition,
    remove_repeats_within_reply,
    repetition_instruction,
    retry_instruction,
)
from .state_repository import ConversationStateRepository
from .streaming import SentenceStream
from .validator import (
    InvalidGMMARResponse,
    compose_message,
    create_fallback_draft,
    normalize_draft,
)

logger = logging.getLogger(__name__)


def unavailable_analysis() -> TurnAnalysis:
    """The analysis used when the analysis models fail.

    Neutral on purpose: no advice request, no clarification, no safety
    signal (the separate safety check still decides that). The reply then
    answers what was said instead of the whole turn failing.
    """
    return TurnAnalysis(
        intent=UserIntent.OTHER,
        concise_reason="Turn analysis unavailable; neutral default used.",
    )


JOURNAL_RETRY_INSTRUCTION = """
YOUR PREVIOUS DRAFT BROKE THE JOURNALING RULES ({problems}).
Rewrite it: reflect what the user said, ask at most one optional question,
give no advice unless they asked, and do not mention any therapy
technique or exercise.
"""


class GMMAROrchestrator:
    """Coordinates analysis, stage selection, drafting, and state updates for one chat turn."""
    def __init__(
        self,
        *,
        analyzer: TurnAnalyzer,
        generator: ResponseGenerator,
        state_repository: ConversationStateRepository,
    ) -> None:
        """Store the analyzer, generator, and state repository used by the orchestrator."""
        self.analyzer = analyzer
        self.generator = generator
        self.state_repository = state_repository

    def _compose(
        self,
        *,
        stage: GMMARStage,
        draft: ResponseDraft,
        maximum_suggestions: int,
        questions_allowed: bool = True,
        disclosure: Disclosure = Disclosure.NONE,
        recent_history: list[dict[str, Any]] | None = None,
        max_words: int | None = None,
        acknowledgment_shown: bool = False,
    ) -> tuple[ResponseDraft, str, bool]:
        """Check a draft and compose the message; the flag says whether the
        draft repeated itself (see repetition.remove_repeats_within_reply).

        ``max_words`` is the chosen answer length's limit (see length.py);
        ``acknowledgment_shown`` says this draft's acknowledgment was already
        streamed, so the length limit does not remove it."""
        history = recent_history or []
        repeated_itself = False
        answered_by = draft.answered_by
        try:
            if disclosure == Disclosure.NONE:
                # No repeat introductions or "As an AI, I don't ..." caveats.
                draft = strip_identity_from_draft(draft)
            normalized = normalize_draft(
                stage=stage,
                draft=draft,
                maximum_suggestions=maximum_suggestions,
            )
            normalized = limit_questions(normalized, allowed=questions_allowed)
            normalized, repeated_itself = remove_repeats_within_reply(normalized, stage=stage)
            normalized = fit_length(
                normalized,
                stage=stage,
                limit=max_words,
                keep_acknowledgment=acknowledgment_shown,
            )
            message = compose_message(
                stage=stage,
                draft=normalized,
            )
            # Still the model's reply; a fallback below has no model.
            normalized._answered_by = answered_by
        except InvalidGMMARResponse:
            # compose_message can also reject a draft (e.g. an empty body),
            # so fall back for both steps instead of returning a 500.
            normalized = limit_questions(create_fallback_draft(stage, history), allowed=questions_allowed)
            try:
                message = compose_message(stage=stage, draft=normalized)
            except InvalidGMMARResponse:
                # e.g. the Greeting fallback with its question removed.
                normalized = create_fallback_draft(GMMARStage.MIRROR, history)
                message = compose_message(stage=GMMARStage.MIRROR, draft=normalized)
        return normalized, message, repeated_itself

    async def analyze_turn(
        self,
        *,
        user_id: str,
        conversation_id: str,
        user_message: str,
        recent_history: list[dict[str, Any]],
        caregiver_context: str | None = None,
        wants_title: bool = False,
    ) -> TurnAnalysis:
        """Analyze a turn on its own, so it can run alongside the safety check."""
        state = await self.state_repository.get(
            user_id=user_id,
            conversation_id=conversation_id,
        )
        return await self.analyzer.analyze(
            user_message=user_message,
            state=state,
            recent_history=recent_history,
            caregiver_context=caregiver_context,
            wants_title=wants_title,
        )

    async def respond(
        self,
        *,
        user_id: str,
        conversation_id: str,
        user_message: str,
        persona_instruction: str,
        recent_history: list[dict[str, Any]],
        maximum_suggestions: int = 3,
        approved_context: list[dict[str, Any]] | None = None,
        session_type: SessionType = SessionType.TALK,
        follow_up_frequency: FollowUpFrequency = FollowUpFrequency.SOMETIMES,
        interaction: Interaction | None = None,
        early_analysis: Awaitable[TurnAnalysis] | None = None,
        caregiver_context: str | None = None,
        wants_title: bool = False,
        on_text: Callable[[str], Awaitable[None]] | None = None,
        chosen_affect: Affect | None = None,
        check_in_allowed: bool = True,
        care_turns: int | None = None,
        support_nudge: bool = False,
        ask_before_advice: bool = True,
        safety_caution: bool = False,
        strain_flagged: bool = False,
        support_kind: SupportKind = SupportKind.CAREGIVER,
        max_words: int | None = None,
        concern_message: str | None = None,
    ) -> GMMARResult:
        """Handle one user turn end-to-end: analyze, draft, validate, and persist conversational state.

        ``early_analysis`` is an analysis already started with
        ``analyze_turn`` (alongside the safety check); otherwise the turn is
        analyzed here.

        ``on_text`` receives checked sentences of the first draft as they are
        written (see streaming.py); the returned message is still the final
        reply. Journaling replies are not streamed: they are the ones most
        often rewritten by the journaling limits.

        ``chosen_affect`` is a mood the user tapped (a mood button); it
        replaces the analysis's mood for this turn.

        ``max_words`` holds the reply to the user's answer length (the
        limit from ``length.word_limit``); None leaves it to the prompt.
        Text already streamed is not removed to fit it (see length.py).
        """
        # Read the state here even with an early analysis: the safety step
        # may have changed it (activity reset) after the analysis started.
        state = await self.state_repository.get(
            user_id=user_id,
            conversation_id=conversation_id,
        )
        # The assistant already spoke (an opening greeting, or earlier turns
        # whose in-memory state was lost on restart): do not greet again.
        if not state.greeted and any(
            turn.get("role") in {"model", "assistant"} for turn in recent_history
        ):
            state.greeted = True

        analysis_unavailable = False
        try:
            if early_analysis is not None:
                analysis = await early_analysis
            else:
                analysis = await self.analyzer.analyze(
                    user_message=user_message,
                    state=state,
                    recent_history=recent_history,
                    caregiver_context=caregiver_context,
                    wants_title=wants_title,
                )
        except (AllModelsUnavailableError, LLMProviderError) as exc:
            # Like the safety check falling back to its rules: the reply
            # model may still work, so do not fail the whole turn.
            logger.warning("Turn analysis unavailable (%s); using a neutral default.", type(exc).__name__)
            analysis = unavailable_analysis()
            analysis_unavailable = True
        if chosen_affect is not None:
            # The user tapped a mood button: their choice replaces the
            # analysis's guess (or the neutral default), so the stage, the
            # reply prompt and the reported mood all follow it.
            analysis = analysis.model_copy(update={"affect": chosen_affect})
        if state.awaiting_advice_permission and is_plain_yes(user_message):
            # The last reply offered ideas and the user only said yes: that
            # needs no model, and the user should get the ideas. Also when
            # the analysis worked: it read "Why not" as an objection and the
            # reply dropped the offer ("That is a fair question...").
            analysis = analysis.model_copy(
                update={"intent": UserIntent.ACCEPTANCE, "accepts_previous_advice": True}
            )

        if analysis.possible_safety_concern and safety_caution:
            # ``safety_caution``: a turn the safety check already rated
            # CAUTION, with its notice and constraint in place. Replacing the
            # reply as well left "Mum keeps trying to leave at night, what do
            # I do?" with no practical help, and put a second, generic warning
            # after "check with a doctor or pharmacist", so answer it normally.
            analysis = analysis.model_copy(update={"possible_safety_concern": False})
        if analysis.possible_safety_concern:
            return GMMARResult(
                # ``concern_message`` names the user's region's emergency
                # number (safety/responses.py); without it, the generic one.
                message=concern_message
                or possible_concern_response(SAFETY_RESOURCES_BY_REGION["default"]),
                gmmar_stage=GMMARStage.ASK,
                analysis=analysis,
                needs_escalation=True,
                suggestions=[],
            )

        stage = adjust_stage(
            select_gmmar_stage(
                analysis=analysis,
                state=state,
                ask_before_advice=ask_before_advice,
            ),
            session_type=session_type,
            analysis=analysis,
        )
        stage = adjust_stage_for_caregiving(
            stage,
            analysis=analysis,
            session_type=session_type,
        )
        if analysis_unavailable and stage == GMMARStage.ASK:
            # Ask means "check before advising" and needs a known intent;
            # without one, answer what was said (Match gives no advice).
            stage = GMMARStage.MATCH
        if interaction == Interaction.SUGGESTIONS:
            # Pressing "Give advice" is an explicit request for suggestions.
            analysis = analysis.model_copy(update={"explicitly_requests_advice": True})
            stage = GMMARStage.RECOMMEND
        if (
            interaction == Interaction.KEEP_TALKING
            and stage == GMMARStage.ASK
            and not analysis.needs_clarification
        ):
            # The label "Keep talking" reads as no clear intent, which the
            # policy answers with Ask ("Would you like some tips?"). The user
            # asked to carry on, not for advice: continue instead (Mirror or
            # Match; one follow-up question is still allowed).
            stage = stage_without_question(stage, analysis)

        question_policy = decide_question_policy(
            frequency=follow_up_frequency,
            analysis=analysis,
            stage=stage,
            user_message=user_message,
            recent_history=recent_history,
            interaction=interaction,
        )
        wanted_to_ask = stage == GMMARStage.ASK and not question_policy.allowed
        if not question_policy.allowed:
            stage = stage_without_question(stage, analysis)
        caregiving = plan_caregiving(
            analysis=analysis,
            state=state,
            question_policy=question_policy,
            session_type=session_type,
            stage=stage,
            support_nudge=support_nudge,
            strain_flagged=strain_flagged,
            support_kind=support_kind,
            check_in_allowed=check_in_allowed,
            care_turns=care_turns,
        )
        disclosure = decide_disclosure(
            state=state,
            user_message=user_message,
            recent_history=recent_history,
        )
        # Not when the reply already ends by turning to the user (a
        # caregiver check-in or support): one closing sentence is enough.
        help_offer = (
            plan_help_offer(
                analysis=analysis,
                stage=stage,
                policy=question_policy,
                journaling=session_type == SessionType.JOURNAL,
                wanted_to_ask=wanted_to_ask,
                interaction=interaction,
            )
            if caregiving.support == SupportForm.NONE and caregiving.check_in == CheckIn.NONE
            else HelpOffer.NONE
        )
        mode_instruction = "\n\n".join(
            part
            for part in [
                MODE_INSTRUCTIONS[session_type],
                initiative_instruction(
                    frequency=follow_up_frequency,
                    policy=question_policy,
                    interaction=interaction,
                ),
                disclosure_instruction(disclosure),
                caregiving_instruction(caregiving, analysis=analysis),
                HELP_OFFER_INSTRUCTIONS[help_offer].strip() if help_offer != HelpOffer.NONE else "",
                repetition_instruction(recent_history),
            ]
            if part
        )
        questions_allowed = question_policy.allowed

        stream = (
            SentenceStream(
                emit=on_text,
                strip_identity=disclosure == Disclosure.NONE,
                questions_allowed=questions_allowed,
                stream_main_response=stage != GMMARStage.RECOMMEND,
            )
            if on_text is not None and session_type != SessionType.JOURNAL
            else None
        )
        draft = await self.generator.generate(
            user_message=user_message,
            stage=stage,
            analysis=analysis,
            state=state,
            persona_instruction=persona_instruction,
            recent_history=recent_history,
            approved_context=approved_context,
            maximum_suggestions=maximum_suggestions,
            mode_instruction=mode_instruction,
            **({"on_text": stream.feed} if stream is not None else {}),
        )
        normalized, message, repeated_itself = self._compose(
            stage=stage,
            draft=draft,
            maximum_suggestions=maximum_suggestions,
            questions_allowed=questions_allowed,
            disclosure=disclosure,
            recent_history=recent_history,
            max_words=max_words,
            # Its start is on screen only if the stream released it (a lone
            # greeting, for one, is held back).
            acknowledgment_shown=(
                stream is not None
                and bool(draft.acknowledgment)
                and draft.acknowledgment.strip()[:30] in stream.sent
            ),
        )

        adjustments: list[str] = []
        if session_type == SessionType.JOURNAL:
            advice_requested = analysis.explicitly_requests_advice
            adjustments = journal_reply_problems(message, advice_requested=advice_requested)
            if adjustments:
                # One retry with the broken rules named, then trim whatever
                # still breaks them. The limits never rely on the prompt alone.
                retry = await self.generator.generate(
                    user_message=user_message,
                    stage=stage,
                    analysis=analysis,
                    state=state,
                    persona_instruction=persona_instruction,
                    recent_history=recent_history,
                    approved_context=approved_context,
                    maximum_suggestions=maximum_suggestions,
                    mode_instruction=mode_instruction
                    + JOURNAL_RETRY_INSTRUCTION.format(problems=", ".join(adjustments)),
                )
                normalized, message, repeated_itself = self._compose(
                    stage=stage,
                    draft=retry,
                    maximum_suggestions=maximum_suggestions,
                    questions_allowed=questions_allowed,
                    disclosure=disclosure,
                    recent_history=recent_history,
                    max_words=max_words,
                )
                if journal_reply_problems(message, advice_requested=advice_requested):
                    message = enforce_journal_limits(message, advice_requested=advice_requested)

        repetition = find_repetition(
            message,
            recent_history=recent_history,
            suggestion_titles=[suggestion.title for suggestion in normalized.suggestions],
        )
        repetition_adjustments = list(repetition.problems)
        if repetition:
            # One retry with the repeated text named. The retry is kept only
            # if it repeats less and, when journaling, still keeps the
            # journaling limits; otherwise the first reply stands.
            retry = await self.generator.generate(
                user_message=user_message,
                stage=stage,
                analysis=analysis,
                state=state,
                persona_instruction=persona_instruction,
                recent_history=recent_history,
                approved_context=approved_context,
                maximum_suggestions=maximum_suggestions,
                mode_instruction=mode_instruction + retry_instruction(repetition),
            )
            retry_normalized, retry_message, retry_repeated_itself = self._compose(
                stage=stage,
                draft=retry,
                maximum_suggestions=maximum_suggestions,
                questions_allowed=questions_allowed,
                disclosure=disclosure,
                recent_history=recent_history,
                max_words=max_words,
            )
            retry_repetition = find_repetition(
                retry_message,
                recent_history=recent_history,
                suggestion_titles=[suggestion.title for suggestion in retry_normalized.suggestions],
            )
            breaks_journal = session_type == SessionType.JOURNAL and bool(
                journal_reply_problems(retry_message, advice_requested=analysis.explicitly_requests_advice)
            )
            if not breaks_journal and len(retry_repetition.repeated) < len(repetition.repeated):
                normalized, message, repeated_itself = retry_normalized, retry_message, retry_repeated_itself
            if retry_repetition or breaks_journal:
                repetition_adjustments.append(UNRESOLVED)

        if repeated_itself:
            # For evaluating how often replies repeated themselves.
            repetition_adjustments.append(REPEATED_WITHIN_REPLY)

        # Last guard on the final text: suggestion explanations and the
        # journaling trim can still carry a question mark.
        if not questions_allowed:
            message = remove_questions(message) or ""
        if not message:
            normalized = create_fallback_draft(GMMARStage.MIRROR, recent_history)
            message = compose_message(stage=GMMARStage.MIRROR, draft=normalized)

        checked_in = check_in_done(caregiving, message)
        support_raised = support_done(caregiving, message)
        new_state = update_support_offer(
            update_care_turn_count(
                update_conversation_state(
                    previous=state,
                    selected_stage=stage,
                    analysis=analysis,
                ),
                analysis=analysis,
                checked_in=checked_in,
                analysis_unavailable=analysis_unavailable,
            ),
            plan=caregiving,
            message=message,
        )
        if stage != GMMARStage.RECOMMEND and offers_suggestions(message):
            # Any stage may end by offering ideas ("Would you like a few
            # tips?"); remember it, so a "yes" next turn is Recommend.
            new_state.awaiting_advice_permission = True

        await self.state_repository.save(
            user_id=user_id,
            conversation_id=conversation_id,
            state=new_state,
        )

        return GMMARResult(
            message=message,
            gmmar_stage=stage,
            analysis=analysis,
            needs_escalation=False,
            suggestions=normalized.suggestions,
            source_ids=normalized.source_ids,
            not_covered=normalized.not_covered,
            journal_adjustments=adjustments,
            repetition_adjustments=repetition_adjustments,
            question_policy=question_policy.reason,
            caregiver_check_in=(
                caregiving.check_in.value
                if checked_in and caregiving.check_in != CheckIn.NONE
                else None
            ),
            affect=analysis.affect.value,
            support_form=(
                caregiving.support.value
                if support_raised and caregiving.support != SupportForm.NONE
                else None
            ),
            support_accepted=caregiving.support_accepted,
            analysis_unavailable=analysis_unavailable,
            # The kept draft's model (set by _compose); None for a fallback.
            answered_by=normalized.answered_by,
        )
