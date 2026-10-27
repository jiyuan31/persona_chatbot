from .models import KnowledgeCitation, RetrievedKnowledgeChunk


class InvalidCitationError(ValueError):
    pass


def build_source_map(chunks: list[RetrievedKnowledgeChunk]) -> dict[str, RetrievedKnowledgeChunk]:
    return {f"S{index}": chunk for index, chunk in enumerate(chunks, start=1)}


def validate_and_resolve_citations(
    *,
    requested_source_ids: list[str],
    chunks: list[RetrievedKnowledgeChunk],
) -> list[KnowledgeCitation]:
    """One citation per document: a document is retrieved as several chunks
    (S1, S2, ...), and citing two of them is still one source to the user."""
    source_map = build_source_map(chunks)
    citations: list[KnowledgeCitation] = []
    seen: set[str] = set()
    seen_resources: set[str] = set()

    for source_id in requested_source_ids:
        if source_id in seen:
            continue

        chunk = source_map.get(source_id)
        if chunk is None:
            raise InvalidCitationError(f"Unknown citation: {source_id}")
        seen.add(source_id)
        if chunk.resource_id in seen_resources:
            continue
        seen_resources.add(chunk.resource_id)

        citations.append(
            KnowledgeCitation(
                source_id=source_id,
                title=chunk.title,
                publisher=chunk.publisher,
                url=chunk.source_url,
                reviewed_at=chunk.reviewed_at,
            )
        )

    return citations


def resolve_known_citations(
    *,
    requested_source_ids: list[str],
    chunks: list[RetrievedKnowledgeChunk],
) -> list[KnowledgeCitation]:
    """Resolve cited ids, silently dropping ids that match no source."""
    source_map = build_source_map(chunks)
    return validate_and_resolve_citations(
        requested_source_ids=[
            source_id
            for source_id in requested_source_ids
            if source_id in source_map
        ],
        chunks=chunks,
    )
