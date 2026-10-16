from dataclasses import asdict, dataclass
from typing import Any, Literal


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

    def public_definition(self) -> dict[str, Any]:
        """Serialize a profile field or option for the frontend schema."""
        result = asdict(self)

        result["options"] = [
            asdict(option)
            for option in self.options
        ]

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
        options=(
            ProfileOption(
                value="english",
                label="English",
                prompt_value="Respond in clear English.",
            ),
            ProfileOption(
                value="mandarin",
                label="中文",
                prompt_value="Respond in Mandarin Chinese.",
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
        options=(
            ProfileOption(
                "general_conversation",
                "General conversation",
            ),
            ProfileOption(
                "stay_active",
                "Staying active",
            ),
            ProfileOption(
                "healthy_eating",
                "Healthy eating",
            ),
            ProfileOption(
                "daily_routine",
                "Daily routines",
            ),
        ),
    ),
    # ProfileField(
    #     key="interaction_preference",
    #     field_type="single_choice",
    #     default="ask_before_suggestions",
    #     question="How should your assistant offer suggestions?",
    #     instruction="You can change this later.",
    #     prompt_label="Suggestion preference",
    #     options=(
    #         ProfileOption(
    #             "ask_before_suggestions",
    #             "Ask me first",
    #             "Ask permission before offering ordinary suggestions.",
    #         ),
    #         ProfileOption(
    #             "gentle_suggestions",
    #             "Offer gentle suggestions",
    #             "Offer optional suggestions without pressure.",
    #         ),
    #     ),
    # ),
)


USER_PROFILE_FIELDS_BY_KEY = {
    field.key: field
    for field in USER_PROFILE_FIELDS
}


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