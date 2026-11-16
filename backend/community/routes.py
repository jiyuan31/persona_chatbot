import os
from typing import Any

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from ..database.session import get_db_session
from ..dependencies import get_current_user_id
from ..knowledge.browse import BrowseArticleList, list_articles
from ..user_profile.country import knowledge_locale_for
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


@router.get("/groups", response_model=CommunityGroupList)
async def list_groups(
    request: Request,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> CommunityGroupList:
    """Reviewed groups for the user's country. Nothing about the user is
    recorded: the list is the same for everyone in that country."""
    profile = await request.app.state.user_profile_repository.get_by_user(user_id)
    locale = groups_locale(profile["values"] if profile is not None else None)
    async with session.begin():
        groups = await repository.list_shown(session=session, locale=locale)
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
