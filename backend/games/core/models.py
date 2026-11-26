from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


GameStatus = Literal["active", "paused", "completed", "cancelled"]
GameViewType = Literal[
    "message",
    "choice",
    "text_input",
    "image_choice",
    "card_grid",
    # A grid of cells to tap, row by row (options), board_columns wide: a
    # noughts and crosses board, a word search.
    "board",
    "summary",
]
GameActionType = Literal[
    "start",
    "choose",
    "submit_text",
    "hint",
    "skip",
    "pause",
    "resume",
    "end",
]


class GameLevel(BaseModel):
    """A difficulty the player can pick; `preferences` is what the game starts with."""

    id: str = Field(min_length=1, max_length=50)
    label: str = Field(min_length=1, max_length=50)
    description: str = Field(min_length=1, max_length=200)
    preferences: dict[str, Any] = Field(default_factory=dict)
    # An icon for the level's button, by name from the app's icon set
    # (frontend-next/components/MenuIcons.tsx), e.g. a quiz topic's. None: no icon.
    icon: str | None = Field(default=None, max_length=40)


class GameDefinition(BaseModel):
    id: str = Field(min_length=1, max_length=100)
    version: int = Field(default=1, ge=1)
    title: str = Field(min_length=1, max_length=150)
    description: str = Field(min_length=1, max_length=500)
    instructions: str = Field(min_length=1, max_length=1000)
    estimated_minutes: int = Field(default=5, ge=1, le=60)
    supports: list[str] = Field(default_factory=list)
    icon_url: str | None = None
    enabled: bool = True
    uses_gemini: bool = False
    requires_images: bool = False
    minimum_players: int = Field(default=1, ge=1)
    maximum_players: int = Field(default=1, ge=1)
    # Optional difficulty choices shown before the game starts. Empty means
    # the game starts straight away with its defaults.
    levels: list[GameLevel] = Field(default_factory=list)
    # A game that never ends (My Garden): starting it opens the player's one
    # save, which catches up on the days away (GamePlugin.refresh_state).
    ongoing: bool = False
    # The line above the levels, when they are not difficulties ("Choose how
    # to play:"). None: the client's "Choose a level to start:".
    levels_prompt: str | None = Field(default=None, max_length=100)


class GameOption(BaseModel):
    id: str
    label: str
    description: str | None = None
    image_url: str | None = None
    # A picture card's state, for how it is drawn: face down (the client draws
    # the back itself, so the board never shows blank boxes while the back's
    # picture loads), turned up this turn, a shown mismatch, or matched.
    # The description still says the same in words, for screen readers.
    # On a board: "selected" for a first tap, "matched" for part of a found
    # word or a winning line, "hint" for a letter shown as a hint.
    # "done": care already given (My Garden's "Done today"), shown quieter.
    state: Literal["face_down", "selected", "mismatch", "matched", "hint", "done"] | None = None
    # Shown but not choosable (a board square already taken).
    disabled: bool = False
    # A few words shown with it where room is short, such as on a label
    # ("2 Nov"); description says it in full, for screen readers.
    caption: str | None = None


class GameMeter(BaseModel):
    """One of a looked-after thing's needs, as a row of dots ("Water ●●●○○")."""

    label: str
    value: int = Field(ge=0)
    max: int = Field(ge=1)
    # Which colour its dots are ("water" blue, "sun" yellow, "food" green):
    # each need its own, none alarming. None: the app's usual colour.
    colour: str | None = None
    # Below what it needs: shown gently ("a little low"), never in red.
    low: bool = False
    # A small picture before its label (the button that fills it).
    icon_url: str | None = None
    # How it is, in a word after the dots ("Plenty", "Just enough"), so the
    # dots need not be counted. None: the dots alone.
    word: str | None = None


class GameView(BaseModel):
    type: GameViewType
    title: str | None = None
    message: str
    options: list[GameOption] = Field(default_factory=list)
    image_url: str | None = None
    image_alt: str | None = None
    # Pictures drawn over image_url, the same size (My Garden's greenfly or a
    # ladybird visiting, on whatever plant is growing). image_alt covers them.
    image_layers: list[str] = Field(default_factory=list)
    # A scene drawn behind image_url, the same size (My Garden's windowsill,
    # its sky following the time of day). image_alt covers it too.
    image_backdrop: str | None = None
    allow_text_input: bool = False
    input_placeholder: str | None = None
    # A multi-line answer box, for answers longer than a word or two.
    input_multiline: bool = False
    # Questions to ask about the picture, for someone playing alongside the
    # player (Memory Lane's pictures). Shown as a short list; empty for none.
    talking_points: list[str] = Field(default_factory=list)
    # A row of pictures shown with the question, each with its word: a
    # pattern to continue (What Comes Next?'s colours and shapes). Empty for none.
    sequence: list[GameOption] = Field(default_factory=list)
    # Needs shown as rows of dots (My Garden's water, sunlight, happiness).
    meters: list[GameMeter] = Field(default_factory=list)
    # Things kept from earlier play, shown as a row of small pictures with
    # their names (My Garden's picked flowers). ``shelf_title`` heads it, and
    # ``shelf_empty`` says what will appear there before anything has.
    shelf: list[GameOption] = Field(default_factory=list)
    # Short effects to play over the picture, one after another ("water",
    # "grow"; "name:detail" where one needs a detail), and a number that
    # changes whenever they are new: the client plays each set once.
    effects: list[str] = Field(default_factory=list)
    effect_key: int | None = None
    shelf_title: str | None = None
    shelf_empty: str | None = None
    # A scene to stand the shelf's things in (My Garden's greenhouse, its sky
    # by the time of day): the client puts them on its shelves, eight to a
    # page, oldest first. None: a plain row.
    shelf_scene: str | None = None
    # An ongoing game (GameDefinition.ongoing): the client offers "Done for
    # today" instead of pause and end, and keeps no "game in progress" slot.
    ongoing: bool = False
    # A board view's width in cells (its options are the cells, row by row).
    board_columns: int | None = Field(default=None, ge=1, le=12)
    # Things to find, each "matched" once found: a word search's words.
    checklist: list[GameOption] = Field(default_factory=list)
    # A short line with the checklist: which ways a word search's words run.
    checklist_note: str | None = None
    can_skip: bool = True
    can_pause: bool = True
    can_end: bool = True
    # Offer a "hint" action. Off by default; games that support hints turn it on.
    can_hint: bool = False
    progress_text: str | None = None
    # The same progress as numbers, for a row of dots beside progress_text:
    # how many are done (answered, or pairs found) out of how many.
    progress_done: int | None = None
    progress_total: int | None = None
    # On an end screen: one mark per question reached, True for a right answer
    # and False otherwise, shown as a row of ticks. Only at the end: while
    # playing, a running tally of misses would discourage.
    result_marks: list[bool] | None = None
    # Set on a finished game's summary when the player made no mistakes, so
    # the client can celebrate. Always False while playing or when stopped early.
    perfect_score: bool = False
    # Set on the end screen when this game beats the player's earlier best
    # at the same level (never on a first game or a tie).
    personal_best: bool = False
    # Set on the end screen when finishing this game earned a sticker for
    # the player's collection (games/core/collection.py).
    new_sticker: GameOption | None = None
    # On an end screen when finishing earned no sticker: today's was already
    # earned, or this season's album is full. Never on a game stopped early.
    sticker_note: str | None = None
    # The result of the last move ("That is correct. …", "The word was river."),
    # shown apart from the next question; joined onto it, a quick reader
    # could miss whether they were right. None when there is nothing to say.
    feedback: str | None = None
    # True: a right answer (shown with a tick). False: not right (a calm note
    # with the answer). None: neither, such as a skip or an acknowledgement.
    feedback_correct: bool | None = None


class GameAction(BaseModel):
    type: GameActionType
    option_id: str | None = None
    text: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def validate_payload(self):
        if self.type == "choose" and not self.option_id:
            raise ValueError("A choice action requires option_id.")
        if self.type == "submit_text" and not (self.text or "").strip():
            raise ValueError("A text action requires non-empty text.")
        return self


class GameSession(BaseModel):
    id: str
    user_id: str
    conversation_id: str | None  # None: started from the Games page
    game_id: str
    game_version: int
    status: GameStatus
    state: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime


class StartGameRequest(BaseModel):
    # Omitted (None) for a game started from the Games page.
    conversation_id: str | None = Field(default=None, min_length=1, max_length=100)
    preferences: dict[str, Any] = Field(default_factory=dict)


class GameActionRequest(BaseModel):
    action: GameAction


class GameSessionResponse(BaseModel):
    session_id: str
    game_id: str
    status: GameStatus
    view: GameView
    safety_message: str | None = None
