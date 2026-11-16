"""Conversational initiative: when the assistant may ask a follow-up question.

The user picks how often (persona field ``follow_up_frequency``). Each turn,
``decide_question_policy`` turns that choice plus the conversation into a
yes/no decision, and ``limit_questions`` enforces it on the draft in code,
so the rules never depend on the prompt alone:

- at most one question per turn (``MAXIMUM_QUESTIONS_PER_TURN``);
- not after every reply (recent assistant questions count against it);
- never when the user wants to vent, or says "not now", "stop" or similar;
- never on a "Pause here" turn.
"""

import re
from dataclasses import dataclass
from enum import Enum

from .models import (
    Affect,
    GMMARStage,
    ResponseDraft,
    TurnAnalysis,
    UserIntent,
)

MAXIMUM_QUESTIONS_PER_TURN = 1


class FollowUpFrequency(str, Enum):
    ONLY_WHEN_NEEDED = "only_when_needed"
    SOMETIMES = "sometimes"
    OFTEN = "often"


class Interaction(str, Enum):
    """Reply controls shown under the assistant's message."""

    KEEP_TALKING = "keep_talking"
    SUGGESTIONS = "suggestions"
    PAUSE = "pause"


# How many of the most recent assistant replies may already contain a
# question before another one is held back. "Sometimes" waits for two
# question-free replies; "often" only avoids three questions in a row.
RECENT_QUESTION_WINDOW = {
    FollowUpFrequency.SOMETIMES: 2,
    FollowUpFrequency.OFTEN: 2,
}
RECENT_QUESTION_LIMIT = {
    FollowUpFrequency.SOMETIMES: 0,
    FollowUpFrequency.OFTEN: 1,
}

VENTING = re.compile(
    # "I just want to talk" is an invitation, not venting, so "talk" is not here.
    r"\b(?:(?:i\s+)?(?:just|only)\s+(?:want|need|wanted|needed)\s+to\s+(?:vent|rant|get\s+(?:this|it)\s+off)"
    r"|let\s+me\s+vent|i'?m\s+(?:just\s+)?venting|just\s+(?:listen|let\s+me\s+talk)"
    r"|(?:no|don'?t\s+(?:need|want))\s+(?:advice|questions|suggestions)"
    r"|(?:please\s+)?(?:don'?t|stop)\s+(?:ask(?:ing)?\s+(?:me\s+)?)?(?:questions|asking))\b",
    re.IGNORECASE,
)
# A bare "no" is usually an answer ("Did you sleep well?" "No"), so it is
# not treated as a refusal; "no thanks" is.
REFUSAL = re.compile(
    r"^\W*(?:not\s+now|not\s+today|maybe\s+later|later|stop|no\s+thanks?|no\s+thank\s+you"
    r"|leave\s+it|leave\s+me\s+alone|enough|i'?d\s+rather\s+not|i\s+don'?t\s+want\s+to(?:\s+talk(?:\s+about\s+it)?)?"
    r"|that'?s\s+enough|let'?s\s+stop)\W*$"
    r"|\b(?:stop\s+asking|not\s+right\s+now|i'?d\s+rather\s+not\s+(?:say|talk|answer)"
    r"|i\s+don'?t\s+want\s+to\s+(?:talk|answer|say))\b",
    re.IGNORECASE,
)
PAUSE_TEXT = re.compile(r"^\W*(?:pause(?:\s+here)?|let'?s\s+pause(?:\s+here)?)\W*$", re.IGNORECASE)

EMOTIONAL_AFFECTS = {
    Affect.WORRIED,
    Affect.SAD,
    Affect.FRUSTRATED,
    Affect.TIRED,
    Affect.ANGRY,
    Affect.UNCERTAIN,
}

PAUSE_REPLY = (
    "Of course. We can pause here. I’ll be here whenever you’d like to "
    "carry on."
)
# Rotated so a second pause in one conversation is not word-for-word the
# first (gmmar/repetition.py); all stay question-free.
PAUSE_REPLIES = (
    PAUSE_REPLY,
    "That’s fine. Let’s stop here for now. You can come back any time.",
    "Sure, we can leave it there. I’ll be here when you want to talk again.",
)


@dataclass(frozen=True)
class QuestionPolicy:
    allowed: bool
    # Short code for evaluation logs, e.g. "allowed", "blocked:venting".
    reason: str


def normalize_frequency(value: object) -> FollowUpFrequency:
    try:
        return FollowUpFrequency(value)
    except ValueError:
        return FollowUpFrequency.SOMETIMES


def _plain(message: str) -> str:
    # Phones and Word type curly apostrophes.
    return message.replace("’", "'").replace("‘", "'").strip()


def is_pause_phrase(message: str) -> bool:
    """The whole message is a pause phrase, e.g. the "Pause here" button text."""
    return bool(PAUSE_TEXT.match(_plain(message)))


def is_pause_request(message: str, interaction: Interaction | None) -> bool:
    return interaction == Interaction.PAUSE or is_pause_phrase(message)


# The text the reply buttons send (frontend ReplyControls.tsx), including
# the earlier "Give me suggestions" label. Each kind of conversation has its
# own words for the same three requests.
REPLY_BUTTON_TEXT = {
    "keep talking",
    "keep reflecting",
    "tell me more",  # information
    "keep planning",  # plan
    "give advice",
    "suggest a step",  # plan
    "give me suggestions",
}


def is_reply_button_text(message: str, interaction: Interaction | None) -> bool:
    """A reply button was pressed and the message is only its label.

    Checked on the text as well as the flag, so a request that sends other
    text with an interaction is still treated as a typed message.
    """
    return (
        interaction is not None
        and _plain(message).rstrip(".!").casefold() in REPLY_BUTTON_TEXT
    )


def wants_no_questions(message: str) -> str | None:
    """Why the user's own words rule out a question this turn, if they do."""
    text = _plain(message)
    if VENTING.search(text):
        return "venting"
    if REFUSAL.search(text):
        return "refusal"
    return None


def reply_asks_question(text: str) -> bool:
    return "?" in text


# "Would you like a few gentle ideas…?", "Shall I share some tips?", and
# offers of something concrete ("Would you like to hear about a couple of
# gentle stretches?"). "Would you like to talk about…?" offers no advice.
_OFFER_QUESTION = re.compile(
    r"\b(would you like|do you want|would it help|shall i|should i|can i|could i|may i)\b"
    r"[^?]*\b(ideas?|tips?|suggestions?|ways|options?|advice|strategies|things (?:you|to) (?:could )?try|"
    r"routines?|stretch(?:es)?|exercises?|activit(?:y|ies)|recipes?|movements?|steps|"
    r"techniques?|practices|habits|help|walk you through)\b[^?]*\?",
    re.IGNORECASE,
)

# A whole message that only says yes ("Yes please", "Why not?", "Sure!").
_PLAIN_YES = re.compile(
    r"^\s*(?:yes|yeah|yep|sure|ok(?:ay)?|why not|please do|go ahead|i would|i'd like that|"
    r"that would be (?:nice|great|helpful))(?:[\s,]+(?:please|thanks|thank you))*\s*[.!?]*\s*$",
    re.IGNORECASE,
)


def offers_suggestions(text: str) -> bool:
    """Whether a reply ends by offering suggestions, i.e. asks permission to advise."""
    questions = [part.strip() for part in SENTENCE.findall(text) if part.strip().endswith("?")]
    return bool(questions) and bool(_OFFER_QUESTION.search(questions[-1]))


# A whole message that only agrees ("I agree", "So true!"). It gives the
# reply nothing new to answer, so without a question the conversation
# stalls: "I agree" got "Agreement makes planning so much easier."
_PLAIN_AGREEMENT = re.compile(
    r"^\s*(?:i\s+(?:totally\s+|completely\s+)?agree|agreed|(?:so\s+)?true|exactly|me\s+too|indeed|"
    r"that'?s\s+(?:so\s+)?(?:true|right)|absolutely|definitely|i\s+see|i\s+know|mm+|uh-huh)"
    r"(?:[\s,]+(?:with\s+you|indeed|really))?\s*[.!]*\s*$",
    re.IGNORECASE,
)


def is_plain_agreement(message: str) -> bool:
    """Whether the message is nothing but agreement."""
    return bool(_PLAIN_AGREEMENT.match(_plain(message)))


def is_plain_yes(message: str) -> bool:
    """Whether the message is nothing but a yes."""
    return bool(_PLAIN_YES.match(message.replace("’", "'")))


def recent_assistant_questions(recent_history: list[dict], window: int) -> int:
    """How many of the last ``window`` assistant replies asked something.

    The opening greeting, sent before the user says anything, is not a
    reply: its "What's on your mind?" would otherwise stop the first real
    answer from ever asking a follow-up.
    """
    first_user = next(
        (index for index, turn in enumerate(recent_history) if turn.get("role") == "user"),
        len(recent_history),
    )
    replies = [
        turn.get("text", "")
        for turn in recent_history[first_user:]
        if turn.get("role") in {"model", "assistant"}
    ]
    return sum(1 for text in replies[-window:] if reply_asks_question(text))


def decide_question_policy(
    *,
    frequency: FollowUpFrequency,
    analysis: TurnAnalysis,
    stage: GMMARStage,
    user_message: str,
    recent_history: list[dict],
    interaction: Interaction | None = None,
) -> QuestionPolicy:
    """Decide whether this reply may contain one follow-up question."""
    if interaction == Interaction.PAUSE:
        return QuestionPolicy(False, "blocked:pause")
    signal = wants_no_questions(user_message)
    if signal:
        return QuestionPolicy(False, f"blocked:{signal}")
    if analysis.intent == UserIntent.REFUSAL or analysis.rejects_previous_advice:
        return QuestionPolicy(False, "blocked:refusal")

    # The user asked the assistant to carry the conversation.
    if interaction == Interaction.KEEP_TALKING:
        return QuestionPolicy(True, "allowed:keep_talking")

    needed = (
        analysis.needs_clarification
        or not analysis.has_enough_information
        or stage == GMMARStage.ASK
    )
    if frequency == FollowUpFrequency.ONLY_WHEN_NEEDED:
        return QuestionPolicy(needed, "allowed:needed" if needed else "blocked:not_needed")

    # A genuinely needed clarification is not held back by recency.
    if needed and (analysis.needs_clarification or not analysis.has_enough_information):
        return QuestionPolicy(True, "allowed:needed")
    # A bare "I agree" leaves nothing to answer: a question keeps the
    # conversation going, even right after another one.
    if is_plain_agreement(user_message):
        return QuestionPolicy(True, "allowed:agreement")

    asked = recent_assistant_questions(recent_history, RECENT_QUESTION_WINDOW[frequency])
    if asked > RECENT_QUESTION_LIMIT[frequency]:
        return QuestionPolicy(False, "blocked:recent_question")
    return QuestionPolicy(True, "allowed")


def stage_without_question(stage: GMMARStage, analysis: TurnAnalysis) -> GMMARStage:
    """The Ask stage only exists to ask; pick a stage that does not."""
    if stage != GMMARStage.ASK:
        return stage
    if analysis.intent == UserIntent.EMOTIONAL_DISCLOSURE or analysis.affect in EMOTIONAL_AFFECTS:
        return GMMARStage.MIRROR
    return GMMARStage.MATCH


# "I can't set up my email, it's driving me mad": an upset user gets
# Mirror, with no unasked-for advice, and the reply often ended with
# sympathy only, leaving no way forward for a problem they want solved.
# The same happens to a calm user whose Ask ("Would you like some ideas?")
# is turned into Match because no question is allowed. Such a reply now
# offers help without giving it yet: as its one question when a question is
# allowed (a "yes" then leads to Recommend), otherwise as one sentence.
class HelpOffer(str, Enum):
    NONE = "none"
    QUESTION = "question"
    STATEMENT = "statement"


HELP_OFFER_INSTRUCTIONS = {
    HelpOffer.QUESTION: """
OFFER TO HELP
The user is stuck on a practical problem. After responding to what they
said (and how they feel), use this turn's one question to ask gently, in
your own words, whether they would like help, naming what kind of help
fits the problem (for example, "Would you like a few ideas for setting up
your email?"). Put it in the `question` field. Do not give the steps or
any suggestions yet.
""",
    HelpOffer.STATEMENT: """
OFFER TO HELP
The user is stuck on a practical problem. After responding to what they
said (and how they feel), end with one short, warm sentence, in your own
words and fitting the problem, saying you are glad to help with it
whenever they would like. It is a statement, not a question. Do not give
the steps or any suggestions yet.
""",
}

# The user asked not to be steered (venting, "not now", "Pause here").
_NO_STEERING_REASONS = {"blocked:venting", "blocked:refusal", "blocked:pause"}


def plan_help_offer(
    *,
    analysis: TurnAnalysis,
    stage: GMMARStage,
    policy: QuestionPolicy,
    journaling: bool = False,
    wanted_to_ask: bool = False,
    interaction: "Interaction | None" = None,
) -> HelpOffer:
    """How this reply should offer help, if at all (see HELP_OFFER_INSTRUCTIONS).

    ``wanted_to_ask``: the stage was Ask, turned into Match or Mirror only
    because no question is allowed.
    """
    if (
        journaling
        or interaction == Interaction.KEEP_TALKING  # "carry on", not "help me"
        or policy.reason in _NO_STEERING_REASONS
        or analysis.explicitly_requests_advice
        or not (analysis.has_practical_problem or analysis.could_use_suggestions)
    ):
        return HelpOffer.NONE
    if stage == GMMARStage.MIRROR and policy.allowed:
        return HelpOffer.QUESTION
    if (stage == GMMARStage.MIRROR or wanted_to_ask) and not policy.allowed:
        return HelpOffer.STATEMENT
    return HelpOffer.NONE


def initiative_instruction(
    *,
    frequency: FollowUpFrequency,
    policy: QuestionPolicy,
    interaction: Interaction | None,
) -> str:
    """System-instruction block telling the model this turn's question rule."""
    lines = ["FOLLOW-UP QUESTIONS"]
    if policy.allowed:
        lines.append(
            "- You MAY ask one follow-up question this turn, and only one. "
            "Put it in the `question` field, not in the other fields."
        )
        if frequency == FollowUpFrequency.ONLY_WHEN_NEEDED:
            lines.append("- Ask only what you need to answer well. Skip the question if it is not needed.")
        elif frequency == FollowUpFrequency.OFTEN:
            lines.append("- The user enjoys a back-and-forth. A warm, open question is welcome.")
        else:
            lines.append("- A question is optional. Leave it out if the reply is complete without it.")
        lines.extend([
            "- Make it easy to skip: optional, gentle, never a test or a quiz.",
            "- Ask about what the user just said, not something new.",
            "- The reply must not feel like an interview: say something "
            "useful or reflective first.",
        ])
    else:
        lines.append(
            "- Do NOT ask any question this turn, not even a rhetorical one. "
            "Leave the `question` field empty and end the reply without a question mark."
        )
        if policy.reason in {"blocked:venting", "blocked:refusal"}:
            lines.append(
                "- The user does not want to be asked anything right now. "
                "Listen and acknowledge; do not probe or steer the conversation."
            )
    if interaction == Interaction.KEEP_TALKING:
        lines.append(
            "- The user pressed \"Keep talking\" (\"Keep reflecting\" when journaling, \"Tell me more\" when "
            "asking for information, \"Keep planning\" when planning): carry the conversation forward "
            "naturally with a related thought, without changing the topic; for information, add more "
            "detail on what they asked. "
            "They did not ask for advice: do not offer tips, ideas or suggestions, "
            "and if you ask a question, invite them to share more about the topic "
            "(never \"Would you like some tips…?\"). "
            "Do not mention the button or describe the user's choice "
            "(never \"You chose to…\")."
        )
    if interaction == Interaction.SUGGESTIONS:
        lines.append(
            "- The user pressed \"Give advice\" (\"Suggest a step\" when planning): they are asking for "
            "optional suggestions. "
            "Do not mention the button."
        )
    return "\n".join(lines)


SENTENCE = re.compile(r"[^.!?\n]+[.!?]*|\n+")


def remove_questions(text: str | None, *, keep_last: bool = False) -> str | None:
    """Remove question sentences from text (optionally keeping the last)."""
    if not text:
        return text
    parts = SENTENCE.findall(text)
    question_indexes = [i for i, part in enumerate(parts) if part.strip().endswith("?")]
    drop = question_indexes[:-1] if keep_last else question_indexes
    for i in drop:
        parts[i] = ""
    cleaned = "".join(parts)
    cleaned = re.sub(r"[ \t]+\n", "\n", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned).strip()
    return cleaned or None


# A question that only points back at something said before it: "Would that
# be alright?", "Is this okay?", "How does that sound?".
_REFERS_BACK = re.compile(
    r"^\s*(?:would|will|is|does|did|could|can|shall|how does|how would|"
    r"what do you think (?:of|about))\s+(?:that|this|it)\b",
    re.IGNORECASE,
)


def _refers_back(question: str) -> bool:
    return bool(_REFERS_BACK.match(question))


def _has_question(data: dict) -> bool:
    return any(
        part.strip().endswith("?")
        for key in ("acknowledgment", "main_response")
        for part in SENTENCE.findall(data.get(key) or "")
    )


def _last_question(text: str | None) -> str | None:
    questions = [part.strip() for part in SENTENCE.findall(text or "") if part.strip().endswith("?")]
    return questions[-1] if questions else None


def _first_question(question: str) -> str:
    return question.split("?")[0].strip() + "?" if "?" in question else question.strip()


def limit_questions(draft: ResponseDraft, *, allowed: bool) -> ResponseDraft:
    """Enforce the policy on a draft: no question, or at most one."""
    data = draft.model_dump()
    if not allowed:
        data["question"] = None
        data["acknowledgment"] = remove_questions(data.get("acknowledgment"))
        data["main_response"] = remove_questions(data.get("main_response"))
        return ResponseDraft.model_validate(data)

    if data.get("question") and _refers_back(data["question"]) and _has_question(data):
        # "Would that be alright?" only makes sense after the question it
        # refers to ("Would you like a few ideas?"), which is in the body:
        # keep that one instead of leaving the follow-up on its own.
        data["question"] = None
        data["acknowledgment"] = remove_questions(data.get("acknowledgment"))
        data["main_response"] = remove_questions(data.get("main_response"), keep_last=True)
        if not _has_question(data):
            # The body's question was in the acknowledgment: move it out.
            data["question"] = _last_question(draft.acknowledgment)
    elif data.get("question"):
        data["question"] = _first_question(data["question"])
        data["acknowledgment"] = remove_questions(data.get("acknowledgment"))
        data["main_response"] = remove_questions(data.get("main_response"))
    else:
        # No separate question: keep only the last question in the body.
        data["acknowledgment"] = remove_questions(data.get("acknowledgment"))
        data["main_response"] = remove_questions(data.get("main_response"), keep_last=True)
    return ResponseDraft.model_validate(data)
