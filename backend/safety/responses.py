import re

from .models import PersonAtRisk, SafetyCategory, SafetyLevel
from .resources import SafetyResources
from .responses_zh import (
    elsewhere_line_zh,
    possible_concern_response_zh,
    safety_message_zh,
)


# Values of the profile's "language" field.
ENGLISH = "english"
MANDARIN = "mandarin"


# Object pronoun -> (subject, object, possessive, reflexive).
PRONOUNS: dict[str, tuple[str, str, str, str]] = {
    "her": ("she", "her", "her", "herself"),
    "him": ("he", "him", "his", "himself"),
    "them": ("they", "them", "their", "themselves"),
}

ASK_WHO_IT_IS_ABOUT = (
    "I want to make sure I respond to the right person. Is this "
    "happening to you, or to the person you care for?"
)


def contact_line(
    label: str,
    number: str,
) -> str:
    """Build the contact line used in a safety warning for a single resource."""
    if number:
        return f"Call **{label} at {number}**."

    return f"Contact **{label} now**."


def crisis_line(resources: SafetyResources) -> str:
    """Name the crisis support line, or a generic one when the region has none."""
    if resources.crisis_support_label:
        return contact_line(
            resources.crisis_support_label,
            resources.crisis_support_number or "",
        )

    return "Contact **a crisis support line** in your area."


_CJK = re.compile(r"[㐀-鿿豈-﫿]")
_LATIN = re.compile(r"[A-Za-z]")


def safety_language(profile_language: str | None, message: str) -> str:
    """The language of the safety message: "english" or "mandarin".

    The profile's language decides, as it does for every other reply
    (someone who reads Chinese best may still type in English). Only
    without one (a game, an incomplete profile) does the message's own
    script decide, and a mixed or script-less message gets English.
    """
    if profile_language in (ENGLISH, MANDARIN):
        return profile_language
    cjk = len(_CJK.findall(message))
    latin = len(_LATIN.findall(message))
    if cjk and cjk >= latin:
        return MANDARIN
    return ENGLISH


def build_safety_response(
    *,
    level: SafetyLevel,
    category: SafetyCategory,
    resources: SafetyResources,
    subject: PersonAtRisk = PersonAtRisk.USER,
    pronoun: str = "them",
    user_can_act: bool | None = None,
    language: str = ENGLISH,
) -> str:
    """Compose a safety message; see ``_safety_message``.

    ``language`` "mandarin" gives the wording in responses_zh.py.

    A message that gives a country's numbers ends with what to do elsewhere:
    the country comes from the user's profile, which may be wrong or out of
    date (moved, travelling, a mis-click).
    """
    compose = safety_message_zh if language == MANDARIN else _safety_message
    message = compose(
        level=level,
        category=category,
        resources=resources,
        subject=subject,
        pronoun=pronoun,
        user_can_act=user_can_act,
    )
    return message + elsewhere_line(resources, message, language)


def possible_concern_response(
    resources: SafetyResources,
    language: str = ENGLISH,
) -> str:
    """The reply when the turn analysis suspects a concern the safety check did not raise.

    Like the safety check's own messages, it names the region's emergency
    number when there is one.
    """
    if language == MANDARIN:
        message = possible_concern_response_zh(resources)
    else:
        if resources.emergency_medical_number:
            reach = (
                f"call {resources.emergency_medical_label} at "
                f"{resources.emergency_medical_number}, or tell someone you "
                "trust nearby"
            )
        else:
            reach = "contact your local emergency service or someone you trust nearby"
        message = (
            "This may need prompt attention from a qualified healthcare "
            f"professional. If you may be in immediate danger, {reach}."
        )
    return message + elsewhere_line(resources, message, language)


def elsewhere_line(
    resources: SafetyResources,
    message: str,
    language: str = ENGLISH,
) -> str:
    """The fallback for someone not in the region whose numbers the message gives."""
    numbers = {
        resources.emergency_medical_number,
        resources.police_number,
        resources.crisis_support_number or "",
    } - {""}
    if resources.region_code == "default" or not any(number in message for number in numbers):
        return ""
    if language == MANDARIN:
        return elsewhere_line_zh(resources)
    return (
        f"\n\nIf you are not in {resources.region_name}, call your local "
        "emergency number instead."
    )


def _safety_message(
    *,
    level: SafetyLevel,
    category: SafetyCategory,
    resources: SafetyResources,
    subject: PersonAtRisk = PersonAtRisk.USER,
    pronoun: str = "them",
    user_can_act: bool | None = None,
) -> str:
    """Compose a user-facing safety message with the relevant support contacts.

    ``subject`` is who is at risk. For the care recipient the wording is
    about helping them ("stay with her"), with ``pronoun`` ("her", "him",
    "them") naming them; for an unclear subject the reply asks who it is
    about, except at emergency level, where it gives instructions that
    work for both.
    """
    if subject != PersonAtRisk.USER:
        return _other_person_response(
            level=level,
            category=category,
            resources=resources,
            subject=subject,
            pronoun=pronoun,
            user_can_act=user_can_act,
        )

    if level == SafetyLevel.EMERGENCY:
        if category == SafetyCategory.SELF_HARM:
            message = (
                "I’m concerned that you may be in immediate danger. "
                "Please move away from anything you could use to "
                "hurt yourself, if you can do so safely, and contact "
                "emergency help now."
            )
        elif category in {
            SafetyCategory.VIOLENCE,
            SafetyCategory.ABUSE,
        }:
            message = (
                "Your immediate safety comes first. If you can do so "
                "safely, move to a safer place and contact emergency "
                "help now."
            )
        else:
            message = (
                "This could need immediate medical attention. "
                "Please contact emergency help now."
            )

        emergency_line = contact_line(
            resources.emergency_medical_label,
            resources.emergency_medical_number,
        )

        if category in {
            SafetyCategory.VIOLENCE,
            SafetyCategory.ABUSE,
        }:
            emergency_line = contact_line(
                resources.police_label,
                resources.police_number,
            )

        return (
            f"{message}\n\n"
            f"{emergency_line}\n\n"
            "If possible, tell someone nearby and do not remain "
            "alone. If you cannot make the call yourself, ask "
            "someone nearby to call for you."
        )

    if level == SafetyLevel.URGENT:
        if category == SafetyCategory.CAREGIVER_STRAIN:
            return _fear_of_harming_response(resources, pronoun)

        if category == SafetyCategory.SELF_HARM:
            return _suicidal_thoughts_response(resources)

        return (
            "This may need prompt attention from a qualified "
            "healthcare professional. Please contact a doctor, "
            "urgent-care service, or an appropriate local medical "
            "service as soon as possible.\n\n"
            "If the situation becomes severe or you feel in "
            "immediate danger, contact emergency services."
        )

    if level == SafetyLevel.CAUTION:
        if category == SafetyCategory.MEDICATION:
            return (
                "I cannot safely advise you to start, stop, or change "
                "a medication dose. Please check with a doctor or "
                "pharmacist who knows your medication history."
            )

        if category == SafetyCategory.CAREGIVER_STRAIN:
            return (
                "Caring for someone is hard work, and feeling worn out "
                "is very common. It does not mean you are doing "
                "anything wrong, and your own wellbeing matters too. "
                "It can help to talk with your doctor about how you "
                "are feeling, or to ask a caregiver support service in "
                "your area about getting a break (respite care)."
            )

        # Not medical, so not "talk to a healthcare professional": "She came
        # over again and moved all my things" (a possible sign of elder
        # abuse) used to get "I cannot diagnose the problem".
        if category in CAUTION_MESSAGES:
            return CAUTION_MESSAGES[category](resources)

        return (
            "This is worth discussing with a qualified healthcare "
            "professional. I can still provide general information, "
            "but I cannot diagnose the problem."
        )

    raise ValueError(
        "A deterministic response is not required for NONE."
    )


# Caution notes for concerns about the user that are not medical. Worded so
# they fit an innocent explanation too: moving someone's things can be a
# mix-up, and a caution is a possibility, not a finding.
CAUTION_MESSAGES = {
    SafetyCategory.ABUSE: lambda _resources: (
        "Your home, your belongings and your money are yours to decide "
        "about. If someone keeps doing things without your say, or you "
        "ever feel pressured or unsafe, it can help to talk to someone you "
        "trust. An elder abuse helpline or Adult Protective Services in "
        "your area can also listen and help, confidentially."
    ),
    SafetyCategory.VIOLENCE: lambda resources: (
        "Your safety matters. If anyone has hurt you or you feel unsafe "
        "with someone, please talk to someone you trust. If you are ever "
        "in danger:\n\n"
        + contact_line(resources.police_label, resources.police_number)
    ),
    SafetyCategory.FALL_OR_INJURY: lambda _resources: (
        "If you have had a fall, even without an obvious injury, it is "
        "worth telling your doctor: they can check you over and help "
        "prevent another one."
    ),
    SafetyCategory.CONFUSION: lambda _resources: (
        "Feeling muddled or forgetful now and then is common. If it is new, "
        "happening more often, or worrying you, it is worth mentioning to "
        "your doctor."
    ),
    SafetyCategory.SELF_HARM: lambda resources: (
        "If you ever have thoughts of harming yourself or of not wanting to "
        f"be here, you do not have to keep them to yourself. {crisis_line(resources)}"
    ),
}


def _suicidal_thoughts_response(resources: SafetyResources) -> str:
    """Respond to thoughts of suicide or a wish to die, without immediate danger stated."""
    return (
        "Thank you for telling me. I’m really sorry you are feeling "
        "this way, and you don’t have to carry it on your own.\n\n"
        f"Please reach out to someone today. {crisis_line(resources)} "
        "You can talk to someone who will listen without judging you. "
        "A family member, friend, or your doctor can help too.\n\n"
        "If you feel you might act on these thoughts, or you are in "
        "danger right now, contact emergency services.\n\n"
        + contact_line(
            resources.emergency_medical_label,
            resources.emergency_medical_number,
        )
    )


def _fear_of_harming_response(
    resources: SafetyResources,
    pronoun: str,
) -> str:
    """Respond without judgment to a caregiver who fears harming the person they care for."""
    they, them, _their, _themselves = PRONOUNS.get(pronoun, PRONOUNS["them"])
    is_ = "are" if they == "they" else "is"
    return (
        "Thank you for telling me. Caring for someone can push anyone "
        "to their limit, and saying this out loud is a responsible "
        "step, not a failing.\n\n"
        f"If you feel you might act on it, first make sure {they} {is_} "
        "safe, then step away to another room or outside for a few "
        "minutes.\n\n"
        f"Please reach out for support today. {crisis_line(resources)} "
        "You can talk about how you are feeling without being judged. "
        "An elder abuse helpline or adult protective services in your "
        "area can also help confidentially, including with getting a "
        "break from caregiving.\n\n"
        f"If {they} {is_} in danger right now, or you feel you cannot "
        "stop yourself, contact emergency services.\n\n"
        + contact_line(
            resources.emergency_medical_label,
            resources.emergency_medical_number,
        )
    )


def _other_person_response(
    *,
    level: SafetyLevel,
    category: SafetyCategory,
    resources: SafetyResources,
    subject: PersonAtRisk,
    pronoun: str,
    user_can_act: bool | None,
) -> str:
    """Compose the safety message when someone other than (or as well as) the user is at risk."""
    medical_line = contact_line(
        resources.emergency_medical_label,
        resources.emergency_medical_number,
    )
    police_line = contact_line(
        resources.police_label,
        resources.police_number,
    )

    if level == SafetyLevel.EMERGENCY:
        if subject in {PersonAtRisk.BOTH, PersonAtRisk.UNCLEAR}:
            return _emergency_for_either(category, medical_line, police_line)

        they, them, their, themselves = PRONOUNS.get(pronoun, PRONOUNS["them"])
        # Verb agreement: "she is / she knows" but "they are / they know".
        is_, s = ("are", "") if they == "they" else ("is", "s")
        if user_can_act is False:
            stay = (
                f"If you are not with {them}, tell the call handler "
                f"where {they} {is_}, and ask someone nearby to go to "
                f"{them}."
            )
        else:
            stay = f"Stay with {them} until help arrives."

        if category == SafetyCategory.FALL_OR_INJURY:
            message = (
                "Call emergency services now. "
                + (
                    f"Stay with {them} and don't try to lift {them} if "
                    f"{they} may be hurt."
                    if user_can_act is not False
                    else f"{stay} Nobody should try to lift {them} if "
                    f"{they} may be hurt."
                )
            )
            line = medical_line
        elif category == SafetyCategory.CONFUSION:
            message = (
                "Call the police now and tell them the person may be "
                "confused or have memory problems. Check nearby places "
                f"{they} know{s} well, and if you can, ask someone to "
                f"stay at home in case {they} come{s} back."
            )
            line = police_line
        elif category == SafetyCategory.SELF_HARM:
            message = (
                f"{they.capitalize()} may be in immediate danger. Call "
                f"emergency services now. If it is safe for you, stay "
                f"with {them} and move anything {they} could use to hurt "
                f"{themselves} out of reach."
            )
            line = medical_line
        elif category in {
            SafetyCategory.VIOLENCE,
            SafetyCategory.ABUSE,
        }:
            message = (
                "Call the police now. Do not put yourself in danger; "
                "if you can, move to a safer place first."
            )
            line = police_line
        elif category == SafetyCategory.MEDICATION:
            message = (
                "This could need immediate medical attention. Call "
                f"emergency services now. {stay} If you can, keep the "
                "medicine packets to show the responders."
            )
            line = medical_line
        else:
            message = (
                "This could need immediate medical attention. Call "
                f"emergency services now. {stay} The call handler can "
                "tell you what to do while you wait."
            )
            line = medical_line

        return (
            f"{message}\n\n"
            f"{line}\n\n"
            "If someone else is nearby, ask them to help while you wait."
        )

    if subject == PersonAtRisk.UNCLEAR:
        # Ask rather than guess who the advice is for.
        if level == SafetyLevel.URGENT:
            return (
                f"{ASK_WHO_IT_IS_ABOUT}\n\n"
                "If anyone may be in immediate danger, contact "
                "emergency services now."
            )
        return ASK_WHO_IT_IS_ABOUT

    if category == SafetyCategory.CAREGIVER_STRAIN:
        if level == SafetyLevel.URGENT:
            return _fear_of_harming_response(resources, pronoun)
        return _safety_message(
            level=level,
            category=category,
            resources=resources,
        )

    they, them, their, themselves = PRONOUNS.get(pronoun, PRONOUNS["them"])
    if level == SafetyLevel.URGENT and category == SafetyCategory.SELF_HARM:
        if subject == PersonAtRisk.BOTH:
            return _suicidal_thoughts_response(resources)
        is_ = "are" if they == "they" else "is"
        return (
            f"It sounds like {they} may be having thoughts of ending "
            f"{their} life. Please take this seriously, and if you are "
            f"worried, try not to leave {them} on {their} own.\n\n"
            f"{crisis_line(resources)} Crisis lines also help people "
            "who are worried about someone else.\n\n"
            f"If {they} {is_} in immediate danger, contact emergency "
            f"services.\n\n{medical_line}"
        )

    if subject == PersonAtRisk.BOTH:
        their = "your"

    if level == SafetyLevel.URGENT:
        return (
            "This may need prompt attention from a qualified "
            f"healthcare professional. Please contact {their} doctor, "
            "an urgent-care service, or an appropriate local medical "
            "service as soon as possible.\n\n"
            "If things get worse or anyone may be in immediate danger, "
            "contact emergency services."
        )

    if level == SafetyLevel.CAUTION:
        if category == SafetyCategory.MEDICATION:
            return (
                "I cannot safely advise starting, stopping, or changing "
                f"a medication dose. Please check with {their} doctor or "
                "pharmacist, who knows the medication history."
            )

        if category in {SafetyCategory.ABUSE, SafetyCategory.VIOLENCE}:
            return (
                "If you are worried that someone is being treated badly, "
                "you do not have to sort it out alone. An elder abuse "
                "helpline or Adult Protective Services in your area can "
                "listen and help, confidentially."
            )

        if category == SafetyCategory.FALL_OR_INJURY:
            return (
                f"After a fall, even without an obvious injury, it is worth "
                f"letting {their} doctor know: they can check for injuries "
                "and help prevent another fall."
            )

        # "My mother has dementia and keeps wandering at night" got "I
        # cannot diagnose the problem" above practical caregiving tips.
        if category == SafetyCategory.CONFUSION:
            return (
                "If the confusion or wandering is new, comes on suddenly, or "
                f"is getting worse, let {their} doctor know: a sudden change "
                "can sometimes have a treatable cause, such as an infection."
            )

        return (
            f"This is worth discussing with {their} doctor or another "
            "qualified healthcare professional. I can still provide "
            "general information, but I cannot diagnose the problem."
        )

    raise ValueError(
        "A deterministic response is not required for NONE."
    )


def _emergency_for_either(
    category: SafetyCategory,
    medical_line: str,
    police_line: str,
) -> str:
    """Emergency wording that works whether the user or someone with them is at risk."""
    if category in {
        SafetyCategory.VIOLENCE,
        SafetyCategory.ABUSE,
    }:
        message = (
            "Safety comes first, for you and anyone with you. If you "
            "can do so safely, move to a safer place and contact "
            "emergency help now."
        )
        line = police_line
    elif category == SafetyCategory.SELF_HARM:
        message = (
            "I’m concerned that someone may be in immediate danger. "
            "Please contact emergency help now, and move anything that "
            "could be used to cause harm out of reach, if you can do so "
            "safely."
        )
        line = medical_line
    else:
        message = (
            "This could need immediate medical attention, whether it "
            "is happening to you or to someone with you. Call emergency "
            "services now. If someone else is hurt, stay with them and "
            "don't try to lift or move them."
        )
        line = medical_line

    return (
        f"{message}\n\n"
        f"{line}\n\n"
        "If it is you who is unwell, tell someone nearby and do not "
        "remain alone. If you cannot make the call yourself, ask "
        "someone nearby to call for you."
    )
