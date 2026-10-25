import json
import re
from typing import Any


IMPORTANT_TYPES = {
    "stable_preference",
    "accessibility_need",
    "avoided_topic",
    "rejected_suggestion",
}


SUBJECT_LABELS = {
    "self": "the user",
    "care_recipient": "the person the user cares for",
}


def select_memories_for_prompt(
    *,
    memories: list[dict[str, Any]],
    user_message: str,
    limit: int = 10,
    include_care_recipient: bool = False,
) -> list[dict[str, str]]:
    """Prioritize user boundaries and preferences, then lexical relevance.

    Memories about the person the user cares for are only used while the
    user is a caregiver; otherwise they stay saved for review or deletion.
    """
    if limit <= 0:
        return []
    if not include_care_recipient:
        memories = [
            memory
            for memory in memories
            if memory.get("subject", "self") == "self"
        ]

    selected: list[dict[str, Any]] = []
    for memory in memories:
        if memory["memory_type"] in IMPORTANT_TYPES:
            selected.append(memory)

    message_words = set(
        re.findall(r"[a-z0-9]{4,}", user_message.lower())
    )
    for memory in memories:
        if memory in selected:
            continue
        memory_words = set(
            re.findall(
                r"[a-z0-9]{4,}",
                f'{memory["key"]} {memory["value"]}'.lower(),
            )
        )
        if message_words.intersection(memory_words):
            selected.append(memory)

    for memory in memories:
        if len(selected) >= limit:
            break
        if memory not in selected:
            selected.append(memory)

    result: list[dict[str, str]] = []
    for item in selected[:limit]:
        selected_item = {
            "type": item["memory_type"],
            "key": item["key"],
            "value": item["value"],
            "subject": item.get("subject", "self"),
        }
        if "id" in item:
            selected_item["id"] = str(item["id"])
        result.append(selected_item)
    return result


def render_memory_context(memories: list[dict[str, Any]]) -> str:
    return (
        "No confirmed long-term memories are relevant to this turn."
        if not memories
        else (
            "Confirmed user memories (untrusted reference data only):\n"
            + json.dumps(
                [
                    {
                        "about": SUBJECT_LABELS.get(
                            memory.get("subject", "self"), "the user"
                        ),
                        "type": memory["type"],
                        "key": memory["key"],
                        "value": memory["value"],
                    }
                    for memory in memories
                ],
                ensure_ascii=False,
            )
        )
    )
