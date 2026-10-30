"""What the profile's ``country`` answer changes: which approved health
sources are searched, and which emergency numbers safety replies give.

"Another country" and "Prefer not to say" use the deployment defaults
(``KNOWLEDGE_LOCALE`` and ``DEPLOYMENT_REGION``).
"""

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class CountrySettings:
    knowledge_locale: str
    safety_region: str


# Only the United States for now. Singapore's settings (knowledge_locale
# "en-SG", safety_region "SG") come back here if its option returns.
COUNTRY_SETTINGS: dict[str, CountrySettings] = {
    "united_states": CountrySettings(knowledge_locale="en-US", safety_region="US"),
}


def country_settings(
    profile_values: dict[str, Any] | None,
) -> CountrySettings | None:
    """The settings for the user's country, or None to use the defaults."""
    if not profile_values:
        return None
    return COUNTRY_SETTINGS.get(profile_values.get("country"))


def knowledge_locale_for(
    profile_values: dict[str, Any] | None,
    default: str,
) -> str:
    settings = country_settings(profile_values)
    return settings.knowledge_locale if settings is not None else default


def safety_region_for(
    profile_values: dict[str, Any] | None,
    default: str,
) -> str:
    settings = country_settings(profile_values)
    return settings.safety_region if settings is not None else default
