"""What the user chose to do when starting a conversation.

- talk:        talk freely (the original behavior)
- journal:     reflect on my day. Listen, reflect and help make meaning;
               advice only when asked; never a therapy exercise
- information: ask for information
- plan:        plan one small next step

Journaling is deliberately *not* CBT, DBT or therapy. The limits below are
enforced in code on every journaling reply, not left to the prompt alone.
"""

import re
from enum import Enum

from .models import GMMARStage, TurnAnalysis


class SessionType(str, Enum):
    TALK = "talk"
    JOURNAL = "journal"
    INFORMATION = "information"
    PLAN = "plan"


MODE_INSTRUCTIONS: dict[SessionType, str] = {
    SessionType.TALK: "",
    SessionType.JOURNAL: """
SESSION MODE: REFLECTIVE JOURNALING

The user chose to reflect on their day. Priorities, in order:
1. Listen. 2. Reflect back what they said. 3. Help them notice what it meant
to them, in their own words. 4. Offer advice ONLY if they clearly ask for it.

- Mirror and validate briefly and specifically, using their words.
- Ask at most ONE optional, open reflective question, or none at all.
  The app already shows "Keep reflecting" and "Pause here" buttons, so do
  not list those choices in your reply.
- Do not give advice, tips or suggestions unless the user asks for them.
- This is not therapy. Never suggest therapy techniques or exercises
  (for example thought records, reframing, challenging thoughts, breathing
  or grounding exercises) and never use clinical or therapy terms.
- Do not interpret, diagnose or label the user's feelings beyond what they
  said. Do not rush to fix or to cheer them up.
""",
    SessionType.INFORMATION: """
SESSION MODE: INFORMATION

The user wants information. Answer the question directly and clearly.
Do not ask permission to give information. Do not add unrequested
lifestyle advice. Say plainly when you do not know.
""",
    SessionType.PLAN: """
SESSION MODE: PLAN A SMALL NEXT STEP

Help the user choose ONE small, concrete, manageable next step that they
decide on. Ask what matters to them before suggesting anything. Offer at
most one suggestion at a time, phrased as optional. Never pressure them.
""",
}

MAXIMUM_SUGGESTIONS: dict[SessionType, int] = {
    SessionType.TALK: 3,
    SessionType.JOURNAL: 1,
    SessionType.INFORMATION: 3,
    SessionType.PLAN: 1,
}


def adjust_stage(
    stage: GMMARStage,
    *,
    session_type: SessionType,
    analysis: TurnAnalysis,
) -> GMMARStage:
    """Apply the session mode to the stage the GMMAR policy selected."""
    if session_type == SessionType.JOURNAL:
        if stage == GMMARStage.RECOMMEND and not analysis.explicitly_requests_advice:
            return GMMARStage.MIRROR
        # The Ask stage normally asks permission to give advice; journaling
        # never steers toward advice, so it reflects instead.
        if stage == GMMARStage.ASK:
            return GMMARStage.MIRROR
    if session_type == SessionType.INFORMATION:
        if stage == GMMARStage.ASK and not analysis.needs_clarification:
            return GMMARStage.MATCH
    return stage


# --- Fixed limits for journaling replies -----------------------------------

THERAPY_TECHNIQUE = re.compile(
    r"\b(?:cbt|dbt|act therapy|cognitive (?:distortion|behaviou?ral)|thought record|"
    r"automatic thoughts?|core beliefs?|reframe|reframing|challenge (?:that|this|the|those|these) thoughts?|"
    r"catastrophi[sz]\w*|distress tolerance|opposite action|wise mind|behaviou?ral activation|"
    r"box breathing|4-7-8|grounding (?:exercise|technique)|5-4-3-2-1|body scan|"
    r"(?:try|do) (?:a|an|this|the) (?:short |quick |simple )?(?:exercise|technique|worksheet))\b",
    re.IGNORECASE,
)
UNREQUESTED_ADVICE = re.compile(
    r"\b(?:you (?:could|should|might|may) (?:want to |also )?(?:try|consider|start|make|set)|"
    r"try to\b|i (?:would )?(?:suggest|recommend)|it (?:might|may|could) help (?:to|if)|"
    r"one (?:option|idea|thing you could do) is|consider (?:trying|making|setting)|"
    r"here are (?:some|a few) (?:tips|ideas|suggestions))",
    re.IGNORECASE,
)
SENTENCE = re.compile(r"[^.!?\n]+[.!?]*|\n+")


def journal_reply_problems(message: str, *, advice_requested: bool) -> list[str]:
    """Which journaling limits a reply breaks (empty when it is fine)."""
    problems: list[str] = []
    if THERAPY_TECHNIQUE.search(message):
        problems.append("therapy_technique")
    if not advice_requested and UNREQUESTED_ADVICE.search(message):
        problems.append("unrequested_advice")
    if message.count("?") > 1:
        problems.append("more_than_one_question")
    return problems


def enforce_journal_limits(message: str, *, advice_requested: bool) -> str:
    """Remove what breaks the limits: technique or unrequested-advice
    sentences, and every question except the last one."""
    parts = [p for p in SENTENCE.findall(message)]
    kept: list[str] = []
    for part in parts:
        if THERAPY_TECHNIQUE.search(part):
            continue
        if not advice_requested and UNREQUESTED_ADVICE.search(part):
            continue
        kept.append(part)
    question_indexes = [i for i, p in enumerate(kept) if p.strip().endswith("?")]
    for i in question_indexes[:-1]:
        kept[i] = ""
    text = "".join(kept)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return re.sub(r"[ \t]{2,}", " ", text).strip()
