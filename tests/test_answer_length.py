"""The answer length setting: the prompt's target and limit, and the limit
enforced on the draft (gmmar/length.py)."""
import pytest

from backend.gmmar.initiative import limit_questions
from backend.gmmar.length import counted_words, fit_length, reply_words, word_limit
from backend.gmmar.models import GMMARStage, ResponseDraft, Suggestion
from backend.persona.definition import ANSWER_LENGTHS, get_persona_defaults
from backend.persona.renderer import render_persona_instruction

ANSWER = " ".join(["word"] * 40)  # a 40-word main response


def test_limits_and_targets():
    assert [word_limit(key) for key in ("short", "balanced", "detailed")] == [50, 100, 180]
    assert word_limit("enormous") is None and word_limit(None) is None
    for length in ANSWER_LENGTHS.values():
        assert length.low < length.high <= length.limit


@pytest.mark.parametrize("setting", ["short", "balanced", "detailed"])
def test_the_prompt_gives_a_target_and_the_limit(setting):
    length = ANSWER_LENGTHS[setting]
    prompt = render_persona_instruction({**get_persona_defaults(), "response_length": setting})
    assert f"Aim for {length.low} to {length.high} words" in prompt
    assert f"never more than {length.limit}" in prompt
    assert "acknowledgment, main_response and question together" in prompt


def test_balanced_is_the_default_and_keeps_simple_chat_brief():
    defaults = get_persona_defaults()
    assert defaults["response_length"] == "balanced"
    prompt = render_persona_instruction(defaults)
    assert "Simple chat, such as a greeting or thanks, stays to one or two sentences." in prompt
    assert f"never more than {ANSWER_LENGTHS['balanced'].limit}" in prompt

def test_words_are_counted_in_english_and_chinese():
    assert counted_words("It's about seven to eight hours, 7-8 at most.") == 10
    assert counted_words("每天早上都去公园") == 4  # two characters per word
    assert counted_words(None) == 0


def test_a_reply_within_the_limit_is_untouched():
    draft = ResponseDraft(acknowledgment="Good question.", main_response="Seven to eight hours.", question="Why?")
    assert fit_length(draft, stage=GMMARStage.MATCH, limit=50) == draft
    assert fit_length(draft, stage=GMMARStage.MATCH, limit=None) == draft


LONG = ResponseDraft(
    acknowledgment="That is a common thing to notice over time.",  # 9 words
    main_response=ANSWER,
    question="Would you like some gentle ways to sleep more deeply?",  # 10 words
)


def test_the_question_goes_first_then_the_acknowledgment():
    # The question is never streamed; the acknowledgment may be on screen.
    assert reply_words(LONG) == 59
    trimmed = fit_length(LONG, stage=GMMARStage.MATCH, limit=50)
    assert trimmed.question is None and trimmed.acknowledgment is not None  # 49 words: enough
    trimmed = fit_length(LONG, stage=GMMARStage.MATCH, limit=45)
    assert trimmed.question is None and trimmed.acknowledgment is None
    assert trimmed.main_response == ANSWER  # never cut


def test_an_acknowledgment_already_streamed_is_kept():
    trimmed = fit_length(LONG, stage=GMMARStage.MATCH, limit=45, keep_acknowledgment=True)
    assert trimmed.question is None
    assert trimmed.acknowledgment == LONG.acknowledgment  # one sentence over, not taken back


@pytest.mark.parametrize("stage", [GMMARStage.ASK, GMMARStage.GREETING])
def test_a_question_that_is_the_point_of_the_reply_stays(stage):
    draft = ResponseDraft(main_response=ANSWER, question="What would help most right now?")
    assert fit_length(draft, stage=stage, limit=30).question == draft.question


def test_suggestion_cards_do_not_count():
    draft = ResponseDraft(
        main_response="Here are a few ideas.",
        suggestions=[Suggestion(title="Walk", explanation=" ".join(["step"] * 60))],
    )
    assert fit_length(draft, stage=GMMARStage.RECOMMEND, limit=50) == draft


def test_a_follow_up_question_never_replaces_the_question_it_refers_to():
    # Seen live: the offer was removed and "Would that be alright?" was left.
    draft = ResponseDraft(
        acknowledgment="Carrying that constant heaviness can take a toll.",
        main_response="Would you like to hear a few simple suggestions?",
        question="Would that be alright?",
    )
    limited = limit_questions(draft, allowed=True)
    assert limited.question is None
    assert limited.main_response == "Would you like to hear a few simple suggestions?"


def test_the_referred_question_is_moved_out_of_the_acknowledgment():
    draft = ResponseDraft(
        acknowledgment="Would you like a few ideas?",
        main_response="Tiredness can build up over a busy week.",
        question="Is that okay?",
    )
    limited = limit_questions(draft, allowed=True)
    assert limited.question == "Would you like a few ideas?"
    assert not limited.acknowledgment


def test_a_question_of_its_own_still_wins_over_the_body():
    draft = ResponseDraft(main_response="Sleep changes with age. Is that new?", question="How have you been sleeping?")
    limited = limit_questions(draft, allowed=True)
    assert limited.question == "How have you been sleeping?"
    assert "?" not in limited.main_response
