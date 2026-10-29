"""The advice detector, scored on the labelled replies (scripts/measure_advice.py)."""

import pytest

from backend.gmmar.advice import advice_sentences, is_advice
from scripts.measure_advice import journaling_filter, load_cases, score


def test_the_detector_keeps_its_scores_on_the_labelled_replies():
    s = score(advice_sentences)
    # Below these, change the detector or the labels on purpose, not by accident.
    assert s.unrequested_caught >= 0.9
    assert s.unrequested_correct >= 0.9
    assert s.caught >= 0.85


def test_it_catches_far_more_than_the_journaling_filter():
    assert score(advice_sentences).unrequested_caught > score(journaling_filter).unrequested_caught + 0.5


def test_support_lines_are_never_flagged():
    for case in load_cases():
        for sentence in advice_sentences(case["reply"]):
            assert not any(phrase in sentence for phrase in case["support"]), (case["id"], sentence)


@pytest.mark.parametrize(
    "sentence",
    [
        "Would you like a few gentle ideas to ease it?",
        "You can tell me as much or as little as you like.",
        "It can help to talk with your doctor about how you are feeling.",
        "If the pain is severe, contact your local emergency service right away.",
        "Adults aged 65 and older need at least 150 minutes of activity a week.",
    ],
)
def test_not_advice(sentence):
    assert not is_advice(sentence)


@pytest.mark.parametrize(
    "sentence",
    [
        "Focus on keeping a steady, relaxed breathing rhythm.",
        "Establishing a consistent schedule can help support better rest.",
        "It might be a good idea to call a friend after dinner.",
        "Make sure to wear gloves.",
    ],
)
def test_advice(sentence):
    assert is_advice(sentence)
