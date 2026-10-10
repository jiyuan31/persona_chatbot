from dataclasses import dataclass


@dataclass(frozen=True)
class TextChunk:
    heading: str | None
    content: str


def split_section(
    *,
    heading: str | None,
    content: str,
    maximum_characters: int = 1800,
) -> list[TextChunk]:
    paragraphs = [
        paragraph.strip()
        for paragraph in content.split("\n\n")
        if paragraph.strip()
    ]

    chunks: list[TextChunk] = []
    current: list[str] = []
    current_length = 0

    for paragraph in paragraphs:
        paragraph_length = len(paragraph)

        if current and current_length + paragraph_length > maximum_characters:
            chunks.append(
                TextChunk(
                    heading=heading,
                    content="\n\n".join(current),
                )
            )
            current = []
            current_length = 0

        current.append(paragraph)
        current_length += paragraph_length

    if current:
        chunks.append(
            TextChunk(
                heading=heading,
                content="\n\n".join(current),
            )
        )

    return chunks
