from typing import Literal

from pydantic import BaseModel, Field


class SessionUserResponse(BaseModel):
    id: str
    account_type: str
    display_name: str | None = None
    # Set for an account that signs in with a username and password.
    username: str | None = None


class SessionResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: SessionUserResponse


class CurrentSessionResponse(BaseModel):
    user: SessionUserResponse
    session_id: str


class LoginStartRequest(BaseModel):
    # Where the sign-in was started, for counting (backend/auth/report.py).
    source: Literal["welcome", "account", "hint"] = "account"


class WelcomeEventRequest(BaseModel):
    # "shown": the Welcome screen was seen; "guest": "Start without signing in".
    event: Literal["shown", "guest"]


class LoginStartResponse(BaseModel):
    flow_id: str
    authorization_url: str
    expires_in: int


class LoginStatusResponse(BaseModel):
    status: str
    session: SessionResponse | None = None


class PasswordAuthRequest(BaseModel):
    """Register or log in. Checked in the route, so each box gets a plain
    message (backend/auth/passwords.py), not a schema error."""

    username: str = Field(max_length=200)
    password: str = Field(max_length=1000)


class LoginCompleteRequest(BaseModel):
    flow_id: str = Field(min_length=36, max_length=36)
    merge_guest_data: bool
