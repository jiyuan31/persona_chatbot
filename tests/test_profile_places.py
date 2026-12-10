"""Country and city answers: a list for countries, a check that they agree,
and safety replies that say what to do in another country."""
import asyncio

import pytest
from fastapi import HTTPException

from backend.safety.models import SafetyCategory, SafetyLevel
from backend.safety.resources import SAFETY_RESOURCES_BY_REGION
from backend.safety.responses import build_safety_response
from backend.schemas import ProfileUpdateRequest
from backend.user_profile.definition import USER_PROFILE_FIELDS_BY_KEY, get_profile_defaults
from backend.user_profile.places import country_code_for, countries_named_in, place_mismatch
from backend.user_profile.renderer import render_user_profile
from backend.user_profile.validation import UserProfileValidationError, validate_user_profile


def profile(**values):
    return get_profile_defaults() | values


# --- the place list ----------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "code"),
    [("Malaysia", "my"), ("UK", "gb"), ("england", "gb"), ("Côte d'Ivoire", "ci"), ("gb", "gb"), ("Turkey", "tr")],
)
def test_country_names_and_aliases_are_recognised(text, code):
    assert country_code_for(text) == code


def test_a_misspelled_country_is_not_guessed():
    assert country_code_for("Malasia") is None


def test_shared_place_names_map_to_every_country():
    assert countries_named_in("Paris") == {"fr", "us"}
    assert countries_named_in("Paris, Texas") == {"fr", "us"}
    # "wales" inside "new south wales" is not the United Kingdom.
    assert countries_named_in("New South Wales") == {"au"}


@pytest.mark.parametrize(
    "values",
    [
        {"country": "united_states", "location": "Paris, Texas"},
        {"country": "united_states", "location": "Bethlehem, PA"},
        {"country": "other", "country_other": "sg", "location": "Tampines"},
        {"country": "other", "country_other": "au", "location": "Perth"},
        {"country": "other", "country_other": "gb", "location": "London"},
        # Unknown or misspelled places are not checked.
        {"country": "other", "country_other": "sg", "location": "Tampnies"},
        # No country chosen: nothing to disagree with.
        {"country": "prefer_not_to_say", "location": "Tokyo"},
        {"country": "united_states", "location": ""},
    ],
)
def test_agreeing_or_unknown_places_pass(values):
    assert place_mismatch(values) is None


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        ({"country": "united_states", "location": "Kuala Lumpur"}, ("United States", "Kuala Lumpur", "Malaysia")),
        ({"country": "other", "country_other": "sg", "location": "Johor Bahru"}, ("Singapore", "Johor Bahru", "Malaysia")),
        ({"country": "other", "country_other": "gb", "location": "Toronto"}, ("United Kingdom", "Toronto", "Canada")),
        ({"country": "united_states", "location": "Singapore"}, ("United States", "Singapore", "Singapore")),
    ],
)
def test_clear_disagreements_are_found(values, expected):
    assert place_mismatch(values) == expected


# --- "Another country" is a list -----------------------------------------------


def test_other_country_is_a_long_list_without_the_main_choices():
    field = USER_PROFILE_FIELDS_BY_KEY["country_other"]
    codes = {option.value for option in field.options}
    assert field.field_type == "single_choice" and field.long_list
    # Singapore is one of the other countries since the app focused on the US.
    assert "my" in codes and "sg" in codes and "us" not in codes
    countries = {option.value for option in USER_PROFILE_FIELDS_BY_KEY["country"].options}
    assert countries == {"united_states", "other", "prefer_not_to_say"}
    assert field.public_definition()["long_list"] is True


def test_a_saved_country_name_is_converted_to_its_code():
    validated = validate_user_profile(profile(country="other", country_other="Malaysia"))
    assert validated["country_other"] == "my"


def test_other_country_may_be_left_unanswered():
    assert validate_user_profile(profile(country="other", country_other=""))["country_other"] == ""


def test_an_unknown_country_is_rejected():
    with pytest.raises(UserProfileValidationError) as caught:
        validate_user_profile(profile(country="other", country_other="Malasia"))
    assert "country_other" in caught.value.errors


def test_the_prompt_names_the_chosen_country():
    rendered = render_user_profile(validate_user_profile(profile(country="other", country_other="my")))
    assert "Country: Malaysia" in rendered


def test_the_prompt_warns_that_the_city_was_typed():
    # The city is asked once a country is chosen (user_profile/definition.py).
    rendered = render_user_profile(validate_user_profile(profile(country="united_states", location="Springfeild")))
    assert "may be misspelled" in rendered
    assert "ask the user to confirm it instead of guessing" in rendered


# --- saving: confirm a disagreement --------------------------------------------


def _save(values, *, confirm=False, local_groups=()):
    """Save through the route, with an empty database for its "Did you mean…?"
    check, which looks at ``local_groups`` (their metadata) only."""
    import backend.main as main
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        original = main.community_group_repository.local_metadata

        async def local_metadata(**_kwargs):
            return list(local_groups)

        main.community_group_repository.local_metadata = local_metadata
        try:
            async with async_sessionmaker(engine, expire_on_commit=False)() as session:
                return await main.save_my_profile(
                    ProfileUpdateRequest(values=values, confirm_place=confirm),
                    user_id="places-test-user",
                    session=session,
                )
        finally:
            main.community_group_repository.local_metadata = original
            await engine.dispose()

    return asyncio.run(run())


def test_a_disagreeing_country_and_city_are_asked_about_first():
    with pytest.raises(HTTPException) as caught:
        _save(profile(country="united_states", location="Kuala Lumpur"))

    assert caught.value.status_code == 409
    assert caught.value.detail["code"] == "PLACE_MISMATCH"
    assert "United States" in caught.value.detail["message"]
    assert "Malaysia" in caught.value.detail["message"]


def test_a_confirmed_disagreement_is_saved():
    saved = _save(profile(country="united_states", location="Kuala Lumpur"), confirm=True)
    assert saved.values["location"] == "Kuala Lumpur"


def test_agreeing_answers_save_without_a_question():
    saved = _save(profile(country="other", country_other="sg", location="Tampines"))
    assert saved.values["country_other"] == "sg"


# --- safety replies ----------------------------------------------------------


def test_safety_numbers_come_with_what_to_do_elsewhere():
    message = build_safety_response(
        level=SafetyLevel.EMERGENCY,
        category=SafetyCategory.MEDICAL,
        resources=SAFETY_RESOURCES_BY_REGION["SG"],
    )
    assert "995" in message
    assert message.endswith("If you are not in Singapore, call your local emergency number instead.")


def test_no_extra_line_without_a_country_or_without_numbers():
    generic = build_safety_response(
        level=SafetyLevel.EMERGENCY,
        category=SafetyCategory.MEDICAL,
        resources=SAFETY_RESOURCES_BY_REGION["default"],
    )
    no_numbers = build_safety_response(
        level=SafetyLevel.CAUTION,
        category=SafetyCategory.MEDICATION,
        resources=SAFETY_RESOURCES_BY_REGION["US"],
    )
    assert "If you are not in" not in generic
    assert "If you are not in" not in no_numbers


def test_the_line_is_added_once_for_a_care_recipient_reply():
    from backend.safety.models import PersonAtRisk

    message = build_safety_response(
        level=SafetyLevel.URGENT,
        category=SafetyCategory.CAREGIVER_STRAIN,
        resources=SAFETY_RESOURCES_BY_REGION["US"],
        subject=PersonAtRisk.CARE_RECIPIENT,
        pronoun="her",
    )
    assert message.count("If you are not in the United States") == 1


def test_the_state_is_a_list_asked_only_in_the_united_states():
    field = USER_PROFILE_FIELDS_BY_KEY["us_state"]
    assert field.field_type == "single_choice" and field.long_list and field.sensitive
    assert len(field.options) == 51  # 50 states and D.C.
    assert {"pa", "ga", "dc"} <= {option.value for option in field.options}
    assert field.is_shown({"country": "united_states"})
    assert not field.is_shown({"country": "other"})
    order = [f.key for f in USER_PROFILE_FIELDS_BY_KEY.values()]
    assert order.index("country") < order.index("us_state") < order.index("location")


def test_the_state_may_be_left_unanswered_but_must_be_a_real_one():
    assert validate_user_profile(profile(country="united_states", us_state=""))["us_state"] == ""
    assert validate_user_profile(profile(country="united_states", us_state="pa"))["us_state"] == "pa"
    with pytest.raises(UserProfileValidationError):
        validate_user_profile(profile(country="united_states", us_state="xx"))


def test_the_prompt_names_the_chosen_state():
    rendered = render_user_profile(
        validate_user_profile(profile(country="united_states", us_state="pa", location="Bethlehem"))
    )
    assert "State: Pennsylvania" in rendered


# --- "Did you mean Bethlehem?" -------------------------------------------------

LEHIGH = {"serves_places": ["Lehigh County", "Bethlehem", "Allentown"], "serves_state": "Pennsylvania", "area_scope": "county"}
STATE_WIDE = {"serves_places": ["Pennsylvania", "PA"], "serves_state": "Pennsylvania", "area_scope": "state"}


@pytest.mark.parametrize(
    ("typed", "state", "expected"),
    [
        ("Bethlehm", None, "Bethlehem"),
        ("Bethlehm, PA", "Pennsylvania", "Bethlehem, PA"),  # the rest stays as typed
        ("allentwon", "Pennsylvania", "Allentown"),
        ("Bethlehem", "Pennsylvania", None),  # spelled right
        ("bethlehem pa", None, None),
        ("Bethel", None, None),  # a different town, not a typo
        ("Springfield", None, None),  # no group there: left alone
        ("Bethlehm", "Georgia", None),  # only places in the chosen state
        ("PA", "Pennsylvania", None),  # a state is not a city
        ("Bet", None, None),  # too short to judge
    ],
)
def test_a_near_miss_city_gets_a_suggestion(typed, state, expected):
    from backend.community.local import suggest_city

    assert suggest_city(typed, [LEHIGH, STATE_WIDE, {}], state=state) == expected


def test_saving_a_near_miss_city_offers_the_place_but_keeps_what_was_typed():
    saved = _save(
        profile(country="united_states", us_state="pa", location="Bethlehm"), local_groups=[LEHIGH, STATE_WIDE]
    )
    assert saved.values["location"] == "Bethlehm"  # only offered, never applied
    assert saved.city_suggestion == "Bethlehem"
    right = _save(profile(country="united_states", us_state="pa", location="Bethlehem"), local_groups=[LEHIGH])
    assert right.city_suggestion is None
    assert _save(profile(location=""), local_groups=[LEHIGH]).city_suggestion is None
