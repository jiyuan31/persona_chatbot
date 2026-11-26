from collections.abc import Sequence
import json
import os
import random
import re
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, ValidationError, model_validator

from ...core.base import GamePlugin
from ...core.reactions import missed_answer, right_answer, run_of_right
from ...core.variety import pick_fresh, reached
from ...core.progress import result_marks, stopped_message
from ...core.models import GameAction, GameDefinition, GameOption, GameView


MEDIA_BASE_URL = os.getenv(
    "MEDIA_BASE_URL",
    "http://localhost:8000/media",
).rstrip("/")
ICON_URL = f"{MEDIA_BASE_URL}/games/word-unscramble/icon.svg"

CONTENT_PATH = Path(__file__).with_name("content.json")
WORDS = json.loads(CONTENT_PATH.read_text(encoding="utf-8"))
WORDS_BY_ID = {entry["id"]: entry for entry in WORDS}
DEFAULT_WORD_COUNT = 5
# Always a way through: hints go on until only the last letter is left to
# place: the first letter, then a picture of the word (where there is one),
# then a letter at a time. Every third wrong try brings the next hint by
# itself. Only after this many wrong tries is the word shown.
HELP_EVERY = 3
GIVE_UP_AFTER = 9


def hint_steps(entry: dict[str, Any]) -> list[str]:
    """The hints for a word, in order: "letter" or "picture"."""
    steps = ["letter"]
    if entry.get("picture"):
        steps.append("picture")
    return steps + ["letter"] * max(0, len(entry["word"]) - 2)


def normalise(text: str) -> str:
    return re.sub(r"[^A-Z]", "", text.upper())


MAX_TYPO_DISTANCE = 2  # letters wrong, missing or extra that still count as "close"
SINGLE_WORD = re.compile(r"[A-Za-z]+")


def edit_distance(a: str, b: str) -> int:
    """Levenshtein distance: single-letter changes, insertions or deletions."""
    previous = list(range(len(b) + 1))
    for i, char_a in enumerate(a, start=1):
        current = [i]
        for j, char_b in enumerate(b, start=1):
            current.append(
                min(
                    previous[j] + 1,
                    current[j - 1] + 1,
                    previous[j - 1] + (char_a != char_b),
                )
            )
        previous = current
    return previous[-1]


def is_close_attempt(text: str, word: str) -> bool:
    """One letters-only word that rearranges the tiles or is a small typo of the word."""
    typed = text.strip()
    if not SINGLE_WORD.fullmatch(typed):
        return False
    typed = typed.upper()
    return sorted(typed) == sorted(word) or edit_distance(typed, word) <= MAX_TYPO_DISTANCE


def scramble(word: str) -> str:
    letters = list(word)
    while True:
        random.shuffle(letters)
        shuffled = "".join(letters)
        if shuffled != word:
            return shuffled


class WordUnscrambleState(BaseModel):
    word_ids: list[str] = Field(min_length=1)
    # Shuffled once, so a resumed game shows the same letters.
    scrambles: list[str] = Field(min_length=1)
    current_index: int = Field(default=0, ge=0)
    attempts: int = Field(default=0, ge=0)
    hints_used: int = Field(default=0, ge=0)
    responses: list[dict[str, Any]] = Field(default_factory=list)
    feedback: str | None = None
    # Whether that feedback is for a right answer (shown with a tick), a wrong
    # one, or neither (a skip, an acknowledgement): GameView.feedback_correct.
    feedback_correct: bool | None = None
    finished: bool = False
    cancelled: bool = False

    @model_validator(mode="after")
    def validate_words(self):
        if len(self.word_ids) != len(self.scrambles):
            raise ValueError("Every word needs its scrambled letters.")
        for word_id, scrambled in zip(self.word_ids, self.scrambles):
            entry = WORDS_BY_ID.get(word_id)
            if entry is None:
                raise ValueError("The game references an unknown word.")
            if sorted(scrambled) != sorted(entry["word"]):
                raise ValueError("The scrambled letters do not match the word.")
        if self.current_index > len(self.word_ids):
            raise ValueError("The game position is invalid.")
        if self.current_index < len(self.word_ids):
            if self.hints_used > len(hint_steps(WORDS_BY_ID[self.word_ids[self.current_index]])):
                raise ValueError("Too many hints for this word.")
        return self


class WordUnscrambleGame(GamePlugin):
    @property
    def definition(self) -> GameDefinition:
        return GameDefinition(
            id="word_unscramble",
            version=1,
            title="Word Unscramble",
            description="Put the letters in order.",
            instructions=(
                "Read the clue, then tap the letters in order to spell the word "
                "(or type it). Stuck? Ask for a hint: the first letter, then a "
                "picture, then a letter at a time, until it falls into place. "
                "There is no time limit."
            ),
            estimated_minutes=5,
            supports=["language", "attention", "problem_solving"],
            icon_url=ICON_URL,
            uses_gemini=False,
            requires_images=False,
        )

    async def create_initial_state(
        self,
        *,
        user_id: str,
        preferences: dict[str, Any],
        recently_seen: Sequence[str] = (),
    ) -> dict[str, Any]:
        word_count = preferences.get("word_count", DEFAULT_WORD_COUNT)
        if (
            not isinstance(word_count, int)
            or isinstance(word_count, bool)
            or not 1 <= word_count <= len(WORDS)
        ):
            raise ValueError(f"word_count must be between 1 and {len(WORDS)}.")
        word_ids = pick_fresh(WORDS_BY_ID, word_count, recently_seen)
        return WordUnscrambleState(
            word_ids=word_ids,
            scrambles=[scramble(WORDS_BY_ID[w]["word"]) for w in word_ids],
        ).model_dump()

    def seen_item_ids(self, state: dict[str, Any]) -> list[str]:
        return reached(state["word_ids"], state.get("current_index", 0), bool(state.get("finished")))

    async def validate_state(self, state: dict[str, Any]) -> dict[str, Any]:
        try:
            return WordUnscrambleState.model_validate(state).model_dump()
        except ValidationError as exc:
            raise ValueError("The saved Word Unscramble game is invalid.") from exc

    async def render(
        self,
        *,
        state: dict[str, Any],
        user_context: dict[str, Any],
    ) -> GameView:
        current = WordUnscrambleState.model_validate(state)
        total = len(current.word_ids)

        if current.finished:
            solved = sum(response["solved"] for response in current.responses)
            hints = sum(response["hints"] for response in current.responses)
            if current.cancelled:
                message = stopped_message(
                    "We stopped the game.",
                    answered=len(current.responses),
                    right=solved,
                    noun="word",
                    nouns="words",
                    verb="tried",
                )
            else:
                message = (
                    f"You unscrambled {solved} of {total} words. "
                    "Thanks for playing!"
                )
            return GameView(
                type="summary",
                title="Word Unscramble",
                message=message,
                feedback=None if current.cancelled else current.feedback,
                feedback_correct=None if current.cancelled else current.feedback_correct,
                can_skip=False,
                can_pause=False,
                can_end=False,
                progress_text="Finished",
                result_marks=result_marks(
                    current.word_ids,
                    current.responses,
                    key="word_id",
                    reached=current.current_index if current.cancelled else len(current.word_ids),
                    right="solved",
                ),
                # Every word found, with no hints, skips or shown answers.
                perfect_score=(
                    not current.cancelled and solved == total and hints == 0
                ),
            )

        entry = WORDS_BY_ID[current.word_ids[current.current_index]]
        scrambled = current.scrambles[current.current_index]
        steps = hint_steps(entry)
        given = steps[: current.hints_used]
        letters = given.count("letter")
        lines = [f"Clue: {entry['clue']}"]
        if letters:
            start = entry["word"][:letters]
            lines.append(f"Hint: the word starts with {' '.join(start)}.")
        picture = "picture" in given
        return GameView(
            type="text_input",
            title="Word Unscramble",
            message="\n\n".join(lines),
            # A picture of the word, once asked for. Its alt text does not say
            # the word, which would give the answer away to a screen reader.
            image_url=f"{MEDIA_BASE_URL}/games/{entry['picture']}" if picture else None,
            image_alt="A picture clue" if picture else None,
            feedback=current.feedback,
            feedback_correct=current.feedback_correct,
            # The shuffled letters, shown as tiles; not choices to click.
            options=[
                GameOption(id=f"letter-{i}", label=letter)
                for i, letter in enumerate(scrambled)
            ],
            allow_text_input=True,
            input_placeholder="Type the word",
            can_hint=current.hints_used < len(steps),
            progress_text=f"Word {current.current_index + 1} of {total}",
            progress_done=current.current_index,
            progress_total=total,
        )

    async def handle_action(
        self,
        *,
        state: dict[str, Any],
        action: GameAction,
        user_context: dict[str, Any],
    ) -> dict[str, Any]:
        current = WordUnscrambleState.model_validate(state)
        if current.finished:
            raise ValueError("This game is already finished.")

        if action.type == "end":
            current.finished = True
            current.cancelled = True
            current.feedback = None
            current.feedback_correct = None
            return current.model_dump()
        if action.type in {"pause", "resume", "start"}:
            return current.model_dump()

        entry = WORDS_BY_ID[current.word_ids[current.current_index]]
        word = entry["word"]
        steps = hint_steps(entry)
        if action.type == "hint":
            if current.hints_used >= len(steps):
                raise ValueError("There are no more hints for this word.")
            current.hints_used += 1
            current.feedback = None
            current.feedback_correct = None
            return current.model_dump()
        if action.type == "skip":
            current.feedback = f"We skipped that one. The word was {word}."
            current.feedback_correct = None
            return self._finish_word(current, solved=False).model_dump()
        if action.type != "submit_text":
            raise ValueError("That action is not supported by this game.")

        if normalise(action.text or "") == word:
            run = run_of_right(current.responses, key="solved") + 1
            lead = right_answer(user_context, previous=current.feedback, run=run)
            current.feedback = f"{lead} The word was {word}."
            current.feedback_correct = True
            return self._finish_word(current, solved=True).model_dump()

        current.attempts += 1
        if current.attempts >= GIVE_UP_AFTER:
            current.feedback = f"{missed_answer(user_context, previous=current.feedback)} The word was {word}."
            current.feedback_correct = False
            return self._finish_word(current, solved=False).model_dump()
        if current.attempts % HELP_EVERY == 0 and current.hints_used < len(steps):
            # Stuck: the next hint comes by itself, rather than the word ending.
            current.hints_used += 1
            given = "a picture" if steps[current.hints_used - 1] == "picture" else "another letter"
            current.feedback = f"Not quite. Here’s {given} to help."
        else:
            current.feedback = "Not quite. Have another go, or ask for a hint."
        current.feedback_correct = False
        return current.model_dump()

    async def is_low_risk_text(self, *, state: dict[str, Any], text: str) -> bool:
        # An attempt at the word (rearranged tiles or a small typo) cannot say
        # anything worrying, so it skips the slow model check; the keyword
        # rules still run. Anything else (spaces, other words) is fully checked.
        current = WordUnscrambleState.model_validate(state)
        if current.finished:
            return False
        word = WORDS_BY_ID[current.word_ids[current.current_index]]["word"]
        return is_close_attempt(text, word)

    @staticmethod
    def _finish_word(state: WordUnscrambleState, *, solved: bool) -> WordUnscrambleState:
        state.responses.append(
            {
                "word_id": state.word_ids[state.current_index],
                "solved": solved,
                "attempts": state.attempts + (1 if solved else 0),
                "hints": state.hints_used,
            }
        )
        state.current_index += 1
        state.attempts = 0
        state.hints_used = 0
        if state.current_index >= len(state.word_ids):
            state.finished = True
        return state
