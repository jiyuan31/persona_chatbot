from typing import Any

from .definition import (
    USER_PROFILE_FIELDS,
    USER_PROFILE_FIELDS_BY_KEY,
    get_profile_defaults,
    upgrade_retired_choices,
)
from .places import country_code_for


class UserProfileValidationError(ValueError):
    """Raised when invalid profile values are submitted."""
    def __init__(self, errors: dict[str, str]):
        """Store the validation errors reported to the API caller."""
        self.errors = errors
        super().__init__("Invalid user profile")


def validate_user_profile(
    submitted: dict[str, Any],
    *,
    reject_unknown_fields: bool = True,
) -> dict[str, Any]:
    """Validate profile values and normalize them before saving."""
    errors: dict[str, str] = {}
    validated = get_profile_defaults()
    # An answer no longer offered (a page opened before the change) is saved
    # as the one that replaced it.
    submitted = upgrade_retired_choices(submitted)

    if reject_unknown_fields:
        unknown = (
            set(submitted)
            - set(USER_PROFILE_FIELDS_BY_KEY)
        )

        for key in unknown:
            errors[key] = "Unknown profile field."

    for field in USER_PROFILE_FIELDS:
        # A field that does not apply (for example, care-recipient
        # questions for someone who is not a caregiver) is reset to its
        # default so stale answers are not kept.
        if not field.is_shown(validated):
            continue

        value = submitted.get(field.key, field.default)

        if field.field_type == "text":
            if not isinstance(value, str):
                errors[field.key] = "Please enter text."
                continue

            value = " ".join(value.split())

            if (
                field.max_length is not None
                and len(value) > field.max_length
            ):
                errors[field.key] = (
                    f"Please use no more than "
                    f"{field.max_length} characters."
                )
                continue

        elif field.field_type == "single_choice":
            allowed = {
                option.value
                for option in field.options
            }

            if field.key == "country_other":
                # Was free text: a saved "Malaysia" becomes "my".
                value = country_code_for(value) or value

            if value == field.default and not field.required:
                # An optional question left unanswered.
                validated[field.key] = value
                continue

            if value not in allowed:
                errors[field.key] = (
                    "Please choose one of the options."
                )
                continue

        elif field.field_type == "multiple_choice":
            if not isinstance(value, list):
                errors[field.key] = (
                    "Please provide a list of choices."
                )
                continue

            allowed = {
                option.value
                for option in field.options
            }

            if any(item not in allowed for item in value):
                errors[field.key] = (
                    "One or more choices are invalid."
                )
                continue

            if (
                field.maximum_selections is not None
                and len(value) > field.maximum_selections
            ):
                errors[field.key] = (
                    f"Please choose no more than "
                    f"{field.maximum_selections} options."
                )
                continue

            # Remove duplicates while preserving order.
            value = list(dict.fromkeys(value))

        if field.required and value in ("", None, []):
            errors[field.key] = "Please answer this question."
            continue

        validated[field.key] = value

    if errors:
        raise UserProfileValidationError(errors)

    return validated