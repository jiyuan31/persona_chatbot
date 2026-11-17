import pytest

from backend.user_profile.definition import (
    get_profile_defaults,
    get_public_profile_schema,
    upgrade_retired_choices,
)
from backend.user_profile.renderer import render_user_profile
from backend.user_profile.validation import (
    UserProfileValidationError,
    validate_user_profile,
)


CAREGIVER_ANSWERS = {
    "caregiver_role": "caregiver",
    "care_recipient_relationship": "parent",
    "care_recipient_conditions": ["dementia_or_memory", "mobility"],
    "care_recipient_living": "with_user",
    "country": "united_states",
    "location": "  Bethlehem,   PA ",
}


def test_defaults_describe_a_user_seeking_support_for_themself():
    defaults = get_profile_defaults()

    assert defaults["caregiver_role"] == "self"
    assert defaults["care_recipient_relationship"] == "prefer_not_to_say"
    assert defaults["care_recipient_conditions"] == []
    assert defaults["country"] == "prefer_not_to_say"
    assert defaults["location"] == ""


def test_care_recipient_fields_publish_their_show_if_rule():
    fields = {field["key"]: field for field in get_public_profile_schema()}

    assert fields["caregiver_role"]["show_if"] is None
    for key in (
        "care_recipient_relationship",
        "care_recipient_conditions",
        "care_recipient_living",
    ):
        assert fields[key]["show_if"] == {
            "field": "caregiver_role",
            "values": ["caregiver", "both"],
        }


def test_who_the_support_is_for_has_two_answers():
    fields = {field["key"]: field for field in get_public_profile_schema()}

    options = fields["caregiver_role"]["options"]
    assert [(o["value"], o["label"]) for o in options] == [
        ("self", "Just me"),
        ("caregiver", "Me and someone I care for"),
    ]


def test_the_caregiver_answer_says_what_it_turns_on():
    fields = {field["key"]: field for field in get_public_profile_schema()}
    caregiver = next(o for o in fields["caregiver_role"]["options"] if o["value"] == "caregiver")

    assert "Help caring for someone" in caregiver["description"]
    assert "caregiving guides on Support" in caregiver["description"]
    # Shown to the person only: the assistant gets the prompt value.
    prompt = render_user_profile({"caregiver_role": "caregiver"})
    assert "Adds" not in prompt


def test_an_old_both_answer_reads_and_saves_as_caregiver():
    # "Both" was merged into "Me and someone I care for".
    assert upgrade_retired_choices({"caregiver_role": "both", "x": 1}) == {
        "caregiver_role": "caregiver",
        "x": 1,
    }
    assert upgrade_retired_choices({"caregiver_role": "self"}) == {"caregiver_role": "self"}

    validated = validate_user_profile({**CAREGIVER_ANSWERS, "caregiver_role": "both"})
    assert validated["caregiver_role"] == "caregiver"
    # The questions about the person cared for are kept, as for "caregiver".
    assert validated["care_recipient_relationship"] == "parent"


def test_caregiver_answers_are_validated_and_kept():
    validated = validate_user_profile(CAREGIVER_ANSWERS)

    assert validated["caregiver_role"] == "caregiver"
    assert validated["care_recipient_relationship"] == "parent"
    assert validated["care_recipient_conditions"] == [
        "dementia_or_memory",
        "mobility",
    ]
    assert validated["care_recipient_living"] == "with_user"
    assert validated["location"] == "Bethlehem, PA"


def test_care_recipient_answers_are_dropped_when_not_a_caregiver():
    validated = validate_user_profile(
        {**CAREGIVER_ANSWERS, "caregiver_role": "self"}
    )

    assert validated["care_recipient_relationship"] == "prefer_not_to_say"
    assert validated["care_recipient_conditions"] == []
    assert validated["care_recipient_living"] == "prefer_not_to_say"
    # Fields that do not depend on the role are kept.
    assert validated["country"] == "united_states"


def test_hidden_fields_are_not_validated():
    validated = validate_user_profile(
        {"caregiver_role": "self", "care_recipient_living": "not-an-option"}
    )

    assert validated["care_recipient_living"] == "prefer_not_to_say"


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("caregiver_role", "nurse"),
        ("care_recipient_conditions", ["unknown"]),
        ("country", "atlantis"),
        ("location", "x" * 61),
    ],
)
def test_invalid_new_values_are_rejected(key, value):
    with pytest.raises(UserProfileValidationError) as error:
        validate_user_profile({**CAREGIVER_ANSWERS, key: value})

    assert key in error.value.errors


def test_prompt_includes_caregiver_context_and_rules():
    prompt = render_user_profile(CAREGIVER_ANSWERS)

    assert "The user is a caregiver, looking for support with caring for someone" in prompt
    assert "- Person the user cares for: A parent" in prompt
    assert "Dementia or memory problems, Moving around or falls" in prompt
    assert "- Where the care recipient lives: With me" in prompt
    assert "- Country: United States" in prompt
    assert "- City or region: Bethlehem, PA" in prompt
    assert "may be about the person they care for" in prompt
    assert "only to suggest local services" in prompt


def test_prompt_leaves_out_unanswered_and_hidden_fields():
    prompt = render_user_profile(
        {**CAREGIVER_ANSWERS, "caregiver_role": "self", "country": "prefer_not_to_say", "location": ""}
    )

    assert "The user is looking for support for themself." in prompt
    assert "Person the user cares for" not in prompt
    assert "Care recipient" not in prompt
    assert "Country" not in prompt
    assert "City or region" not in prompt
    assert "may be about the person they care for" not in prompt
