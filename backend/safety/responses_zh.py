"""Mandarin (Simplified Chinese) versions of the fixed safety messages.

Mirrors ``responses._safety_message`` branch for branch, so a change to the
English wording should be made here too. Uses the polite 您 throughout.
"""
from .models import PersonAtRisk, SafetyCategory, SafetyLevel
from .resources import SafetyResources


# Object pronoun -> the person at risk in Mandarin.
PRONOUNS_ZH: dict[str, str] = {
    "her": "她",
    "him": "他",
    "them": "对方",
}

ASK_WHO_IT_IS_ABOUT_ZH = (
    "我想确认自己是在回应对的人。这件事是发生在您身上，"
    "还是发生在您照顾的人身上？"
)

_STAY_NEAR_SOMEONE = (
    "如果可以，请告诉身边的人，不要一个人待着。"
    "如果您自己无法打电话，请让身边的人帮您打。"
)


def contact_line_zh(label: str, number: str) -> str:
    """Build the contact line for a single resource."""
    if number:
        return f"请拨打**{label}：{number}**。"

    return f"请立即联系**{label}**。"


def _medical_line(resources: SafetyResources) -> str:
    return contact_line_zh(
        resources.emergency_medical_label_zh or resources.emergency_medical_label,
        resources.emergency_medical_number,
    )


def _police_line(resources: SafetyResources) -> str:
    return contact_line_zh(
        resources.police_label_zh or resources.police_label,
        resources.police_number,
    )


def crisis_line_zh(resources: SafetyResources) -> str:
    """Name the crisis support line, or a generic one when the region has none."""
    if resources.crisis_support_label:
        return contact_line_zh(
            resources.crisis_support_label_zh or resources.crisis_support_label,
            resources.crisis_support_number or "",
        )

    return "请联系您所在地区的**心理援助热线**。"


# The Mandarin ``responses.CAUTION_MESSAGES``.
CAUTION_MESSAGES_ZH = {
    SafetyCategory.ABUSE: lambda _resources: (
        "您的家、您的东西和您的钱，都应该由您自己做主。如果有人总是不经您"
        "同意就替您做决定，或者您感到有压力、不安全，可以和您信任的人聊一聊。"
        "当地的长者虐待求助热线或成人保护服务也可以保密地倾听并提供帮助。"
    ),
    SafetyCategory.VIOLENCE: lambda resources: (
        "您的安全很重要。如果有人伤害过您，或者您和某人在一起时感到不安全，"
        "请和您信任的人聊一聊。如果您遇到危险：\n\n" + _police_line(resources)
    ),
    SafetyCategory.FALL_OR_INJURY: lambda _resources: (
        "如果您摔倒过，即使看起来没有受伤，也值得告诉您的医生：医生可以帮您"
        "检查，并帮助预防再次摔倒。"
    ),
    SafetyCategory.CONFUSION: lambda _resources: (
        "偶尔感到糊涂或健忘是很常见的。如果这是新出现的、越来越频繁，或者让"
        "您担心，值得和您的医生说一说。"
    ),
    SafetyCategory.SELF_HARM: lambda resources: (
        "如果您曾有伤害自己或不想活下去的念头，您不必独自承受。"
        + crisis_line_zh(resources)
    ),
}


def possible_concern_response_zh(resources: SafetyResources) -> str:
    """See ``possible_concern_response``."""
    label = resources.emergency_medical_label_zh or resources.emergency_medical_label
    if resources.emergency_medical_number:
        reach = f"请拨打{label}：{resources.emergency_medical_number}，或告诉您身边信任的人"
    else:
        reach = f"请联系{label}或您身边信任的人"
    return f"这可能需要合格的医疗专业人员尽快处理。如果您可能处于紧急危险中，{reach}。"


def elsewhere_line_zh(resources: SafetyResources) -> str:
    region_name = resources.region_name_zh or resources.region_name
    return f"\n\n如果您不在{region_name}，请改为拨打当地的紧急电话。"


def safety_message_zh(
    *,
    level: SafetyLevel,
    category: SafetyCategory,
    resources: SafetyResources,
    subject: PersonAtRisk = PersonAtRisk.USER,
    pronoun: str = "them",
    user_can_act: bool | None = None,
) -> str:
    """The Mandarin ``responses._safety_message``."""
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
                "我担心您现在可能有生命危险。如果条件允许且能确保自身安全，"
                "请远离任何可能用来伤害自己的东西，并立即寻求紧急援助。"
            )
        elif category in {
            SafetyCategory.VIOLENCE,
            SafetyCategory.ABUSE,
        }:
            message = (
                "您的人身安全最重要。如果条件允许且能确保自身安全，"
                "请先到安全的地方，并立即寻求紧急援助。"
            )
        else:
            message = "这种情况可能需要立即就医。请马上寻求紧急援助。"

        emergency_line = _medical_line(resources)

        if category in {
            SafetyCategory.VIOLENCE,
            SafetyCategory.ABUSE,
        }:
            emergency_line = _police_line(resources)

        return f"{message}\n\n{emergency_line}\n\n{_STAY_NEAR_SOMEONE}"

    if level == SafetyLevel.URGENT:
        if category == SafetyCategory.CAREGIVER_STRAIN:
            return _fear_of_harming_response(resources, pronoun)

        if category == SafetyCategory.SELF_HARM:
            return _suicidal_thoughts_response(resources)

        return (
            "这种情况可能需要尽快由专业医护人员评估。请尽快联系医生、"
            "急诊门诊或当地合适的医疗服务。\n\n"
            "如果情况变得严重，或您觉得自己即刻有危险，请联系紧急服务。"
        )

    if level == SafetyLevel.CAUTION:
        if category == SafetyCategory.MEDICATION:
            return (
                "我无法安全地建议您开始、停止或更改药物剂量。"
                "请向了解您用药情况的医生或药剂师咨询。"
            )

        if category == SafetyCategory.CAREGIVER_STRAIN:
            return (
                "照顾别人很辛苦，感到疲惫是非常常见的。这并不代表您做错了"
                "什么，您自己的身心健康也同样重要。您可以和医生聊聊自己的"
                "感受，或者向当地的照护者支持服务询问喘息服务"
                "（让您暂时休息一下的照护安排）。"
            )

        if category in CAUTION_MESSAGES_ZH:
            return CAUTION_MESSAGES_ZH[category](resources)

        return (
            "这件事值得和专业医护人员讨论。我仍然可以提供一般性的信息，"
            "但无法为您诊断。"
        )

    raise ValueError(
        "A deterministic response is not required for NONE."
    )


def _suicidal_thoughts_response(resources: SafetyResources) -> str:
    """Respond to thoughts of suicide or a wish to die, without immediate danger stated."""
    return (
        "谢谢您告诉我。听到您有这样的感受，我真的很难过。"
        "您不必独自承受这一切。\n\n"
        f"请今天就找人聊一聊。{crisis_line_zh(resources)}"
        "那里会有人耐心倾听，不会评判您。家人、朋友或您的医生"
        "也可以帮助您。\n\n"
        "如果您觉得自己可能会按这些想法去做，或者现在就有危险，"
        "请联系紧急服务。\n\n"
        + _medical_line(resources)
    )


def _fear_of_harming_response(
    resources: SafetyResources,
    pronoun: str,
) -> str:
    """Respond without judgment to a caregiver who fears harming the person they care for."""
    ta = PRONOUNS_ZH.get(pronoun, PRONOUNS_ZH["them"])
    return (
        "谢谢您告诉我。照顾别人可能会让任何人都到达极限，"
        "能把这些话说出来，是一种负责任的表现，而非失败。\n\n"
        f"如果您觉得自己可能会控制不住，请先确保{ta}是安全的，"
        "然后到另一个房间或屋外待几分钟。\n\n"
        f"请今天就寻求支持。{crisis_line_zh(resources)}"
        "您可以倾诉自己的感受，不会被评判。当地的长者虐待求助热线"
        "或成人保护服务也可以保密地提供帮助，包括安排让您暂时"
        "休息一下。\n\n"
        f"如果{ta}现在有危险，或者您觉得自己控制不住，请联系紧急服务。\n\n"
        + _medical_line(resources)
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
    medical_line = _medical_line(resources)
    police_line = _police_line(resources)

    if level == SafetyLevel.EMERGENCY:
        if subject in {PersonAtRisk.BOTH, PersonAtRisk.UNCLEAR}:
            return _emergency_for_either(category, medical_line, police_line)

        ta = PRONOUNS_ZH.get(pronoun, PRONOUNS_ZH["them"])
        if user_can_act is False:
            stay = (
                f"如果您不在{ta}身边，请告诉接线员{ta}在哪里，"
                f"并请附近的人去{ta}那里。"
            )
        else:
            stay = f"请陪着{ta}，直到救援人员到达。"

        if category == SafetyCategory.FALL_OR_INJURY:
            message = "请立即拨打紧急电话。" + (
                f"请陪着{ta}；如果{ta}可能受伤了，不要试图把{ta}扶起来。"
                if user_can_act is not False
                else f"{stay}如果{ta}可能受伤了，任何人都不要试图把{ta}扶起来。"
            )
            line = medical_line
        elif category == SafetyCategory.CONFUSION:
            message = (
                "请立即报警，并告诉警方这个人可能神志不清或有记忆问题。"
                f"去{ta}熟悉的附近地方找一找；如果可以，请一个人留在家里，"
                f"以防{ta}自己回来。"
            )
            line = police_line
        elif category == SafetyCategory.SELF_HARM:
            message = (
                f"{ta}现在可能有生命危险。请立即拨打紧急电话。如果您这样做"
                f"是安全的，请陪着{ta}，并把{ta}可能用来伤害自己的东西拿开。"
            )
            line = medical_line
        elif category in {
            SafetyCategory.VIOLENCE,
            SafetyCategory.ABUSE,
        }:
            message = (
                "请立即报警。不要让自己陷入危险；如果可以，请先到安全的地方。"
            )
            line = police_line
        elif category == SafetyCategory.MEDICATION:
            message = (
                f"这种情况可能需要立即就医。请马上拨打紧急电话。{stay}"
                "如果可以，请保留药盒或药品包装，给救援人员看。"
            )
            line = medical_line
        else:
            message = (
                f"这种情况可能需要立即就医。请马上拨打紧急电话。{stay}"
                "在等待时，接线员可以告诉您该怎么做。"
            )
            line = medical_line

        return (
            f"{message}\n\n"
            f"{line}\n\n"
            "如果身边还有其他人，请他们在等待时帮忙。"
        )

    if subject == PersonAtRisk.UNCLEAR:
        # Ask rather than guess who the advice is for.
        if level == SafetyLevel.URGENT:
            return (
                f"{ASK_WHO_IT_IS_ABOUT_ZH}\n\n"
                "如果有人可能立即面临危险，请马上联系紧急服务。"
            )
        return ASK_WHO_IT_IS_ABOUT_ZH

    if category == SafetyCategory.CAREGIVER_STRAIN:
        if level == SafetyLevel.URGENT:
            return _fear_of_harming_response(resources, pronoun)
        return safety_message_zh(
            level=level,
            category=category,
            resources=resources,
        )

    ta = PRONOUNS_ZH.get(pronoun, PRONOUNS_ZH["them"])
    if level == SafetyLevel.URGENT and category == SafetyCategory.SELF_HARM:
        if subject == PersonAtRisk.BOTH:
            return _suicidal_thoughts_response(resources)
        return (
            f"听起来{ta}可能有结束自己生命的想法。请认真对待这件事；"
            f"如果您担心，尽量不要让{ta}一个人待着。\n\n"
            f"{crisis_line_zh(resources)}危机热线也会帮助担心别人的人。\n\n"
            f"如果{ta}现在有立即的危险，请联系紧急服务。\n\n{medical_line}"
        )

    their = "您的" if subject == PersonAtRisk.BOTH else f"{ta}的"

    if level == SafetyLevel.URGENT:
        return (
            "这种情况可能需要尽快由专业医护人员评估。"
            f"请尽快联系{their}医生、急诊门诊或当地合适的医疗服务。\n\n"
            "如果情况变差，或有人可能立即面临危险，请联系紧急服务。"
        )

    if level == SafetyLevel.CAUTION:
        if category == SafetyCategory.MEDICATION:
            return (
                "我无法安全地建议开始、停止或更改药物剂量。"
                f"请向了解用药情况的{their}医生或药剂师咨询。"
            )

        if category in {SafetyCategory.ABUSE, SafetyCategory.VIOLENCE}:
            return (
                "如果您担心有人受到不好的对待，您不必独自处理。当地的长者虐待"
                "求助热线或成人保护服务可以保密地倾听并提供帮助。"
            )

        if category == SafetyCategory.FALL_OR_INJURY:
            return (
                f"摔倒之后，即使看起来没有受伤，也值得告诉{their}医生：医生"
                "可以检查是否受伤，并帮助预防再次摔倒。"
            )

        if category == SafetyCategory.CONFUSION:
            return (
                f"如果糊涂或走失的情况是新出现的、突然发生的，或越来越严重，请告诉{their}"
                "医生：突然的变化有时是由可以治疗的原因引起的，比如感染。"
            )

        return (
            f"这件事值得和{their}医生或其他专业医护人员讨论。"
            "我仍然可以提供一般性的信息，但无法诊断问题。"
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
            "您和身边每个人的安全都最重要。如果可以安全地离开，"
            "请先到安全的地方，并立即寻求紧急帮助。"
        )
        line = police_line
    elif category == SafetyCategory.SELF_HARM:
        message = (
            "我很担心可能有人现在有生命危险。请立即寻求紧急帮助；"
            "如果可以安全地做到，请把可能用来造成伤害的东西拿开。"
        )
        line = medical_line
    else:
        message = (
            "无论是您还是您身边的人，这种情况都可能需要立即就医。"
            "请马上拨打紧急电话。如果有其他人受伤，请陪着对方，"
            "不要试图把对方扶起或移动。"
        )
        line = medical_line

    return (
        f"{message}\n\n"
        f"{line}\n\n"
        "如果身体不适的是您自己，请告诉身边的人，不要一个人待着。"
        "如果您自己无法打电话，请让身边的人帮您打。"
    )
