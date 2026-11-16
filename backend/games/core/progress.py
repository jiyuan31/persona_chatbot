"""Shared wording for a game that was stopped before the end, and the end
screen's row of marks."""


def result_marks(
    item_ids: list[str],
    responses: list[dict],
    *,
    key: str,
    reached: int,
    right: str = "correct",
) -> list[bool] | None:
    """One mark per question reached, in order: True when answered right,
    False when not (a wrong answer or a skip, alike). Shown on the end screen
    only, never while playing: a running tally of misses discourages."""
    done_right = {response[key] for response in responses if response.get(right)}
    marks = [item_id in done_right for item_id in item_ids[:reached]]
    return marks or None


def stopped_message(
    stopped: str,
    *,
    answered: int,
    right: int,
    noun: str,
    nouns: str,
    verb: str = "answered",
    again: str = "You can play again any time.",
) -> str:
    """ "We stopped the quiz. You answered 2 questions and got 1 right. You can
    play again any time." Stopping early used to say only that it stopped,
    even after several answers; with nothing answered it still does."""
    if not answered:
        return f"{stopped} {again}"
    return f"{stopped} You {verb} {answered} {noun if answered == 1 else nouns} and got {right} right. {again}"
