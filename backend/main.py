"""FastAPI application entry point for onboarding, avatar selection, and chat.

This module wires together the in-memory repositories and the Gemini-backed chat
service so the frontend can drive persona customization and conversation flows.
"""

from contextlib import asynccontextmanager
from typing import Any, Annotated

from fastapi import (
    Depends,
    FastAPI,
    HTTPException,
    Body,
)

from fastapi.responses import JSONResponse

from .dependencies import get_current_user_id
from .persona.definition import (
    get_persona_defaults,
    get_public_persona_schema,
)
from .persona.repository import PersonaRepository
from .persona.validation import (
    PersonaValidationError,
    validate_persona_values,
)

from .user_profile.definition import (
    get_profile_defaults,
    get_public_profile_schema
)
from .user_profile.repository import UserProfileRepository
from .user_profile.validation import validate_user_profile

from .avatar.catalog import (
    AVATAR_CATALOG_BY_ID,
    get_public_avatar_catalog
)
from .avatar.repository import AvatarRepository
from .avatar.schemas import (
    UserAvatarResponse,
    AvatarSelectionRequest,
)

from .schemas import (
    ChatRequest,
    ChatResponse,
    PersonaResponse,
    PersonaUpdateRequest,
    ProfileResponse,
    ProfileUpdateRequest,
)
from .services.chatbot import chatbot_service

from pathlib import Path

from fastapi.staticfiles import StaticFiles


# Keep all onboarding and session state in memory for the current server process.
persona_repository = PersonaRepository()
user_profile_repository = UserProfileRepository()
avatar_repository = AvatarRepository()

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Initialize Gemini, database pools, etc.
    yield


app = FastAPI(
    title="PersonaBot API",
    lifespan=lifespan,
)


BASE_DIR = Path(__file__).resolve().parent.parent
MEDIA_DIR = BASE_DIR / "media"

MEDIA_DIR.mkdir(parents=True, exist_ok=True)

app.mount(
    "/media",
    StaticFiles(directory=MEDIA_DIR),
    name="media",
)


@app.exception_handler(PersonaValidationError)
async def persona_validation_error_handler(
    request,
    exc: PersonaValidationError,
):
    return JSONResponse(
        status_code=422,
        content={
            "detail": "Invalid persona configuration.",
            "errors": exc.errors,
        },
    )


@app.get("/persona/schema")
async def get_persona_schema():
    return {
        "title": "Set up your assistant",
        "introduction": (
            "We will ask four short questions. "
            "Your choices can be changed later."
        ),
        "fields": get_public_persona_schema(),
        "defaults": get_persona_defaults(),
    }


@app.get(
    "/users/me/persona",
    response_model=PersonaResponse | None,
)
async def get_my_persona(
    user_id: str = Depends(get_current_user_id),
):
    persona = await persona_repository.get_by_user(
        user_id
    )

    if persona is None:
        return None

    return PersonaResponse(
        id=persona["id"],
        version=persona["version"],
        values=persona["values"],
        onboarding_completed=persona[
            "onboarding_completed"
        ],
    )


@app.put(
    "/users/me/persona",
    response_model=PersonaResponse,
)
async def save_my_persona(
    request: PersonaUpdateRequest,
    user_id: str = Depends(get_current_user_id),
):
    validated_values = validate_persona_values(
        request.values
    )

    saved = await persona_repository.save_for_user(
        user_id=user_id,
        values=validated_values,
    )

    return PersonaResponse(
        id=saved["id"],
        version=saved["version"],
        values=saved["values"],
        onboarding_completed=saved[
            "onboarding_completed"
        ],
    )


@app.get("/user-profile/schema")
async def get_user_profile_schema():
    return {
        "title": "A little about you",
        "introduction": (
            "These short questions help your assistant "
            "provide more useful responses. "
            "You can skip optional questions."
        ),
        "fields": get_public_profile_schema(),
        "defaults": get_profile_defaults(),
    }


@app.get("/users/me/profile")
async def get_my_profile(
    user_id: str = Depends(get_current_user_id),
):
    return await user_profile_repository.get_by_user(
        user_id
    )


@app.put("/users/me/profile")
async def save_my_profile(
    request: ProfileUpdateRequest,
    user_id: str = Depends(get_current_user_id),
):
    validated = validate_user_profile(
        request.values
    )

    saved = await user_profile_repository.save_for_user(
        user_id=user_id,
        values=validated,
    )

    return ProfileResponse(
        id=saved["id"],
        version=saved["version"],
        values=saved["values"],
        onboarding_completed=saved[
            "onboarding_completed"
        ],
    )


@app.get("/avatars/catalog")
async def get_avatar_catalog():
    return {
        "title": "Choose your assistant’s picture",
        "instruction": (
            "Choose the picture you feel most comfortable with. "
            "You can change it later."
        ),
        "avatars": get_public_avatar_catalog(),
        "allow_no_avatar": True,
    }


from fastapi import Depends, HTTPException


@app.put(
    "/users/me/avatar/selection",
    response_model=UserAvatarResponse,
)
async def select_my_avatar(
    payload: Annotated[
        AvatarSelectionRequest,
        Body(),
    ],
    user_id: str = Depends(get_current_user_id),
):
    print("Received request:", payload.model_dump())

    catalog_avatar_id = payload.catalog_avatar_id

    if catalog_avatar_id is None:
        saved = await avatar_repository.save(
            user_id=user_id,
            source="none",
            portrait_asset_id=None,
            configuration={},
        )

        return UserAvatarResponse(
            id=saved["id"],
            source="none",
            version=saved["version"],
            portrait_url=None,
            thumbnail_url=None,
            alt_text=None,
            configuration={},
        )

    catalog_avatar = AVATAR_CATALOG_BY_ID.get(
        catalog_avatar_id
    )

    if catalog_avatar is None or not catalog_avatar.enabled:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "INVALID_AVATAR",
                "message": "Please choose an available avatar.",
            },
        )

    saved = await avatar_repository.save(
        user_id=user_id,
        source="catalog",
        portrait_asset_id=catalog_avatar.id,
        configuration={
            "catalog_avatar_id": catalog_avatar.id,
        },
    )

    return UserAvatarResponse(
        id=saved["id"],
        source="catalog",
        version=saved["version"],
        portrait_url=catalog_avatar.portrait_path,
        thumbnail_url=catalog_avatar.thumbnail_path,
        alt_text=catalog_avatar.alt_text,
        configuration=saved["configuration"],
    )


@app.get(
    "/users/me/avatar",
    response_model=UserAvatarResponse | None,
)
async def get_my_avatar(
    user_id: str = Depends(get_current_user_id),
):
    saved = await avatar_repository.get_by_user(user_id)

    if saved is None:
        return None

    return await resolve_user_avatar(saved)


@app.post("/chat", response_model=ChatResponse)
async def chat(
    request: ChatRequest,
    user_id: str = Depends(get_current_user_id),
):
    persona = await persona_repository.get_by_user(
        user_id
    )

    if persona is None:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "PERSONA_ONBOARDING_REQUIRED",
                "message": (
                    "Complete persona customization "
                    "before starting a conversation."
                ),
            },
        )

    if not persona["onboarding_completed"]:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "PERSONA_ONBOARDING_REQUIRED",
                "message": (
                    "Complete persona customization "
                    "before starting a conversation."
                ),
            },
        )

    profile = await user_profile_repository.get_by_user(
        user_id
    )

    result = await chatbot_service.respond(
        user_message=request.message,
        agent_persona_values=persona["values"],
        recent_history=request.recent_history,
        user_profile_values=(
            profile["values"]
            if profile is not None
            else get_profile_defaults()
        ),
    )

    return result


async def resolve_user_avatar(
    saved: dict,
) -> UserAvatarResponse:
    source = saved["source"]
    configuration = saved["configuration"]

    if source == "none":
        return UserAvatarResponse(
            id=saved["id"],
            source="none",
            version=saved["version"],
            configuration=configuration,
        )

    if source == "catalog":
        catalog_id = configuration["catalog_avatar_id"]
        avatar = AVATAR_CATALOG_BY_ID.get(catalog_id)

        if avatar is None:
            return UserAvatarResponse(
                id=saved["id"],
                source="none",
                version=saved["version"],
                configuration={},
            )

        return UserAvatarResponse(
            id=saved["id"],
            source="catalog",
            version=saved["version"],
            portrait_url=avatar.portrait_url,
            thumbnail_url=avatar.thumbnail_url,
            alt_text=avatar.alt_text,
            configuration=configuration,
        )

    if source in {"generated", "uploaded"}:
        asset = await media_repository.get(
            saved["portrait_asset_id"]
        )

        return UserAvatarResponse(
            id=saved["id"],
            source=source,
            version=saved["version"],
            portrait_url=asset["url"],
            thumbnail_url=asset["thumbnail_url"],
            alt_text=asset["alt_text"],
            configuration=configuration,
        )

    raise ValueError(f"Unknown avatar source: {source}")