import os
from typing import Any

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from ..database.session import get_db_session
from ..dependencies import get_current_user_id
from ..knowledge.browse import BrowseArticleList, list_articles
from ..user_profile.country import knowledge_locale_for
from ..user_profile.places import US_STATE_NAMES, plain_text
from .local import US_STATES
from .models import CommunityGroupList
from .repository import CommunityGroupRepository

router = APIRouter(prefix="/community", tags=["community"])
repository = CommunityGroupRepository()


def groups_locale(profile_values: dict[str, Any] | None) -> str:
    """The same country choice as approved health sources."""
    return knowledge_locale_for(
        profile_values,
        os.getenv("KNOWLEDGE_LOCALE", os.getenv("ACTIVITY_LOCALE", "en-US")),
    )


def profile_location(profile_values: dict[str, Any] | None) -> str:
    """The city or region in the user's profile, with the state they chose
    from the list when they live in the United States ("Bethlehem,
    Pennsylvania"), or "". The state alone still finds state-wide groups.
    A state typed into the city box is left as it is."""
    values = profile_values or {}
    value = values.get("location")
    location = value.strip() if isinstance(value, str) else ""
    state = values.get("us_state") if values.get("country") == "united_states" else None
    name = dict(US_STATE_NAMES).get(state) if isinstance(state, str) else None
    if not name:
        return location
    text = plain_text(location)
    if any(f" {word} " in f" {text} " for code, full in US_STATES.items() for word in (code, full)):
        return location
    return f"{location}, {name}" if location else name


@router.get("/groups", response_model=CommunityGroupList)
async def list_groups(
    request: Request,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> CommunityGroupList:
    """Reviewed groups for the user's country, plus local groups for the
    city or region in their profile. Nothing about the user is recorded or
    sent anywhere: the place is matched here (backend/community/local.py)."""
    profile = await request.app.state.user_profile_repository.get_by_user(user_id)
    values = profile["values"] if profile is not None else None
    locale = groups_locale(values)
    async with session.begin():
        groups = await repository.list_shown(
            session=session, locale=locale, location=profile_location(values)
        )
    return CommunityGroupList(locale=locale, groups=groups)


@router.get("/articles", response_model=BrowseArticleList)
async def list_browse_articles(
    request: Request,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> BrowseArticleList:
    """Approved caregiving articles for *Support and resources*, the same for
    everyone in a country. Nothing about the user is recorded."""
    profile = await request.app.state.user_profile_repository.get_by_user(user_id)
    locale = groups_locale(profile["values"] if profile is not None else None)
    async with session.begin():
        articles = await list_articles(session=session, locale=locale)
    return BrowseArticleList(locale=locale, articles=articles)
