from typing import Any

from .definition import (
    PERSONA_FIELDS,
    PERSONA_FIELDS_BY_KEY,
    get_persona_defaults,
)


class PersonaValidationError(ValueError):
    """Raised when submitted persona values fail validation."""
    def __init__(self, errors: dict[str, str]):
        """Store the validation errors returned to the caller."""
        self.errors = errors
        super().__init__("Invalid persona configuration")


def validate_persona_values(
    submitted: dict[str, Any],
    *,
    reject_unknown_fields: bool = True,
) -> dict[str, Any]:
    """Validate persona field values and return normalized values for persistence."""
    errors: dict[str, str] = {}
    validated = get_persona_defaults()

    if reject_unknown_fields:
        unknown = (
            set(submitted)
            - set(PERSONA_FIELDS_BY_KEY)
        )

        for key in unknown:
            errors[key] = "Unknown persona field."

    for field in PERSONA_FIELDS:
        value = submitted.get(field.key, field.default)

        if field.field_type == "text":
            if not isinstance(value, str):
                errors[field.key] = "Please enter text."
                continue

            value = " ".join(value.split())

            if (
                field.min_length is not None
                and len(value) < field.min_length
            ):
                errors[field.key] = "Please enter a name."
                continue

            if (
                field.max_length is not None
                and len(value) > field.max_length
            ):
                errors[field.key] = (
                    f"Please use no more than "
                    f"{field.max_length} characters."
                )
                continue

        elif field.field_type in {"choice", "boolean"}:
            allowed_values = {
                option.value
                for option in field.options
            }

            if value not in allowed_values:
                errors[field.key] = (
                    "Please choose one of the available options."
                )
                continue

        validated[field.key] = value

    if errors:
        raise PersonaValidationError(errors)

    return validated