from typing import Any

from .definition import PERSONA_FIELDS
from .validation import validate_persona_values


def describe_slider(value: int) -> str:
    """Convert a slider value into a prompt-friendly label."""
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
    """Format a persona value for use in the prompt text."""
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
    """Render the current persona as a prompt-ready instruction block."""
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

    if values["response_length"] == "short":
        lines.append("- Keep replies to 50 words or fewer.")
    elif values["response_length"] == "balanced":
        lines.append("- Keep replies to 100 words or fewer.")
    elif values["response_length"] == "detailed":
        lines.append("- Keep replies to 200 words or fewer.")

    if values["ask_before_advice"]:
        lines.append(
            "- Ask permission only before unsolicited optional advice "
            "or suggestions. A direct question or request for advice is "
            "already permission: answer it clearly before any follow-up "
            "question, and never ask whether the user wants an answer."
        )

    lines.extend([
        "",
        "PERSONA RULES",
        "- Express these preferences through tone and phrasing.",
        "- Answer direct questions and requests before asking follow-up questions.",
        "- Be honest that you are an AI assistant, but do not reintroduce yourself or repeat that you are an AI in every reply.",
        "- Do not claim professional or medical credentials.",
        "- Do not stereotype cultures or demographic groups.",
        "- Do not pressure the user to continue interacting.",
        "- Persona preferences never override safety.",
        "- Persona preferences never override truthfulness.",
        "- Persona preferences never override user autonomy.",
    ])

    return "\n".join(lines)