import os
import random
from collections import Counter
from collections.abc import Sequence
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError, model_validator

from ...core.base import GamePlugin
from ...core.variety import pick_fresh
from ...core.models import (
    GameAction,
    GameDefinition,
    GameLevel,
    GameOption,
    GameView,
)


MEDIA_BASE_URL = os.getenv(
    "MEDIA_BASE_URL",
    "http://localhost:8000/media",
).rstrip("/")
IMAGE_DIRECTORY = f"{MEDIA_BASE_URL}/games/picture-matching"

PICTURE_PAIRS = (
    {
        "id": "apple",
        "label": "Apple",
        "image_url": f"{IMAGE_DIRECTORY}/apple.svg",
        "alt_text": "A red apple with a green leaf.",
    },
    {
        "id": "flower",
        "label": "Flower",
        "image_url": f"{IMAGE_DIRECTORY}/flower.svg",
        "alt_text": "A pink flower with a yellow center.",
    },
    {
        "id": "bird",
        "label": "Bird",
        "image_url": f"{IMAGE_DIRECTORY}/bird.svg",
        "alt_text": "A small blue bird perched on a branch.",
    },
    {
        "id": "teacup",
        "label": "Teacup",
        "image_url": f"{IMAGE_DIRECTORY}/teacup.svg",
        "alt_text": "A blue teacup filled with tea.",
    },
    {
        "id": "tree",
        "label": "Tree",
        "image_url": f"{IMAGE_DIRECTORY}/tree.svg",
        "alt_text": "A leafy green tree.",
    },
    {
        "id": "sun",
        "label": "Sun",
        "image_url": f"{IMAGE_DIRECTORY}/sun.svg",
        "alt_text": "A bright yellow sun.",
    },
    {
        "id": "fish",
        "label": "Fish",
        "image_url": f"{IMAGE_DIRECTORY}/fish.svg",
        "alt_text": "An orange fish swimming.",
    },
    {
        "id": "grapes",
        "label": "Grapes",
        "image_url": f"{IMAGE_DIRECTORY}/grapes.svg",
        "alt_text": "A bunch of purple grapes.",
    },
    {
        "id": "dog",
        "label": "Dog",
        "image_url": f"{IMAGE_DIRECTORY}/dog.svg",
        "alt_text": "A friendly brown dog with floppy ears.",
    },
    {
        "id": "elephant",
        "label": "Elephant",
        "image_url": f"{IMAGE_DIRECTORY}/elephant.svg",
        "alt_text": "A grey elephant with a long trunk.",
    },
    {
        "id": "sheep",
        "label": "Sheep",
        "image_url": f"{IMAGE_DIRECTORY}/sheep.svg",
        "alt_text": "A fluffy white sheep standing on grass.",
    },
    {
        "id": "cat",
        "label": "Cat",
        "image_url": f"{IMAGE_DIRECTORY}/cat.svg",
        "alt_text": "A black cat sitting with its tail curled.",
    },
)
PICTURES_BY_ID = {picture["id"]: picture for picture in PICTURE_PAIRS}
CARD_BACK_URL = f"{IMAGE_DIRECTORY}/card-back.svg"


class PictureCard(BaseModel):
    id: str
    pair_id: str
    label: str
    image_url: str
    alt_text: str


class PictureMatchingState(BaseModel):
    cards: list[PictureCard] = Field(min_length=4)
    selected_card_ids: list[str] = Field(default_factory=list)
    matched_card_ids: list[str] = Field(default_factory=list)
    phase: Literal["playing", "showing_mismatch"] = "playing"
    turns: int = Field(default=0, ge=0)
    number_of_pairs: int = Field(ge=2, le=len(PICTURE_PAIRS))
    # What to do next ("Choose one more card."), or the result of a turn.
    feedback: str
    # Set with a turn's result: True for a pair found, False for two different
    # pictures; None while feedback is only what to do next.
    feedback_correct: bool | None = None
    finished: bool = False
    cancelled: bool = False

    @model_validator(mode="after")
    def validate_board(self):
        card_ids = [card.id for card in self.cards]
        if len(card_ids) != len(set(card_ids)):
            raise ValueError("The board contains duplicate card IDs.")
        if len(self.cards) != self.number_of_pairs * 2:
            raise ValueError("The board size does not match its pair count.")

        pair_counts = Counter(card.pair_id for card in self.cards)
        if (
            len(pair_counts) != self.number_of_pairs
            or any(count != 2 for count in pair_counts.values())
        ):
            raise ValueError("Each picture must appear exactly twice.")

        for card in self.cards:
            picture = PICTURES_BY_ID.get(card.pair_id)
            if picture is None or (
                card.label != picture["label"]
                or card.image_url != picture["image_url"]
                or card.alt_text != picture["alt_text"]
                or card.id not in {f"{card.pair_id}-1", f"{card.pair_id}-2"}
            ):
                raise ValueError("The board contains unknown picture content.")

        known_ids = set(card_ids)
        selected = self.selected_card_ids
        matched = self.matched_card_ids
        if len(selected) != len(set(selected)) or not set(selected) <= known_ids:
            raise ValueError("The board contains invalid selected cards.")
        if len(matched) != len(set(matched)) or not set(matched) <= known_ids:
            raise ValueError("The board contains invalid matched cards.")
        if set(selected) & set(matched):
            raise ValueError("A card cannot be selected and already matched.")

        matched_pairs = Counter(
            card.pair_id for card in self.cards if card.id in set(matched)
        )
        if any(count != 2 for count in matched_pairs.values()):
            raise ValueError("Matched pictures must be recorded in pairs.")

        if self.phase == "showing_mismatch":
            if len(selected) != 2:
                raise ValueError("A mismatch must show two selected cards.")
            selected_pairs = {
                card.pair_id for card in self.cards if card.id in set(selected)
            }
            if len(selected_pairs) != 2:
                raise ValueError("The visible cards are not a mismatch.")
        elif len(selected) > 1:
            raise ValueError("Only one card may be selected while playing.")

        if self.cancelled and not self.finished:
            raise ValueError("A cancelled game must be finished.")
        if self.finished and not self.cancelled and len(matched) != len(self.cards):
            raise ValueError("A completed game must match every card.")
        return self


class PictureMatchingGame(GamePlugin):
    @property
    def definition(self) -> GameDefinition:
        return GameDefinition(
            id="picture_matching",
            version=1,
            title="Picture Matching",
            description="Find the matching pictures.",
            instructions=(
                "Choose two cards to find a matching pair. Cards that do not "
                "match stay visible until you choose your next card. There is "
                "no time limit, and you can pause or stop whenever you like."
            ),
            estimated_minutes=5,
            supports=["visual_attention", "visual_memory", "enjoyment"],
            icon_url=f"{IMAGE_DIRECTORY}/apple.svg",
            uses_gemini=False,
            requires_images=True,
            levels=[
                GameLevel(
                    id="easy",
                    label="Easy",
                    description="2 pairs (4 cards)",
                    preferences={"number_of_pairs": 2},
                ),
                GameLevel(
                    id="medium",
                    label="Medium",
                    description="3 pairs (6 cards)",
                    preferences={"number_of_pairs": 3},
                ),
                GameLevel(
                    id="hard",
                    label="Hard",
                    description="5 pairs (10 cards)",
                    preferences={"number_of_pairs": 5},
                ),
            ],
        )

    async def create_initial_state(
        self,
        *,
        user_id: str,
        preferences: dict[str, Any],
        recently_seen: Sequence[str] = (),
    ) -> dict[str, Any]:
        number_of_pairs = preferences.get("number_of_pairs", 3)
        if (
            not isinstance(number_of_pairs, int)
            or isinstance(number_of_pairs, bool)
            or not 2 <= number_of_pairs <= len(PICTURE_PAIRS)
        ):
            raise ValueError(
                f"number_of_pairs must be between 2 and {len(PICTURE_PAIRS)}."
            )

        selected_pictures = [
            PICTURES_BY_ID[picture_id]
            for picture_id in pick_fresh(PICTURES_BY_ID, number_of_pairs, recently_seen)
        ]
        cards = [
            PictureCard(
                id=f"{picture['id']}-{copy_number}",
                pair_id=picture["id"],
                label=picture["label"],
                image_url=picture["image_url"],
                alt_text=picture["alt_text"],
            )
            for picture in selected_pictures
            for copy_number in (1, 2)
        ]
        random.shuffle(cards)
        return PictureMatchingState(
            cards=cards,
            number_of_pairs=number_of_pairs,
            feedback="Choose a card to reveal its picture.",
        ).model_dump()

    def seen_item_ids(self, state: dict[str, Any]) -> list[str]:
        # The whole board is dealt at once: every picture on it counts.
        return list(dict.fromkeys(card["pair_id"] for card in state["cards"]))

    async def validate_state(self, state: dict[str, Any]) -> dict[str, Any]:
        try:
            return PictureMatchingState.model_validate(state).model_dump()
        except ValidationError as exc:
            raise ValueError("The saved picture matching state is invalid.") from exc

    async def render(
        self,
        *,
        state: dict[str, Any],
        user_context: dict[str, Any],
    ) -> GameView:
        current = PictureMatchingState.model_validate(state)
        if current.finished:
            pairs_found = len(current.matched_card_ids) // 2
            if not current.cancelled:
                message = "You found all the matching pictures. Thanks for playing!"
            elif pairs_found:
                message = (
                    f"We stopped the game. You found {pairs_found} of "
                    f"{current.number_of_pairs} pairs. You can play again any time."
                )
            else:
                message = "We stopped the game. You can play again any time."
            return GameView(
                type="summary",
                title="Picture Matching",
                message=message,
                can_skip=False,
                can_pause=False,
                can_end=False,
                progress_text=(
                    f"Finished in {current.turns} turns"
                    if not current.cancelled
                    else "Finished"
                ),
                # Perfect = every pair found without a single mismatch.
                perfect_score=(
                    not current.cancelled
                    and current.turns == current.number_of_pairs
                ),
            )

        selected = set(current.selected_card_ids)
        matched = set(current.matched_card_ids)
        mismatch = current.phase == "showing_mismatch"
        options: list[GameOption] = []
        for position, card in enumerate(current.cards, start=1):
            revealed = card.id in selected or card.id in matched
            if card.id in matched:
                description = f"Matched. {card.alt_text}"
                card_state = "matched"
            elif card.id in selected:
                # A shown mismatch can still be chosen: it turns back over first.
                prefix = "Not a match" if mismatch else "Selected"
                description = f"{prefix}. {card.alt_text}"
                card_state = "mismatch" if mismatch else "selected"
            else:
                description = "Face-down card."
                card_state = "face_down"
            options.append(
                GameOption(
                    id=card.id,
                    label=f"Card {position}",
                    description=description,
                    image_url=card.image_url if revealed else CARD_BACK_URL,
                    state=card_state,
                )
            )

        # A turn's result is shown apart from what to do next.
        if current.feedback_correct is None:
            result, message = None, current.feedback
        elif mismatch:
            result = current.feedback
            # One line, like the others, so the board below does not move.
            message = "Take your time. They turn back at your next card."
        else:
            result, message = current.feedback, "Choose another pair when you are ready."

        return GameView(
            type="card_grid",
            title="Picture Matching",
            message=message,
            feedback=result,
            feedback_correct=current.feedback_correct,
            options=options,
            progress_text=(
                f"Matched {len(matched) // 2} of "
                f"{current.number_of_pairs} pairs"
            ),
            progress_done=len(matched) // 2,
            progress_total=current.number_of_pairs,
            can_skip=False,
            can_pause=True,
            can_end=True,
        )

    async def handle_action(
        self,
        *,
        state: dict[str, Any],
        action: GameAction,
        user_context: dict[str, Any],
    ) -> dict[str, Any]:
        current = PictureMatchingState.model_validate(state)
        if current.finished:
            raise ValueError("This picture matching game is already finished.")

        if action.type == "end":
            current.finished = True
            current.cancelled = True
            return current.model_dump()
        if action.type in {"pause", "resume", "start"}:
            return current.model_dump()
        if action.type != "choose":
            raise ValueError("That action is not supported by picture matching.")

        if current.phase == "showing_mismatch":
            # The mismatched pair stays visible until the next pick, which
            # turns it back over and then counts as the first card of a new turn.
            current.selected_card_ids = []
            current.phase = "playing"
            if action.option_id == "continue":
                # Sessions saved while the board still offered Continue.
                current.feedback = "Choose another card."
                current.feedback_correct = None
                return current.model_dump()

        card = next(
            (card for card in current.cards if card.id == action.option_id),
            None,
        )
        if card is None:
            raise ValueError("That card is not on the board.")
        if card.id in current.matched_card_ids:
            raise ValueError("That picture has already been matched.")
        if card.id in current.selected_card_ids:
            raise ValueError("Choose a different card.")

        current.selected_card_ids.append(card.id)
        if len(current.selected_card_ids) == 1:
            current.feedback = "Choose one more card."
            current.feedback_correct = None
            return current.model_dump()

        first_card_id, second_card_id = current.selected_card_ids
        cards_by_id = {board_card.id: board_card for board_card in current.cards}
        first_card = cards_by_id[first_card_id]
        second_card = cards_by_id[second_card_id]
        current.turns += 1

        if first_card.pair_id == second_card.pair_id:
            current.matched_card_ids.extend(current.selected_card_ids)
            current.selected_card_ids = []
            current.feedback = "You found a matching pair!"
            current.feedback_correct = True
            if len(current.matched_card_ids) == len(current.cards):
                current.finished = True
        else:
            current.phase = "showing_mismatch"
            current.feedback = "These pictures are different."
            current.feedback_correct = False

        return current.model_dump()
