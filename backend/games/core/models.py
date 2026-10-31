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


class GameOption(BaseModel):
    id: str
    label: str
    description: str | None = None
    image_url: str | None = None


class GameView(BaseModel):
    type: GameViewType
    title: str | None = None
    message: str
    options: list[GameOption] = Field(default_factory=list)
    image_url: str | None = None
    image_alt: str | None = None
    allow_text_input: bool = False
    input_placeholder: str | None = None
    # A multi-line answer box, for answers longer than a word or two.
    input_multiline: bool = False
    can_skip: bool = True
    can_pause: bool = True
    can_end: bool = True
    # Offer a "hint" action. Off by default; games that support hints turn it on.
    can_hint: bool = False
    progress_text: str | None = None
    # Set on a finished game's summary when the player made no mistakes, so
    # the client can celebrate. Always False while playing or when stopped early.
    perfect_score: bool = False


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
