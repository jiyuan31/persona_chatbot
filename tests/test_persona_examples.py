import re

from backend.avatar.catalog import AVATAR_CATALOG
from backend.avatar.resolver import resolve_avatar
from backend.avatar.schemas import UserAvatarResponse
from backend.persona.definition import ANSWER_LENGTHS, PERSONA_FIELDS_BY_KEY, get_public_persona_schema


def _style():
    return PERSONA_FIELDS_BY_KEY["speaking_style"]


def test_every_speaking_style_has_a_sample_reply_to_the_same_message():
    field = _style()
    assert field.example_message
    assert all(option.example for option in field.options)
    public = next(f for f in get_public_persona_schema() if f["key"] == "speaking_style")
    assert public["example_message"] == field.example_message
    assert [o["example"] for o in public["options"]] == [o.example for o in field.options]


def test_the_sample_replies_keep_the_rules_a_real_reply_keeps():
    """One question at most, within the Short length, and Calm and gentle
    without exclamation marks."""
    for option in _style().options:
        example = option.example
        assert example.count("?") <= 1, option.value
        assert len(re.findall(r"[\w']+", example)) <= ANSWER_LENGTHS["short"].limit, option.value
    calm = next(o for o in _style().options if o.value == "calm_gentle")
    assert "!" not in calm.example


def test_a_catalog_picture_tells_the_frontend_how_it_presents():
    avatar = AVATAR_CATALOG[1]
    saved = {
        "id": "a-1",
        "source": "catalog",
        "version": 1,
        "configuration": {"catalog_avatar_id": avatar.id},
    }
    resolved = resolve_avatar(saved)
    assert resolved["presentation"] == avatar.presentation
    assert UserAvatarResponse(**resolved).presentation == avatar.presentation


def test_no_picture_has_no_presentation():
    saved = {"id": "a-2", "source": "none", "version": 1, "configuration": {}}
    assert resolve_avatar(saved).get("presentation") is None
    assert UserAvatarResponse(**resolve_avatar(saved)).presentation is None
