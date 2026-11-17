"""A transcript that only labels a sound is no words at all."""
import pytest

from backend.speech.transcription import spoken_words


@pytest.mark.parametrize("label", ["<noise>", "[silence]", "(inaudible)", " <noise> <noise> ", "[music] (laughter)"])
def test_sound_labels_are_not_words(label):
    # Seen live: background hiss came back as "<noise>".
    assert spoken_words(label) == ""


@pytest.mark.parametrize(
    "text",
    [
        "Good morning.",
        "I took my pills (the blue ones) this morning",
        "Remind me at 8 <please>",
    ],
)
def test_real_speech_is_kept(text):
    assert spoken_words(text) == text
