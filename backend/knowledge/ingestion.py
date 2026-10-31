import json
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import KnowledgeChunk, KnowledgeResource
from .models import KnowledgeResourceInput
from .text_processing import split_section


async def ingest_resource(
    *,
    session: AsyncSession,
    resource_input: KnowledgeResourceInput,
) -> KnowledgeResource:
    statement = select(KnowledgeResource).where(
        KnowledgeResource.external_id == resource_input.external_id
    )
    result = await session.execute(statement)
    resource = result.scalar_one_or_none()

    if resource is None:
        resource = KnowledgeResource(
            external_id=resource_input.external_id,
            title=resource_input.title,
            publisher=resource_input.publisher,
            source_url=str(resource_input.source_url),
            topic=resource_input.topic,
            locale=resource_input.locale,
            audience=resource_input.audience,
            status=resource_input.status,
            version=resource_input.version,
            published_date=resource_input.published_date,
            reviewed_at=resource_input.reviewed_at,
            review_due_at=resource_input.review_due_at,
            reviewed_by=resource_input.reviewed_by,
            license_notes=resource_input.license_notes,
            resource_metadata=resource_input.metadata,
        )
        session.add(resource)
        await session.flush()
    else:
        resource.title = resource_input.title
        resource.publisher = resource_input.publisher
        resource.source_url = str(resource_input.source_url)
        resource.topic = resource_input.topic
        resource.locale = resource_input.locale
        resource.audience = resource_input.audience
        resource.status = resource_input.status
        resource.version = resource_input.version
        resource.published_date = resource_input.published_date
        resource.reviewed_at = resource_input.reviewed_at
        resource.review_due_at = resource_input.review_due_at
        resource.reviewed_by = resource_input.reviewed_by
        resource.license_notes = resource_input.license_notes
        resource.resource_metadata = resource_input.metadata
        await session.execute(
            delete(KnowledgeChunk).where(KnowledgeChunk.resource_id == resource.id)
        )
        await session.flush()

    chunk_index = 0
    for section in resource_input.sections:
        chunks = split_section(heading=section.heading, content=section.content)
        for chunk in chunks:
            session.add(
                KnowledgeChunk(
                    resource_id=resource.id,
                    chunk_index=chunk_index,
                    heading=chunk.heading,
                    content=chunk.content,
                    chunk_metadata={},
                )
            )
            chunk_index += 1

    await session.flush()
    return resource


# Reviewer data kept next to the resources; not a knowledge resource itself.
PUBLISHERS_FILE_NAME = "publishers.json"


def resource_files(resource_directory: Path) -> list[Path]:
    """List knowledge resources, excluding publisher metadata and group records."""
    if resource_directory.name == "groups":
        return []

    return sorted(
        path
        for path in resource_directory.rglob("*.json")
        if path.name != PUBLISHERS_FILE_NAME
        and "groups" not in path.relative_to(resource_directory).parts[:-1]
    )


async def ingest_directory(resource_directory: Path):
    from ..database.session import async_session_factory

    async with async_session_factory() as session:
        async with session.begin():
            for file_path in resource_files(resource_directory):
                raw = json.loads(file_path.read_text(encoding="utf-8"))
                resource_input = KnowledgeResourceInput.model_validate(raw)
                await ingest_resource(session=session, resource_input=resource_input)


if __name__ == "__main__":
    import asyncio

    async def main() -> None:
        import sys

        if len(sys.argv) < 2:
            print("Usage: python -m backend.knowledge.ingestion <resources_dir>")
            raise SystemExit(1)
        await ingest_directory(Path(sys.argv[1]))

    asyncio.run(main())
