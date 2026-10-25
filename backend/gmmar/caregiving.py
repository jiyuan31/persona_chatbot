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
  allowed, briefly notes) how the caregiver themself is doing.
"""

from dataclasses import dataclass
from enum import Enum

from .initiative import QuestionPolicy, reply_asks_question
from .models import ConversationState, GMMARStage, Subject, TurnAnalysis
from .session_modes import SessionType

# Care-recipient turns in a row before the caregiver is checked on.
CHECK_IN_AFTER_CARE_TURNS = 3

CARE_SUBJECTS = {Subject.CARE_RECIPIENT, Subject.BOTH}

# Question-policy reasons where the user asked not to be steered at all;
# the check-in waits rather than turning into a statement.
DEFER_CHECK_IN_REASONS = {"blocked:venting", "blocked:refusal", "blocked:pause"}


class CheckIn(str, Enum):
    NONE = "none"
    # Ask one gentle question about the caregiver.
    QUESTION = "question"
    # Questions are held back this turn: one sentence, no question.
    STATEMENT = "statement"


@dataclass(frozen=True)
class CaregivingPlan:
    care_turn: bool
    check_in: CheckIn = CheckIn.NONE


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
themself is holding up. Put it in the `question` field. Do not ask any
other question.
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


def plan_caregiving(
    *,
    analysis: TurnAnalysis,
    state: ConversationState,
    question_policy: QuestionPolicy,
    session_type: SessionType,
) -> CaregivingPlan:
    """Decide the caregiving instruction and check-in for this turn."""
    if not is_care_turn(analysis):
        return CaregivingPlan(care_turn=False)
    # Only turns solely about the care recipient count toward the check-in;
    # a "both" turn already includes the user's own feelings.
    if (
        analysis.subject != Subject.CARE_RECIPIENT
        or session_type == SessionType.JOURNAL
        or state.care_turns_since_check_in + 1 < CHECK_IN_AFTER_CARE_TURNS
        or question_policy.reason in DEFER_CHECK_IN_REASONS
    ):
        return CaregivingPlan(care_turn=True)
    if question_policy.allowed:
        return CaregivingPlan(care_turn=True, check_in=CheckIn.QUESTION)
    return CaregivingPlan(care_turn=True, check_in=CheckIn.STATEMENT)


def caregiving_instruction(
    plan: CaregivingPlan,
    *,
    analysis: TurnAnalysis,
) -> str:
    """System-instruction block for this turn, or "" for non-care turns."""
    if not plan.care_turn:
        return ""
    parts = [CARE_TURN_INSTRUCTION.strip()]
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
    if plan.check_in == CheckIn.STATEMENT:
        return True
    if plan.check_in == CheckIn.QUESTION:
        return reply_asks_question(message)
    return False


def update_care_turn_count(
    state: ConversationState,
    *,
    analysis: TurnAnalysis,
    checked_in: bool,
) -> ConversationState:
    """Count turns only about the care recipient since the user's own wellbeing came up."""
    if checked_in or analysis.subject in {Subject.SELF, Subject.BOTH}:
        state.care_turns_since_check_in = 0
    elif analysis.subject == Subject.CARE_RECIPIENT:
        state.care_turns_since_check_in += 1
    return state
