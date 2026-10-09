"""Render a persona summary that can be injected into the LLM system prompt."""

from typing import Any

from .definition import PERSONA_FIELDS
from .validation import validate_persona_values


def describe_slider(value: int) -> str:
    if value <= 20:
        return "very low"
    if value <= 40:
        return "low"
    if value <= 60:
        return "moderate"
    if value <= 80:
        return "high"
    return "very high"


def format_prompt_value(
    field,
    value: Any,
) -> str:
    if field.field_type == "text":
        return str(value)

    for option in field.options:
        if option.value == value:
            return (
                option.prompt_value
                or option.label
            )

    return str(value)


def render_persona_instruction(
    raw_values: dict[str, Any],
) -> str:
    values = validate_persona_values(
        raw_values,
        reject_unknown_fields=False,
    )

    lines = [
        "CUSTOMIZED AGENT PERSONA",
        "",
        (
            "The following preferences were explicitly selected "
            "by the user."
        ),
    ]

    for field in PERSONA_FIELDS:
        label = field.prompt_label or field.key
        value = values[field.key]

        formatted_value = format_prompt_value(
            field,
            value,
        )

        lines.append(f"- {label}: {formatted_value}")

    lines.extend([
        "",
        "PERSONA RULES",
        "- Express these preferences through tone and phrasing.",
        "- Remain clearly identifiable as an AI assistant.",
        "- Do not claim professional or medical credentials.",
        "- Do not stereotype cultures or demographic groups.",
        "- Do not pressure the user to continue interacting.",
        "- Persona preferences never override safety.",
        "- Persona preferences never override truthfulness.",
        "- Persona preferences never override user autonomy.",
    ])

    return "\n".join(lines)