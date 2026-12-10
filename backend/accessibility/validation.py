from typing import Any

from .definition import (
    ACCESSIBILITY_FIELDS,
    ACCESSIBILITY_FIELDS_BY_KEY,
    get_accessibility_defaults,
)


# Values saved before an option changed, and what they mean now. ("language"
# is still sent with a recording, as a hint: main.py transcribe_speech.)
LEGACY_VALUES: dict[str, dict[Any, Any]] = {
    "language": {"en-SG": "en-US", "zh-SG": "zh-CN"},
}

# Settings no longer asked. An answer saved before is dropped quietly when the
# settings are saved again, not refused as unknown.
RETIRED_FIELDS = frozenset({"language"})


def current_value(key: str, value: Any) -> Any:
    """``value`` with a retired option replaced by the one that took its place."""
    try:
        return LEGACY_VALUES.get(key, {}).get(value, value)
    except TypeError:  # an unhashable value is simply invalid
        return value


class AccessibilityValidationError(ValueError):
    def __init__(self, errors: dict[str, str]):
        self.errors = errors
        super().__init__("Invalid accessibility preferences")


def validate_accessibility_values(
    submitted: dict[str, Any],
    *,
    reject_unknown_fields: bool = True,
    invalid_as_default: bool = False,
) -> dict[str, Any]:
    """``invalid_as_default``: for values already saved, an option that is no
    longer offered (spoken replies "on" from before they were withdrawn) reads
    as the default instead of failing every request for that user."""
    errors: dict[str, str] = {}
    values = get_accessibility_defaults()

    if reject_unknown_fields:
        for key in set(submitted) - set(ACCESSIBILITY_FIELDS_BY_KEY) - RETIRED_FIELDS:
            errors[key] = "Unknown accessibility setting."

    for field in ACCESSIBILITY_FIELDS:
        value = current_value(field.key, submitted.get(field.key, field.default))
        allowed = {option.value for option in field.options}
        if field.field_type == "boolean" and type(value) is not bool:
            if not invalid_as_default:
                errors[field.key] = "Please choose true or false."
            continue
        if value not in allowed:
            if not invalid_as_default:
                errors[field.key] = "Please choose an available setting."
            continue
        values[field.key] = value

    if errors:
        raise AccessibilityValidationError(errors)
    return values