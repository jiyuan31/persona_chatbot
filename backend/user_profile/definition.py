from dataclasses import asdict, dataclass
from typing import Any, Literal

from .places import COUNTRIES, US_STATE_NAMES, plain_text


FieldType = Literal[
    "text",
    "single_choice",
    "multiple_choice",
]


@dataclass(frozen=True)
class ProfileOption:
    """A single selectable option for a profile question."""
    value: str
    label: str
    prompt_value: str | None = None
    # Shown under the answer (not sent to the assistant), e.g. what an answer
    # turns on.
    description: str | None = None


@dataclass(frozen=True)
class ProfileField:
    """A user profile field definition used during onboarding and answer rendering."""
    key: str
    field_type: FieldType
    default: Any

    question: str
    instruction: str
    prompt_label: str

    required: bool = False
    sensitive: bool = False
    include_in_onboarding: bool = True
    include_in_prompt: bool = True

    options: tuple[ProfileOption, ...] = ()
    max_length: int | None = None
    maximum_selections: int | None = None
    # A single choice with many options, shown as a drop-down list rather
    # than radio buttons (the frontend lets the user type to jump).
    long_list: bool = False

    # Only ask this field when another field has one of these values,
    # e.g. ("caregiver_role", ("caregiver", "both")).
    show_if: tuple[str, tuple[str, ...]] | None = None

    def is_shown(self, values: dict[str, Any]) -> bool:
        """Return whether this field applies given the other profile values."""
        if self.show_if is None:
            return True
        controlling_key, allowed_values = self.show_if
        return values.get(controlling_key) in allowed_values

    def public_definition(self) -> dict[str, Any]:
        """Serialize a profile field or option for the frontend schema."""
        result = asdict(self)

        result["options"] = [
            asdict(option)
            for option in self.options
        ]
        result["show_if"] = (
            {
                "field": self.show_if[0],
                "values": list(self.show_if[1]),
            }
            if self.show_if is not None
            else None
        )

        # Do not expose backend-only metadata if unnecessary.
        result.pop("prompt_label", None)
        result.pop("include_in_prompt", None)

        return result


USER_PROFILE_FIELDS: tuple[ProfileField, ...] = (
    ProfileField(
        key="preferred_name",
        field_type="text",
        default="",
        question="What should your assistant call you?",
        instruction=(
            "You can enter your first name, a nickname, "
            "or leave this blank."
        ),
        prompt_label="Preferred form of address",
        max_length=40,
    ),
    ProfileField(
        key="language",
        field_type="single_choice",
        default="english",
        question="Which language would you prefer?",
        instruction="Choose the language that is easiest for you.",
        prompt_label="Preferred language",
        required=True,
        # The reply follows this choice, not the language a message is
        # typed in: someone who reads Chinese best may still find typing
        # English easier. Safety messages follow it too
        # (safety/responses.py). Asking to switch still works.
        options=(
            ProfileOption(
                value="english",
                label="English",
                prompt_value=(
                    "Respond in clear English, even when the user writes in "
                    "another language, unless they ask you to switch."
                ),
            ),
            ProfileOption(
                value="mandarin",
                # English first for whoever sets it up (the app is in English);
                # the characters so a Chinese reader spots it at a glance.
                label="Chinese (中文)",
                prompt_value=(
                    "Respond in Mandarin Chinese (simplified characters), even "
                    "when the user writes in English, unless they ask you to switch."
                ),
            ),
        ),
    ),
    ProfileField(
        key="interests",
        field_type="multiple_choice",
        include_in_onboarding=False,
        default=[],
        question="What do you enjoy?",
        instruction=(
            "Choose any that you like. "
            "You may also skip this question."
        ),
        prompt_label="Interests",
        maximum_selections=5,
        options=(
            ProfileOption("walking", "Walking"),
            ProfileOption("cooking", "Cooking"),
            ProfileOption("gardening", "Gardening"),
            ProfileOption("music", "Music"),
            ProfileOption("television", "Television"),
            ProfileOption("arts_and_crafts", "Arts and crafts"),
        ),
    ),
    ProfileField(
        key="support_goal",
        field_type="multiple_choice",
        default=["general_conversation"],
        question="What would you mainly like help with?",
        instruction="Choose any options that would be useful to you.",
        prompt_label="Primary support goal",
        # With only the label, "Staying active" and "Healthy eating" got
        # nearly the same suggestions; these say what each goal changes.
        options=(
            ProfileOption(
                "general_conversation",
                "General conversation",
                "General conversation: mostly friendly chat, with no area to "
                "steer suggestions toward.",
            ),
            ProfileOption(
                "stay_active",
                "Staying active",
                "Staying active: when suggesting things, lean toward gentle "
                "movement and physical activity that fit the user's day.",
            ),
            ProfileOption(
                "healthy_eating",
                "Healthy eating",
                "Healthy eating: when suggesting things, lean toward meals, "
                "snacks, drinking enough water, and simple healthy eating habits.",
            ),
            ProfileOption(
                "daily_routine",
                "Daily routines",
                "Daily routines: when suggesting things, lean toward a steady "
                "daily rhythm, such as regular times for meals, sleep, activity and rest.",
            ),
        ),
    ),
    ProfileField(
        key="caregiver_role",
        field_type="single_choice",
        default="self",
        question="Who are you looking for support for?",
        instruction=(
            "This helps your assistant understand who you are "
            "talking about."
        ),
        prompt_label="Who the support is for",
        # Two answers. "Someone I care for" and "Both" were merged: the app
        # treated them alike, and caregivers get support for themselves too
        # (check-ins ask how they are). A saved "both" reads as "caregiver"
        # (RETIRED_CHOICES); the "both" in show_if and elsewhere stays only
        # for such old answers.
        options=(
            ProfileOption(
                "self",
                "Just me",
                "The user is looking for support for themself.",
            ),
            ProfileOption(
                "caregiver",
                "Me and someone I care for",
                (
                    "The user is a caregiver, looking for support with "
                    "caring for someone and possibly for themself too."
                ),
                # What caregiver mode adds that can be seen: support groups
                # and boards, caregiver ones included, are there for everyone.
                description=(
                    "Adds “Help caring for someone”, the assistant "
                    "sometimes asking how you are doing, and caregiving guides "
                    "on Support."
                ),
            ),
        ),
    ),
    ProfileField(
        key="care_recipient_relationship",
        field_type="single_choice",
        default="prefer_not_to_say",
        question="Who do you care for?",
        instruction="Choose the closest answer.",
        prompt_label="Person the user cares for",
        sensitive=True,
        show_if=("caregiver_role", ("caregiver", "both")),
        options=(
            ProfileOption("parent", "A parent"),
            ProfileOption("spouse_or_partner", "My spouse or partner"),
            ProfileOption("child", "My child"),
            ProfileOption("other_relative", "Another relative"),
            ProfileOption("friend_or_neighbor", "A friend or neighbor"),
            ProfileOption(
                "prefer_not_to_say",
                "Prefer not to say",
                "",
            ),
        ),
    ),
    ProfileField(
        key="care_recipient_conditions",
        field_type="multiple_choice",
        default=[],
        question="What do they need help with?",
        instruction=(
            "Choose any that apply, or skip this question. "
            "Please do not add names or medical details."
        ),
        prompt_label="Care recipient's needs (as described by the user)",
        sensitive=True,
        show_if=("caregiver_role", ("caregiver", "both")),
        options=(
            ProfileOption("dementia_or_memory", "Dementia or memory problems"),
            ProfileOption("mobility", "Moving around or falls"),
            ProfileOption("chronic_illness", "A long-term illness"),
            ProfileOption("recovery", "Recovering from illness or surgery"),
            ProfileOption("daily_tasks", "Everyday tasks"),
            ProfileOption("other", "Something else"),
        ),
    ),
    ProfileField(
        key="care_recipient_living",
        field_type="single_choice",
        default="prefer_not_to_say",
        question="Where do they live?",
        instruction="Choose the closest answer.",
        prompt_label="Where the care recipient lives",
        sensitive=True,
        show_if=("caregiver_role", ("caregiver", "both")),
        options=(
            ProfileOption("with_user", "With me"),
            ProfileOption("separately", "In their own home"),
            ProfileOption("care_facility", "In a care home or facility"),
            ProfileOption(
                "prefer_not_to_say",
                "Prefer not to say",
                "",
            ),
        ),
    ),
    ProfileField(
        key="country",
        field_type="single_choice",
        default="prefer_not_to_say",
        question="Which country do you live in?",
        instruction=(
            "Used to choose health information and support "
            "services for your country."
        ),
        prompt_label="Country",
        # The app focuses on the United States for now. Singapore had its own
        # option (and draft health sources and support numbers, still in
        # resources/ and safety/resources.py); it is now one of the other
        # countries, with the default sources and emergency wording.
        options=(
            ProfileOption("united_states", "United States"),
            # Left out of the prompt; the typed country_other is used instead.
            ProfileOption("other", "Another country", ""),
            ProfileOption(
                "prefer_not_to_say",
                "Prefer not to say",
                "",
            ),
        ),
    ),
    ProfileField(
        key="country_other",
        field_type="single_choice",
        default="",
        question="Which country?",
        instruction="Choose your country from the list. You can type its first letters to jump to it.",
        prompt_label="Country",
        show_if=("country", ("other",)),
        # A list, not free text: a typed name could be misspelled.
        options=tuple(
            ProfileOption(code, name)
            for code, name, _aliases in sorted(COUNTRIES, key=lambda country: plain_text(country[1]))
            if code != "us"
        ),
        long_list=True,
    ),
    ProfileField(
        key="us_state",
        field_type="single_choice",
        default="",
        question="Which state do you live in?",
        instruction=(
            "Optional. With your city, it tells apart places with the same "
            "name in different states, such as Bethlehem in Pennsylvania "
            "and in Georgia."
        ),
        prompt_label="State",
        show_if=("country", ("united_states",)),
        # A list, not free text, so "PA", "Penn." and "Pensylvania" all
        # become one state. Never sent to a lookup service.
        options=tuple(ProfileOption(code, name) for code, name in US_STATE_NAMES),
        long_list=True,
        sensitive=True,
    ),
    ProfileField(
        key="location",
        field_type="text",
        default="",
        question="Which city or area do you live in?",
        instruction=(
            "Optional. Enter a city or region only, not your "
            "street address. Used to find support services near "
            "you and to tell you the weather."
        ),
        prompt_label="City or region",
        # Asked once the country is known, like the state: a city alone was
        # read worldwide ("Bethlehem" became Bethlehem, South Africa, for the
        # weather), and someone who prefers not to say their country is not
        # asked for their city.
        show_if=("country", ("united_states", "other")),
        sensitive=True,
        max_length=60,
    ),
)


USER_PROFILE_FIELDS_BY_KEY = {
    field.key: field
    for field in USER_PROFILE_FIELDS
}


# Answers no longer offered, and the answer each now means, per field.
RETIRED_CHOICES: dict[str, dict[str, str]] = {
    "caregiver_role": {"both": "caregiver"},
}


def upgrade_retired_choices(values: dict[str, Any]) -> dict[str, Any]:
    """Return ``values`` with any retired answer replaced by its successor."""
    upgraded = dict(values)
    for key, replacements in RETIRED_CHOICES.items():
        if upgraded.get(key) in replacements:
            upgraded[key] = replacements[upgraded[key]]
    return upgraded


def get_profile_defaults() -> dict[str, Any]:
    """Return the default values for each user profile field."""
    return {
        field.key: field.default
        for field in USER_PROFILE_FIELDS
    }


def get_public_profile_schema() -> list[dict[str, Any]]:
    """Return the public user profile schema for the onboarding UI."""
    return [
        field.public_definition()
        for field in USER_PROFILE_FIELDS
        if field.include_in_onboarding
    ]