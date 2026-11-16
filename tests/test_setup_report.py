"""The setup-answers report (backend/persona/report.py): kept or changed
defaults, later changes, pictures, and what it leaves out."""
from datetime import UTC, datetime

from backend.persona.definition import get_persona_defaults
from backend.persona.report import (
    NO_PICTURE,
    PersonaHistory,
    SetupRecord,
    _hide,
    default_shown,
    format_report,
    summarize,
)
from backend.user_profile.definition import get_profile_defaults

BEFORE = datetime(2026, 11, 1, tzinfo=UTC)  # Short was preselected
AFTER = datetime(2026, 11, 20, tzinfo=UTC)  # Balanced is preselected


def person(*versions, picture="mei-01", profile=None, at=AFTER):
    """A record whose setup is the first of ``versions`` (changes to the defaults)."""
    base = {**get_persona_defaults(), "display_name": "Mei"}
    history = [(at, {**base, **changes}) for changes in versions or ({},)]
    return SetupRecord(
        persona=PersonaHistory(history),
        picture=picture,
        profile={**get_profile_defaults(), **(profile or {})},
    )


def test_the_default_someone_saw_depends_on_when_they_did_setup():
    assert default_shown("response_length", BEFORE, "balanced") == "short"
    assert default_shown("response_length", AFTER, "balanced") == "balanced"
    assert default_shown("speaking_style", BEFORE, "calm_gentle") == "calm_gentle"


def test_kept_or_changed_the_preselected_answer():
    report = summarize(
        [
            person({"response_length": "short"}, at=BEFORE),  # kept Short, preselected then
            person({"response_length": "balanced"}),  # kept Balanced
            person({"response_length": "short"}),  # changed Balanced to Short
        ],
        min_count=1,
    )
    length = report["assistant"]["response_length"]
    assert length["kept_default"] == {"kept": 2, "changed": 1}
    assert length["at_setup"] == {"Short": 2, "Balanced": 1, "Detailed": 0}


def test_a_later_change_in_settings_is_counted_once():
    report = summarize(
        [
            person({}, {"response_length": "detailed"}, {"response_length": "short"}),
            person({}, {"follow_up_frequency": "often"}),  # another setting changed
            person(),
        ],
        min_count=1,
    )
    length = report["assistant"]["response_length"]
    assert length["changed_later_in_settings"] == {"changed": 1, "not_changed": 2}
    assert length["now"] == {"Short": 1, "Balanced": 2, "Detailed": 0}


def test_pictures_and_whether_their_name_was_kept():
    report = summarize(
        [
            person(),  # Mei, named Mei
            person({"display_name": "  mei "}),  # the same name, typed differently
            person({"display_name": "Grandma's helper"}),
            person(picture=NO_PICTURE),
            person(picture=None),
        ],
        min_count=1,
    )
    assert report["picture"]["at_setup"]["Mei"] == 3
    assert report["picture"]["at_setup"]["No picture"] == 1
    assert report["picture"]["name"] == {
        "kept_picture_name": 2,
        "typed_own_name": 1,
        "no_picture": 1,
        "not_recorded": 1,
    }


def test_small_counts_are_hidden_and_cannot_be_worked_out():
    # 11 people, 9 kept: "2 changed" would follow from an exact 9, so 9 shows as
    # a range that fits any hidden count from 1 to 4.
    assert _hide({"kept": 9, "changed": 2}, 5, complementary=True) == {"kept": "7–10", "changed": None}
    assert _hide({"a": 6, "b": 3, "c": 7, "d": 0}, 5, complementary=True) == {"a": 6, "b": None, "c": "6–9", "d": 0}
    # Two hidden counts: neither can be worked out on its own.
    assert _hide({"a": 2, "b": 3, "c": 9}, 5, complementary=True) == {"a": None, "b": None, "c": 9}
    # Ticked options do not add up to a total: nothing to work out.
    assert _hide({"a": 6, "b": 3}, 5, complementary=False) == {"a": 6, "b": None}


def test_about_you_leaves_out_written_and_sensitive_answers():
    report = summarize([person(profile={"caregiver_role": "caregiver", "location": "Springfield"})], min_count=1)
    assert set(report["about_you"]) == {"language", "support_goal", "caregiver_role", "country"}
    text = format_report(report)
    assert "Springfield" not in text and "Who do you care for?" not in text


def test_the_printed_report_hides_small_counts():
    text = format_report(summarize([person(), person()]))
    assert "2 people finished setup" in text
    assert "<5" in text
    assert format_report(summarize([])) == "Nobody has finished setup yet."
