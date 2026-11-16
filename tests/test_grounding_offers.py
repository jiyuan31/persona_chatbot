"""An offer of ideas is not an answer, so it gets no "Not from approved sources"."""
from types import SimpleNamespace

from backend.gmmar.models import GMMARStage
from backend.main import states_information


def reply(stage, message, suggestions=()):
    return SimpleNamespace(gmmar_stage=stage, message=message, suggestions=list(suggestions))


def test_a_match_reply_that_only_offers_ideas_states_nothing():
    # Seen live after "I'd like to learn cooking".
    offer = reply(
        GMMARStage.MATCH,
        "Learning to cook is a wonderful step toward preparing wholesome home-cooked meals.\n\n"
        "Would you like to explore some simple recipe ideas?",
    )
    assert not states_information(offer)


def test_answers_still_count():
    assert states_information(reply(GMMARStage.MATCH, "Almonds and kiwi may help some people sleep."))
    assert states_information(reply(GMMARStage.MATCH, "Warm milk is a common choice. How did you sleep last night?"))
    assert states_information(reply(GMMARStage.RECOMMEND, "A few ideas.", [{"title": "Kiwi"}]))
    assert states_information(reply(None, "Almonds may help."))


def test_ask_mirror_and_greeting_replies_state_nothing():
    for stage in (GMMARStage.ASK, GMMARStage.MIRROR, GMMARStage.GREETING):
        assert not states_information(reply(stage, "Almonds may help."))
