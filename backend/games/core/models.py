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
    can_skip: bool = True
    can_pause: bool = True
    can_end: bool = True
    progress_text: str | None = None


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
    conversation_id: str
    game_id: str
    game_version: int
    status: GameStatus
    state: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime


class StartGameRequest(BaseModel):
    conversation_id: str = Field(min_length=1, max_length=100)
    preferences: dict[str, Any] = Field(default_factory=dict)


class GameActionRequest(BaseModel):
    action: GameAction


class GameSessionResponse(BaseModel):
    session_id: str
    game_id: str
    status: GameStatus
    view: GameView
    safety_message: str | None = None
