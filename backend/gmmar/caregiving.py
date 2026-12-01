"""Caregiver mode, phase 3: how replies change when a turn is about the
person the user cares for.

The analyzer sets ``TurnAnalysis.subject`` (only for caregivers). This
module turns it into three things, enforced in code like the journaling
and initiative limits:

- an instruction block for care turns: practical help with care tasks,
  no diagnosing, medical questions go to the care recipient's own care team;
- a stage adjustment: a caregiver asking "what do I do?" gets suggestions
  even when worried (the reply still acknowledges the worry first);
- the "two jobs" check-in: after ``CHECK_IN_AFTER_CARE_TURNS`` turns only
  about the care recipient, the assistant asks (or, when a question is not
  allowed, briefly notes) how the caregiver themself is doing. When a
  question was only held back because one was asked recently, the check-in
  waits up to ``CHECK_IN_MAX_WAIT_TURNS`` turns for one that allows it.
  After the first check-in, the next one in the same conversation waits for
  ``CHECK_IN_REPEAT_AFTER_CARE_TURNS`` turns.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum

from .initiative import QuestionPolicy, reply_asks_question, wants_no_questions
from .models import (
    Affect,
    ConversationState,
    GMMARStage,
    HealthTopic,
    Subject,
    TurnAnalysis,
    UserIntent,
)
from .session_modes import SessionType

# Care-recipient turns in a row before the caregiver is checked on.
CHECK_IN_AFTER_CARE_TURNS = 3
# ...and before checking on them again in the same conversation. Without it
# a long conversation about the person they care for asked "How are you
# holding up?" every three to five turns.
CHECK_IN_REPEAT_AFTER_CARE_TURNS = 10
# ...and across conversations: after a check-in (or support raised in its
# place) in any saved conversation, none for this long, so opening several
# conversations a day does not mean being asked several times. Twenty hours
# rather than a full day, so someone who comes back each morning can still
# be asked each day.
CHECK_IN_COOLDOWN = timedelta(hours=20)
# "A few times a week" (memory/models.py CheckInFrequency): three days, less
# the same four hours, so the same time of day still counts.
FEW_TIMES_A_WEEK_CHECK_IN_COOLDOWN = timedelta(days=3) - (timedelta(days=1) - CHECK_IN_COOLDOWN)


def check_in_cooldown(frequency: str) -> timedelta | None:
    """The wait between check-ins for the user's check-in frequency setting.

    None means the app does not check in on its own ("Only when I bring it
    up"). Support offered after repeated strain is not paced by this: it
    answers what the user said.
    """
    if frequency == "on_request":
        return None
    if frequency == "few_times_a_week":
        return FEW_TIMES_A_WEEK_CHECK_IN_COOLDOWN
    return CHECK_IN_COOLDOWN
# Turns only about the care recipient are counted over this window across
# saved conversations, so several short conversations add up instead of
# each starting the count again.
CHECK_IN_WINDOW = timedelta(hours=24)


def care_turns_in_a_row(recent_reply_metadata: list[dict]) -> int:
    """Turns only about the care recipient since the caregiver's own
    wellbeing last came up, from saved replies' metadata, newest first.

    A turn about the user (``self`` or ``both``) or a check-in (or support
    raised in its place) ends the run. Turns that say nothing about who it
    is about are skipped, not counted: unclear ones ("Okay"), reply-button
    presses, and turns whose analysis failed (``subject`` is only the
    default then), as ``update_care_turn_count`` does within a conversation.
    """
    count = 0
    for metadata in recent_reply_metadata:
        if metadata.get("caregiver_check_in") or metadata.get("support_form"):
            break
        if metadata.get("greeting") or metadata.get("interaction") or metadata.get("analysis_unavailable"):
            continue
        subject = metadata.get("subject")
        if subject in (Subject.SELF.value, Subject.BOTH.value):
            break
        if subject == Subject.CARE_RECIPIENT.value:
            count += 1
    return count


def check_in_due_after(state: ConversationState) -> int:
    """Care-recipient turns in a row before this conversation's next check-in."""
    return CHECK_IN_AFTER_CARE_TURNS if state.check_ins_this_conversation == 0 else CHECK_IN_REPEAT_AFTER_CARE_TURNS

CARE_SUBJECTS = {Subject.CARE_RECIPIENT, Subject.BOTH}

# Question-policy reasons where the user asked not to be steered at all;
# the check-in waits rather than turning into a statement.
DEFER_CHECK_IN_REASONS = {"blocked:venting", "blocked:refusal", "blocked:pause"}

# A due check-in held back only because a question was asked recently waits
# up to this many more care turns for one where a question is allowed, then
# becomes a statement. Question pacing ("Sometimes" allows one question in
# three replies) and the three-turn check-in otherwise keep landing on the
# same held-back turn, so the question (and its mood buttons) never came.
CHECK_IN_WAIT_REASONS = {"blocked:recent_question"}
CHECK_IN_MAX_WAIT_TURNS = 2


class CheckIn(str, Enum):
    NONE = "none"
    # Ask one gentle question about the caregiver.
    QUESTION = "question"
    # Questions are held back this turn: one sentence, no question.
    STATEMENT = "statement"


class SupportForm(str, Enum):
    """How support is raised with a strained caregiver (phase 6), following
    GMMAR: suggestions only in Recommend, otherwise ask permission first."""
    NONE = "none"
    # Ask whether they would like to talk about support or a break.
    OFFER = "offer"
    # Suggest it in the reply: the user asked for advice, or said yes to an offer.
    INLINE = "inline"
    # No question allowed this turn: one sentence saying support can be
    # talked about whenever they like. No question and no suggestion.
    STATEMENT = "statement"


class SupportKind(str, Enum):
    """Why support is raised: a caregiver worn out by caregiving, or any
    user who has sounded low for a while (same thresholds, other wording)."""
    CAREGIVER = "caregiver"
    WELLBEING = "wellbeing"


@dataclass(frozen=True)
class CaregivingPlan:
    care_turn: bool
    check_in: CheckIn = CheckIn.NONE
    # Phase 6: raise human support or a break this turn.
    support: SupportForm = SupportForm.NONE
    # The user said yes to last turn's support offer.
    support_accepted: bool = False
    support_kind: SupportKind = SupportKind.CAREGIVER


CARE_TURN_INSTRUCTION = """
CAREGIVING
The user is a caregiver and this message is about the person they care for
(see the profile for who that is). Help the user care for them:
- Be practical. Focus on what the user can do: care tasks, routines,
  communication, safety at home, and who to ask for help.
- Do not diagnose, and do not suggest starting, stopping or changing any
  medicine or dose. For medical questions about the person they care for,
  suggest asking that person's own doctor, nurse or pharmacist.
- Speak about the person they care for with respect and dignity.
- Keep it short: one or two concrete steps the user can take today.
- Use what is widely known about caring for someone with the needs in
  the profile, and say it so the user feels understood: for memory
  problems, for example, that restlessness and asking to go home often
  get worse in the late afternoon and evening, or that arguing about the
  facts tends to upset more than it helps. Present it as common
  experience, never as a diagnosis of this person.
- When you offer help, name the kind of help ("a few ideas for settling
  her in the evening"), not just "help with it".
"""

BOTH_INSTRUCTION = """
- This message is also about the user themself. Acknowledge how they are
  feeling before anything practical, and treat their own needs as just as
  important as the care tasks.
"""

CHECK_IN_QUESTION_INSTRUCTION = """
CAREGIVER CHECK-IN
The last few messages were only about the person the user cares for. Use
this turn's one question to ask, gently and briefly, how the user
themself is holding up. Give the question a time frame, "today" or "this
week", whichever fits what they said: caregivers' moods swing, and an
open "How are you?" is hard to answer. Put it in the `question` field.
Do not ask any other question.
"""

CHECK_IN_STATEMENT_INSTRUCTION = """
CAREGIVER CHECK-IN
The last few messages were only about the person the user cares for. End
with one short, warm sentence that recognises the user's own effort or
load (for example, that caring for someone is a lot to carry). Do not ask
a question and do not give advice about it.
"""


def is_care_turn(analysis: TurnAnalysis) -> bool:
    return analysis.subject in CARE_SUBJECTS


def adjust_stage_for_caregiving(
    stage: GMMARStage,
    *,
    analysis: TurnAnalysis,
    session_type: SessionType,
) -> GMMARStage:
    """A caregiver's practical question gets suggestions even when worried.

    The GMMAR policy mirrors any worried or tired message. For "Mum keeps
    getting up at night, what do I do?" that withholds the help asked for,
    so an explicit advice request about the care recipient goes to
    Recommend; the reply's acknowledgment still meets the feeling first.
    Journaling keeps its own rules, and clarification still comes first.
    """
    if session_type == SessionType.JOURNAL:
        return stage
    if analysis.subject != Subject.CARE_RECIPIENT:
        return stage
    if (
        stage == GMMARStage.MIRROR
        and analysis.explicitly_requests_advice
        and analysis.has_enough_information
        and not analysis.needs_clarification
        and not analysis.rejects_previous_advice
    ):
        return GMMARStage.RECOMMEND
    return stage


def plan_support(
    *,
    analysis: TurnAnalysis,
    state: ConversationState,
    stage: GMMARStage,
    question_policy: QuestionPolicy,
    support_nudge: bool,
    strain_flagged: bool = False,
) -> tuple[SupportForm, bool]:
    """How to raise support this turn, and whether an earlier offer was accepted.

    GMMAR gives suggestions only in Recommend, after permission. So when the
    caregiver has not asked for advice, the reply asks whether they would
    like to talk about support or a break (using the turn's one question);
    a "yes" next turn reaches Recommend through the usual advice-permission
    path, and the suggestion comes then. With no question allowed this turn
    the reply says so in one sentence instead (a statement). Venting,
    refusals and pauses get neither: the nudge waits (it is not recorded,
    so it is tried again later).

    ``strain_flagged``: the safety check rated this turn caregiver strain.
    Below the nudge thresholds, such a turn still gets the statement, once
    per conversation; it used to get a fixed template mentioning respite.
    """
    accepted = (
        state.support_offer_pending
        and stage == GMMARStage.RECOMMEND
        and (
            analysis.accepts_previous_advice
            or analysis.intent == UserIntent.ACCEPTANCE
        )
    )
    if accepted:
        return SupportForm.INLINE, True
    deferred = question_policy.reason in DEFER_CHECK_IN_REASONS
    if support_nudge:
        if stage == GMMARStage.RECOMMEND:
            return SupportForm.INLINE, False
        if question_policy.allowed:
            return SupportForm.OFFER, False
        if not deferred:
            return SupportForm.STATEMENT, False
        return SupportForm.NONE, False
    if strain_flagged and not deferred and not state.support_mentioned:
        return SupportForm.STATEMENT, False
    return SupportForm.NONE, False


def plan_caregiving(
    *,
    analysis: TurnAnalysis,
    state: ConversationState,
    question_policy: QuestionPolicy,
    session_type: SessionType,
    stage: GMMARStage = GMMARStage.MATCH,
    support_nudge: bool = False,
    strain_flagged: bool = False,
    support_kind: SupportKind = SupportKind.CAREGIVER,
    check_in_allowed: bool = True,
    care_turns: int | None = None,
) -> CaregivingPlan:
    """Decide the caregiving instruction, check-in and support for this turn.

    Raising support already turns to the caregiver themself, so it takes
    the place of this turn's check-in. ``check_in_allowed`` is False while
    another saved conversation checked in recently (CHECK_IN_COOLDOWN); the
    count keeps going, so a check-in comes once the wait is over.

    ``care_turns`` is the run of turns only about the care recipient across
    the user's saved conversations (``care_turns_in_a_row``); None (private
    sessions) uses this conversation's own count.
    """
    if care_turns is None:
        care_turns = state.care_turns_since_check_in
    support, accepted = plan_support(
        analysis=analysis,
        state=state,
        stage=stage,
        question_policy=question_policy,
        support_nudge=support_nudge and session_type != SessionType.JOURNAL,
        strain_flagged=strain_flagged and session_type != SessionType.JOURNAL,
    )
    if accepted:
        support_kind = (
            SupportKind.WELLBEING if state.support_offer_wellbeing else SupportKind.CAREGIVER
        )
    elif strain_flagged and not support_nudge:
        # The safety check's caregiver-strain statement.
        support_kind = SupportKind.CAREGIVER
    if not is_care_turn(analysis):
        return CaregivingPlan(
            care_turn=False, support=support, support_accepted=accepted, support_kind=support_kind
        )
    if support != SupportForm.NONE:
        return CaregivingPlan(
            care_turn=True, support=support, support_accepted=accepted, support_kind=support_kind
        )
    # Only turns solely about the care recipient count toward the check-in;
    # a "both" turn already includes the user's own feelings.
    if (
        analysis.subject != Subject.CARE_RECIPIENT
        or session_type == SessionType.JOURNAL
        or not check_in_allowed
        or care_turns + 1 < check_in_due_after(state)
        or question_policy.reason in DEFER_CHECK_IN_REASONS
    ):
        return CaregivingPlan(care_turn=True)
    if question_policy.allowed:
        return CaregivingPlan(care_turn=True, check_in=CheckIn.QUESTION)
    # Only held back by pacing: wait a turn or two for an allowed question.
    if (
        question_policy.reason in CHECK_IN_WAIT_REASONS
        and care_turns + 1 < check_in_due_after(state) + CHECK_IN_MAX_WAIT_TURNS
    ):
        return CaregivingPlan(care_turn=True)
    return CaregivingPlan(care_turn=True, check_in=CheckIn.STATEMENT)


def caregiving_instruction(
    plan: CaregivingPlan,
    *,
    analysis: TurnAnalysis,
) -> str:
    """System-instruction block for this turn, or "" when there is none."""
    support = support_instruction(plan)
    if not plan.care_turn:
        return support
    parts = [CARE_TURN_INSTRUCTION.strip()]
    if support:
        parts.append(support)
    if analysis.subject == Subject.BOTH:
        parts.append(BOTH_INSTRUCTION.strip())
    if plan.check_in == CheckIn.QUESTION:
        parts.append(CHECK_IN_QUESTION_INSTRUCTION.strip())
    elif plan.check_in == CheckIn.STATEMENT:
        parts.append(CHECK_IN_STATEMENT_INSTRUCTION.strip())
    return "\n".join(parts)


def check_in_done(plan: CaregivingPlan, message: str) -> bool:
    """Whether the final reply carried out the planned check-in.

    A statement check-in cannot be verified reliably, so it counts as done;
    a question check-in counts only if the reply still asks something.
    """
    # Raising support also turns to the caregiver themself.
    if plan.check_in == CheckIn.STATEMENT or support_done(plan, message):
        return True
    if plan.check_in == CheckIn.QUESTION:
        return reply_asks_question(message)
    return False


def update_care_turn_count(
    state: ConversationState,
    *,
    analysis: TurnAnalysis,
    checked_in: bool,
    analysis_unavailable: bool = False,
) -> ConversationState:
    """Count turns only about the care recipient since the user's own wellbeing came up.

    When the analysis failed, ``subject`` is only the default (``self``), not
    a judgement, so the count is left as it was instead of being reset.
    """
    if checked_in:
        state.care_turns_since_check_in = 0
        state.check_ins_this_conversation += 1
    elif analysis_unavailable:
        pass
    elif analysis.subject in {Subject.SELF, Subject.BOTH}:
        state.care_turns_since_check_in = 0
    elif analysis.subject == Subject.CARE_RECIPIENT:
        state.care_turns_since_check_in += 1
    return state


# --- Phase 6: caregiver strain over time -------------------------------------
#
# Each assistant message records the user's mood (``affect``) and whether
# the turn was a strained caregiving turn (``caregiver_strain``). When a
# caregiver sounds worn out several times in a row, or often over a week,
# the reply gently suggests human support or a break, at most once every
# few days. It never says the mood was tracked.

NEGATIVE_AFFECTS = {
    Affect.WORRIED,
    Affect.SAD,
    Affect.FRUSTRATED,
    Affect.TIRED,
    Affect.ANGRY,
}
# Strained caregiving turns in a row (this one included) before a nudge.
STRAIN_RUN = 3
# ...or this many strained caregiving turns within STRAIN_WINDOW.
STRAIN_WINDOW = timedelta(days=7)
STRAIN_WINDOW_COUNT = 6
# No second nudge this soon after the last one.
NUDGE_COOLDOWN = timedelta(days=3)


@dataclass(frozen=True)
class MoodRecord:
    """One earlier turn, from its assistant message metadata."""
    strained: bool
    nudged: bool
    created_at: datetime


class SupportNudge(str, Enum):
    # Recorded in the message metadata as the reason for the nudge.
    RUN = "run"
    WEEK = "week"


SUPPORT_OFFER_INSTRUCTION = """
CAREGIVER SUPPORT
The user has sounded worn out in several recent messages about caring for
someone. After responding to what they said, use this turn's one question
to ask gently whether they would like to talk about ways to get some
support or a break, for example "Caring for someone this much is a lot.
Would it help to talk about ways to get a break?". Put it in the
`question` field. Do not give any suggestions about it yet, do not ask any
other question, and do not say that you noticed or tracked their mood.
"""

SUPPORT_INLINE_INSTRUCTION = """
CAREGIVER SUPPORT
The user has sounded worn out in several recent messages about caring for
someone, and has asked for suggestions. Among them, gently include one
kind of human support: someone they trust, a caregiver support group, or a
short break (respite care). If approved sources about caregiver support or
respite are provided, you may use and cite them. Offer it as an option,
never as an instruction; do not lecture, and do not say that you noticed
or tracked their mood.
"""

SUPPORT_STATEMENT_INSTRUCTION = """
CAREGIVER SUPPORT
The user sounds worn out from caring for someone. After responding to what
they said, end with one short, warm sentence saying that caring for someone
is a lot, and that you can talk about ways to get some support or a break
whenever they would like. Do not ask a question about it, do not give any
suggestions about it yet, and do not say that you noticed or tracked their
mood.
"""

SUPPORT_ACCEPTED_INSTRUCTION = """
CAREGIVER SUPPORT
The user said yes to talking about ways to get some support or a break.
Suggest one or two options, such as someone they trust, a caregiver
support group, or a short break (respite care), and how to start. If
approved sources about caregiver support, respite or local services are
provided, use and cite them. Keep it practical and gentle.
"""


# The same four forms for anyone who has sounded low for a while. Support
# here is everyday and human (someone they trust, something they enjoy);
# a doctor is mentioned only as an option if it has gone on for a while.
# Never a diagnosis, and never "I noticed your mood".
WELLBEING_OFFER_INSTRUCTION = """
SUPPORT
The user has sounded low in several recent messages. After responding to
what they said, use this turn's one question to ask gently whether they
would like to talk about what might help them feel a bit better, for
example "It sounds like things have been heavy lately. Would it help to
talk about what might lift things a little?". Put it in the `question`
field. Do not give any suggestions about it yet, do not ask any other
question, do not name or diagnose a condition, and do not say that you
noticed or tracked their mood.
"""

WELLBEING_INLINE_INSTRUCTION = """
SUPPORT
The user has sounded low in several recent messages and has asked for
suggestions. Among them, gently include one kind of support: talking to
someone they trust, doing something small they usually enjoy, or, if they
have felt this way for a while, mentioning it to their doctor. Offer it as
an option, never as an instruction; do not lecture, do not name or
diagnose a condition, and do not say that you noticed or tracked their
mood.
"""

WELLBEING_STATEMENT_INSTRUCTION = """
SUPPORT
The user sounds low. After responding to what they said, end with one
short, warm sentence saying that you are glad to talk about what might
help whenever they would like. Do not ask a question about it, do not give
suggestions about it yet, and do not say that you noticed or tracked their
mood.
"""

WELLBEING_ACCEPTED_INSTRUCTION = """
SUPPORT
The user said yes to talking about what might help them feel a bit
better. Suggest one or two small, practical options, such as reaching out
to someone they trust or doing something they usually enjoy, and how to
start today. If they have felt low for a while, gently mention that their
doctor can help too. Do not name or diagnose a condition. Keep it gentle.
"""


def support_instruction(plan: "CaregivingPlan") -> str:
    """The support part of this turn's instruction, or ""."""
    if plan.support_kind == SupportKind.WELLBEING:
        if plan.support_accepted:
            return WELLBEING_ACCEPTED_INSTRUCTION.strip()
        return {
            SupportForm.OFFER: WELLBEING_OFFER_INSTRUCTION,
            SupportForm.INLINE: WELLBEING_INLINE_INSTRUCTION,
            SupportForm.STATEMENT: WELLBEING_STATEMENT_INSTRUCTION,
        }.get(plan.support, "").strip()
    if plan.support_accepted:
        return SUPPORT_ACCEPTED_INSTRUCTION.strip()
    if plan.support == SupportForm.OFFER:
        return SUPPORT_OFFER_INSTRUCTION.strip()
    if plan.support == SupportForm.INLINE:
        return SUPPORT_INLINE_INSTRUCTION.strip()
    if plan.support == SupportForm.STATEMENT:
        return SUPPORT_STATEMENT_INSTRUCTION.strip()
    return ""


def support_done(plan: "CaregivingPlan", message: str) -> bool:
    """Whether the final reply raised support as planned.

    A suggestion or statement cannot be verified reliably, so it counts as
    done; an offer counts only if the reply still asks something.
    """
    if plan.support in (SupportForm.INLINE, SupportForm.STATEMENT):
        return True
    if plan.support == SupportForm.OFFER:
        return reply_asks_question(message)
    return False


def update_support_offer(
    state: ConversationState,
    *,
    plan: "CaregivingPlan",
    message: str,
) -> ConversationState:
    """Remember an offer for one turn, so a "yes" next turn is Recommend."""
    offered = plan.support == SupportForm.OFFER and support_done(plan, message)
    state.support_offer_pending = offered
    # A "yes" next turn gets the same kind of support that was offered.
    state.support_offer_wellbeing = offered and plan.support_kind == SupportKind.WELLBEING
    if support_done(plan, message):
        state.support_mentioned = True
    if offered:
        # The usual GMMAR advice-permission path: acceptance → Recommend.
        state.awaiting_advice_permission = True
    return state


# Moods a caregiver can tap to answer a check-in question, so the mood is
# one they chose rather than one the turn analysis inferred (CareMirror,
# Shi et al. 2026, §3.2, relies on caregiver-provided information). The
# frontend sends one of these as ChatRequest.check_in_mood.
CHECK_IN_MOODS = ("okay", "tired", "struggling")
STRAINED_CHECK_IN_MOODS = frozenset({"tired", "struggling"})


# The mood a tapped button stands for, in the turn analysis's terms. On a
# tapped turn it replaces the analysis's guess (``chosen_affect`` in
# gmmar/orchestrator.py), so the reply's stage, its prompt and the stored
# `affect` all follow what the user chose.
CHECK_IN_MOOD_AFFECTS = {
    "okay": Affect.NEUTRAL,
    "tired": Affect.TIRED,
    "struggling": Affect.SAD,
}


def is_caregiver_profile(profile_values: dict | None) -> bool:
    """Whether the profile says the user cares for someone ("Me and someone
    I care for"; "both" is an old answer that means the same), as
    ``caregiver_profile_context`` in gmmar/analyzer.py."""
    return bool(profile_values) and profile_values.get("caregiver_role") in ("caregiver", "both")


def is_strained_check_in_mood(mood: str) -> bool:
    """Whether a tapped check-in mood counts as a strained caregiving turn."""
    return mood in STRAINED_CHECK_IN_MOODS


def is_strained_care_turn(
    analysis: TurnAnalysis,
    *,
    caregiver: bool,
) -> bool:
    """A caregiver sounding worn out about caregiving this turn."""
    if not caregiver or analysis.affect not in NEGATIVE_AFFECTS:
        return False
    if analysis.subject in CARE_SUBJECTS:
        return True
    # "I'm exhausted" from a caregiver counts when it is about caregiving.
    return (
        analysis.subject == Subject.SELF
        and HealthTopic.CAREGIVING in analysis.health_topics
    )


def is_low_mood_turn(analysis: TurnAnalysis) -> bool:
    """Any user sounding low about themselves this turn (not only caregivers).

    A turn only about someone else ("Mom is anxious") is not the user's mood.
    """
    return analysis.affect in NEGATIVE_AFFECTS and analysis.subject in {
        Subject.SELF,
        Subject.BOTH,
    }


def decide_support_nudge(
    *,
    strained_now: bool,
    recent: list[MoodRecord],
    now: datetime,
    user_message: str,
    session_type: SessionType,
    last_nudge_at: datetime | None = None,
) -> SupportNudge | None:
    """Whether this reply should suggest human support or a break.

    ``recent`` holds earlier turns across the user's saved conversations,
    newest first. Venting, refusals and journaling are never redirected.
    ``last_nudge_at``: when support was last raised, looked up on its own,
    since it may be older than every turn in ``recent``.
    """
    if not strained_now or session_type == SessionType.JOURNAL:
        return None
    if wants_no_questions(user_message):
        return None
    if last_nudge_at is not None and now - last_nudge_at < NUDGE_COOLDOWN:
        return None
    if any(
        record.nudged and now - record.created_at < NUDGE_COOLDOWN
        for record in recent
    ):
        return None
    earlier_run = recent[: STRAIN_RUN - 1]
    if len(earlier_run) == STRAIN_RUN - 1 and all(
        record.strained for record in earlier_run
    ):
        return SupportNudge.RUN
    in_window = sum(
        1
        for record in recent
        if record.strained and now - record.created_at < STRAIN_WINDOW
    )
    if in_window + 1 >= STRAIN_WINDOW_COUNT:
        return SupportNudge.WEEK
    return None
