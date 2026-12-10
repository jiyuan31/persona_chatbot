"""The city question follows the country answer, like the state: "Bethlehem"
with no country was read worldwide (Bethlehem, South Africa, for the
weather), and someone who prefers not to say their country is not asked for
their city (backend/user_profile/definition.py)."""

from backend.user_profile.definition import USER_PROFILE_FIELDS_BY_KEY
from backend.user_profile.validation import validate_user_profile

LOCATION = USER_PROFILE_FIELDS_BY_KEY["location"]


def test_the_city_is_asked_once_a_country_is_chosen():
    assert LOCATION.is_shown({"country": "united_states"})
    assert LOCATION.is_shown({"country": "other", "country_other": "gb"})
    assert not LOCATION.is_shown({"country": "prefer_not_to_say"})
    assert not LOCATION.is_shown({})


def test_choosing_prefer_not_to_say_clears_the_city_on_save():
    kept = validate_user_profile({"country": "united_states", "location": "Bethlehem"})
    assert kept["location"] == "Bethlehem"
    cleared = validate_user_profile({"country": "prefer_not_to_say", "location": "Bethlehem"})
    assert cleared["location"] == ""
