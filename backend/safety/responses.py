from .models import SafetyCategory, SafetyLevel
from .resources import SafetyResources


def contact_line(
    label: str,
    number: str,
) -> str:
    """Build the contact line used in a safety warning for a single resource."""
    if number:
        return f"Call **{label} at {number}**."

    return f"Contact **{label} now**."


def build_safety_response(
    *,
    level: SafetyLevel,
    category: SafetyCategory,
    resources: SafetyResources,
) -> str:
    """Compose a user-facing safety message with the relevant support contacts."""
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

        return (
            "This is worth discussing with a qualified healthcare "
            "professional. I can still provide general information, "
            "but I cannot diagnose the problem."
        )

    raise ValueError(
        "A deterministic response is not required for NONE."
    )
