from datetime import UTC, datetime

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import CommunityGroup
from .local import area_rank, is_local, serves_location
from .models import CommunityGroupInput, CommunityGroupOut, group_section


def _shown(locale: str, now: datetime):
    """Approved, in the user's locale and not past its review date."""
    return (
        CommunityGroup.status == "approved",
        CommunityGroup.locale == locale,
        or_(
            CommunityGroup.review_due_at.is_(None),
            CommunityGroup.review_due_at > now,
        ),
    )


class CommunityGroupRepository:
    async def list_shown(
        self,
        *,
        session: AsyncSession,
        locale: str,
        now: datetime | None = None,
        location: str | None = None,
    ) -> list[CommunityGroupOut]:
        """Country-wide groups, plus local groups that serve ``location``
        (the city or region in the user's profile). Local ones come first,
        smallest area first (town, county, region, state), then by name."""
        result = await session.execute(
            select(CommunityGroup)
            .where(*_shown(locale, now or datetime.now(UTC)))
            .order_by(CommunityGroup.name)
        )
        shown = [
            (area_rank(group.group_metadata), CommunityGroupOut(
                id=group.external_id,
                name=group.name,
                organization=group.organization,
                description=group.description,
                formats=list(group.formats or []),
                topics=list(group.topics or []),
                cost=group.cost,
                how_to_join=group.how_to_join,
                phone=group.phone,
                website=group.website,
                area=group.area,
                hours=group.hours,
                eligibility=group.eligibility,
                reviewed_at=group.reviewed_at,
                section=group_section(list(group.formats or []), group.group_metadata),
                local=is_local(group.group_metadata),
            ))
            for group in result.scalars()
            if serves_location(group.group_metadata, location)
        ]
        # Stable sort: still by name within each area size.
        return [item for _rank, item in sorted(shown, key=lambda pair: pair[0])]

    async def local_metadata(
        self,
        *,
        session: AsyncSession,
        locale: str,
        now: datetime | None = None,
    ) -> list[dict]:
        """The metadata of the local groups shown in ``locale`` (their places, for "Did you mean…?")."""
        result = await session.execute(
            select(CommunityGroup.group_metadata).where(*_shown(locale, now or datetime.now(UTC)))
        )
        return [metadata for metadata in result.scalars() if is_local(metadata)]

    async def any_shown(
        self,
        *,
        session: AsyncSession,
        locale: str,
        now: datetime | None = None,
        location: str | None = None,
    ) -> bool:
        result = await session.execute(
            select(CommunityGroup.group_metadata)
            .where(*_shown(locale, now or datetime.now(UTC)))
        )
        return any(
            serves_location(metadata, location) for metadata in result.scalars()
        )

    async def retire_missing(
        self,
        *,
        session: AsyncSession,
        keep_external_ids: set[str],
    ) -> list[str]:
        """Retire (hide) every group not in ``keep_external_ids``; return their names.

        Retired, not deleted, so there is still a record of what was shown.
        """
        result = await session.execute(
            select(CommunityGroup).where(
                CommunityGroup.external_id.not_in(keep_external_ids),
                CommunityGroup.status != "retired",
            )
        )
        retired = []
        for group in result.scalars():
            group.status = "retired"
            retired.append(group.name)
        await session.flush()
        return sorted(retired)

    async def upsert(
        self,
        *,
        session: AsyncSession,
        group_input: CommunityGroupInput,
    ) -> CommunityGroup:
        group = await session.scalar(
            select(CommunityGroup).where(
                CommunityGroup.external_id == group_input.external_id
            )
        )
        if group is None:
            group = CommunityGroup(external_id=group_input.external_id)
            session.add(group)
        values = group_input.model_dump(
            mode="json", exclude={"external_id", "metadata"}
        )
        # Datetimes stay datetimes for the DateTime columns.
        values["reviewed_at"] = group_input.reviewed_at
        values["review_due_at"] = group_input.review_due_at
        for key, value in values.items():
            setattr(group, key, value)
        group.group_metadata = group_input.metadata
        await session.flush()
        return group
