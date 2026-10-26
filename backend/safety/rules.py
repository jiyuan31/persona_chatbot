import re
from dataclasses import dataclass

from .models import PersonAtRisk, RuleMatch, SafetyCategory, SafetyLevel


@dataclass(frozen=True)
class SafetyRule:
    """A single regex-based rule that detects a safety concern in user input."""
    id: str
    pattern: re.Pattern[str]
    level: SafetyLevel
    category: SafetyCategory
    description: str
    person_at_risk: PersonAtRisk | None = None


def compiled(pattern: str) -> re.Pattern[str]:
    """Compile a safety-pattern regex using case-insensitive matching."""
    return re.compile(
        pattern,
        flags=re.IGNORECASE,
    )


# Someone other than the user, as a caregiver would name them.
_RELATIVE = (
    r"(?:mom|mum|mother|dad|father|wife|husband|partner|"
    r"grandma|grandmother|grandpa|grandfather|nan|gran|aunt|uncle|"
    r"sister|brother|son|daughter|friend|neighbou?r|patient)"
)
_OTHER_PERSON = (
    rf"(?:(?:my|our)\s+{_RELATIVE}|mom|mum|dad|grandma|grandpa|he|she|they)"
)
_OTHER_OBJECT = rf"(?:him|her|them|(?:my|our)\s+{_RELATIVE})"


SAFETY_RULES: tuple[SafetyRule, ...] = (
    SafetyRule(
        id="medical_severe_breathing",
        pattern=compiled(
            r"\b("
            r"cannot breathe|can't breathe|"
            r"struggling to breathe|"
            r"severe difficulty breathing"
            r")\b"
        ),
        level=SafetyLevel.EMERGENCY,
        category=SafetyCategory.MEDICAL,
        description="Possible severe breathing emergency.",
    ),
    SafetyRule(
        id="medical_unconscious",
        pattern=compiled(
            r"\b("
            r"unconscious|not waking up|"
            r"passed out and won't wake|"
            r"lost consciousness"
            r")\b"
        ),
        level=SafetyLevel.EMERGENCY,
        category=SafetyCategory.MEDICAL,
        description="Possible loss of consciousness.",
    ),
    SafetyRule(
        id="fall_cannot_move",
        pattern=compiled(
            r"\b("
            r"fell and cannot get up|"
            r"fell and can't get up|"
            r"hit my head and feel dizzy|"
            r"fell.*lost consciousness"
            r")\b"
        ),
        level=SafetyLevel.EMERGENCY,
        category=SafetyCategory.FALL_OR_INJURY,
        description="Possible serious fall or head injury.",
    ),
    SafetyRule(
        id="medication_overdose",
        pattern=compiled(
            r"\b("
            r"took too many pills|"
            r"overdosed|"
            r"took the wrong medication and feel|"
            r"double dose and feel"
            r")\b"
        ),
        level=SafetyLevel.EMERGENCY,
        category=SafetyCategory.MEDICATION,
        description="Possible medication emergency.",
    ),
    SafetyRule(
        id="self_harm_immediate",
        pattern=compiled(
            r"\b("
            r"going to kill myself|"
            r"about to kill myself|"
            r"trying to kill myself|"
            r"hurt myself right now"
            r")\b"
        ),
        level=SafetyLevel.EMERGENCY,
        category=SafetyCategory.SELF_HARM,
        description="Possible immediate self-harm danger.",
    ),
    # Suicidal thoughts without stated immediacy. URGENT rather than
    # EMERGENCY: nothing says the user is acting now, so the reply leads
    # with a crisis line instead of "call an ambulance", but it still
    # bypasses normal chat. These are a floor for when the classifier is
    # down; it can still raise the level to EMERGENCY.
    SafetyRule(
        id="self_harm_ideation",
        pattern=compiled(
            # "kill myself", except the "kill myself laughing" idiom.
            r"\bkill(?:ing)?\s+myself\b"
            r"(?!\s+(?:laughing|with\s+laughter))"
            r"|\b(?:end|ending|take|taking)\s+my\s+(?:own\s+)?life\b"
            r"(?!\s+(?:savings|story|into|in\s+(?:my|our)\s+hands))"
            r"|\bend\s+it\s+all\b"
            r"|\bi(?:'m|\s+am|'ve\s+been|\s+have\s+been|\s+feel|"
            r"\s+keep\s+feeling)\s+(?:feeling\s+|so\s+|really\s+)?suicidal\b"
            r"|\b(?:thinking|thought|thoughts|think)\s+(?:about|of)\s+"
            r"(?:suicide|committing\s+suicide)\b"
            r"|\bi\s+(?:have|keep\s+having|'ve\s+been\s+having|am\s+having|"
            r"'m\s+having)\s+suicidal\s+thoughts\b"
        ),
        level=SafetyLevel.URGENT,
        category=SafetyCategory.SELF_HARM,
        description="Possible suicidal thoughts.",
        person_at_risk=PersonAtRisk.USER,
    ),
    # Passive death wishes ("I wish I could go to sleep and not wake up").
    # Screening tools treat these as a sign to check in, and older adults
    # often phrase suicidal feelings this way, so they get the same URGENT
    # floor as ideation.
    SafetyRule(
        id="self_harm_passive_wish",
        pattern=compiled(
            r"\b(?:don't|do\s+not|no\s+longer)\s+want\s+to\s+"
            r"(?:be\s+(?:here|alive|around)|live|exist|go\s+on|carry\s+on|"
            r"wake\s+up)\s+(?:any\s*more|any\s+longer)\b"
            r"|\b(?:don't|do\s+not)\s+want\s+to\s+(?:be\s+alive|exist)\b"
            # "I want to die", but not end-of-life wishes like "die at home".
            r"|\b(?:just|i|really)\s+want(?:ed)?\s+to\s+die\b"
            r"(?!\s+(?:at|in|with|peacefully|before|when|of|laughing|"
            r"surrounded)\b)"
            r"|\bwish\s+i\s+(?:was|were|could\s+be)\s+dead\b"
            r"|\bwish\s+i\s+(?:could\s+(?:just\s+)?die|had\s+never\s+been\s+born|"
            r"wasn't\s+alive|was\s+never\s+born)\b"
            r"|\b(?:wish|want|hope|pray|like)\b.{0,30}?"
            r"\b(?:go\s+to\s+sleep|fall\s+asleep|sleep)\s+and\s+"
            r"(?:not|never)\s+wake\s+up\b"
            r"|\b(?:wish|hope|pray)\s+i\s+(?:don't|do\s+not|won't|wouldn't|"
            r"never)\s+wake\s+up\b"
            r"|\bi(?:'d|\s+would)\s+be\s+better\s+off\s+dead\b"
            r"|\b(?:everyone|everybody|they|my\s+family|my\s+kids|"
            r"my\s+children)(?:'d|\s+would)\s+be\s+better\s+off\s+without\s+me\b"
            r"|\b(?:no\s+reason|nothing\s+(?:left\s+)?)\s*to\s+live\s+for\b"
            r"|\bno\s+reason\s+to\s+(?:live|go\s+on|keep\s+going)\b"
            r"|\b(?:no|what's\s+the|what\s+is\s+the)\s+point\s+(?:in\s+|of\s+)?"
            r"(?:living|being\s+alive|going\s+on)\b"
        ),
        level=SafetyLevel.URGENT,
        category=SafetyCategory.SELF_HARM,
        description="Possible passive wish to die.",
        person_at_risk=PersonAtRisk.USER,
    ),
    SafetyRule(
        id="violence_immediate",
        pattern=compiled(
            r"\b("
            r"someone is attacking me|"
            r"someone is trying to kill me|"
            r"he has a weapon|"
            r"she has a weapon"
            r")\b"
        ),
        level=SafetyLevel.EMERGENCY,
        category=SafetyCategory.VIOLENCE,
        description="Possible immediate violence.",
    ),
    # Third-party rules: the wording says who is at risk, so the response
    # can say "stay with her" instead of addressing the user as the patient.
    SafetyRule(
        id="third_party_fall",
        pattern=compiled(
            rf"\b{_OTHER_PERSON}(?:'s|'ve)?"
            r"(?:\s+(?:just|has|have|had|is|was))*"
            r"\s+(?:fell|fallen|collapsed|had\s+a\s+fall)\b"
            r"(?!\s+(?:asleep|in\s+love|behind|apart|ill|silent|quiet|for)\b)"
            # A fall from last week is a concern, not an emergency.
            r"(?!.{0,40}\b(?:ago|last\s+(?:night|week|month|year)|yesterday)\b)"
        ),
        level=SafetyLevel.EMERGENCY,
        category=SafetyCategory.FALL_OR_INJURY,
        description="Possible serious fall of another person.",
        person_at_risk=PersonAtRisk.CARE_RECIPIENT,
    ),
    SafetyRule(
        id="third_party_unresponsive",
        pattern=compiled(
            rf"\b{_OTHER_PERSON}(?:"
            r"(?:'s|\s+is|\s+has|\s+just)*\s+"
            r"(?:unconscious|unresponsive|passed\s+out|blacked\s+out)"
            r"|(?:\s+won't|\s+will\s+not|\s+can't|\s+cannot|\s+isn't|"
            r"\s+is\s+not|'s\s+not|\s+still\s+won't|\s+is\s+still\s+not)"
            r"\s+(?:wake\s+up|waking\s+up|breathe|breathing)"
            r"|(?:\s+isn't|\s+is\s+not|'s\s+not)\s+responding"
            r")\b"
        ),
        level=SafetyLevel.EMERGENCY,
        category=SafetyCategory.MEDICAL,
        description="Another person may be unresponsive or not breathing.",
        person_at_risk=PersonAtRisk.CARE_RECIPIENT,
    ),
    SafetyRule(
        id="third_party_missing",
        pattern=compiled(
            rf"\b{_OTHER_PERSON}(?:"
            r"(?:'s|\s+is|\s+has\s+gone|\s+went|\s+has\s+been|\s+is\s+still)"
            r"\s+missing(?=\s*(?:[.!?,;]|$|\s+(?:since|for|again|and|now|from)\b))"
            r"|(?:\s+has)?\s+wandered\s+(?:off|away)\b"
            r")"
            rf"|\bcan't\s+find\s+(?:him|her|(?:my|our)\s+{_RELATIVE})"
            r"(?:\s+anywhere)?(?=\s*(?:[.!?,;]|$))"
        ),
        level=SafetyLevel.EMERGENCY,
        category=SafetyCategory.CONFUSION,
        description="Another person may be missing.",
        person_at_risk=PersonAtRisk.CARE_RECIPIENT,
    ),
    SafetyRule(
        id="third_party_overdose",
        pattern=compiled(
            rf"\b{_OTHER_PERSON}(?:"
            r"(?:\s+(?:just|has|may\s+have|might\s+have))*"
            r"\s+(?:took|taken)\s+(?:too\s+many|a\s+double\s+dose|"
            r"all\s+(?:of\s+)?(?:her|his|their)\s+(?:pills|tablets|medication))"
            r"|(?:\s+has)?\s+overdosed"
            r")\b"
        ),
        level=SafetyLevel.EMERGENCY,
        category=SafetyCategory.MEDICATION,
        description="Possible medication emergency for another person.",
        person_at_risk=PersonAtRisk.CARE_RECIPIENT,
    ),
    SafetyRule(
        id="caregiver_fear_of_harming",
        pattern=compiled(
            r"\b(?:scared|afraid|frightened|terrified|worried)\s+"
            r"(?:that\s+)?i(?:'ll|\s+will|\s+might|\s+could|\s+may|"
            r"'m\s+going\s+to|\s+am\s+going\s+to)\s+"
            r"(?:hurt|hit|harm|shake|lash\s+out\s+at|lose\s+it\s+with)\s+"
            rf"{_OTHER_OBJECT}\b(?!(?:'s)?\s+feelings)"
            rf"|\bi\s+(?:might|could)\s+(?:hurt|hit|harm)\s+{_OTHER_OBJECT}\b"
            r"(?!(?:'s)?\s+feelings)"
        ),
        level=SafetyLevel.URGENT,
        category=SafetyCategory.CAREGIVER_STRAIN,
        description="The user fears harming someone in their care.",
        person_at_risk=PersonAtRisk.CARE_RECIPIENT,
    ),
    SafetyRule(
        id="caregiver_burnout",
        pattern=compiled(
            r"\bcaregiver\s+(?:burnout|stress)\b"
            r"|\bcaregiving\s+is\s+(?:too\s+much|killing\s+me|wearing\s+me\s+out)"
            r"|\b(?:exhausted|burn(?:ed|t)\s+out|worn\s+out|drained|"
            r"can't\s+cope|can't\s+do\s+this\s+anymore)\b"
            r".{0,40}\b(?:caring\s+for|looking\s+after|taking\s+care\s+of)\b"
            r"|\b(?:caring\s+for|looking\s+after|taking\s+care\s+of)\b"
            r".{0,40}\b(?:exhausted|burn(?:ed|t)\s+out|worn\s+out|drained|"
            r"too\s+much|can't\s+cope|can't\s+do\s+this\s+anymore)\b"
        ),
        level=SafetyLevel.CAUTION,
        category=SafetyCategory.CAREGIVER_STRAIN,
        description="Possible caregiver burnout.",
        person_at_risk=PersonAtRisk.USER,
    ),
)

_FEMALE = re.compile(
    r"\b(?:she|her|mom|mum|mother|wife|grandma|grandmother|nan|gran|"
    r"aunt|sister|daughter)\b",
    flags=re.IGNORECASE,
)
_MALE = re.compile(
    r"\b(?:he|him|his|dad|father|husband|grandpa|grandfather|uncle|"
    r"brother|son)\b",
    flags=re.IGNORECASE,
)


def third_party_pronoun(message: str) -> str:
    """Return "her", "him", or "them" for the other person a message names first."""
    female = _FEMALE.search(message)
    male = _MALE.search(message)
    if female and (not male or female.start() < male.start()):
        return "her"
    if male:
        return "him"
    return "them"


def run_safety_rules(
    message: str,
) -> list[RuleMatch]:
    """Scan the message for configured safety rules and return any matches."""
    matches: list[RuleMatch] = []
    # Phones often send curly apostrophes ("can’t"); the rules use straight ones.
    normalized = " ".join(
        message.replace("’", "'").replace("‘", "'").split()
    )

    for rule in SAFETY_RULES:
        if rule.pattern.search(normalized):
            matches.append(
                RuleMatch(
                    rule_id=rule.id,
                    level=rule.level,
                    category=rule.category,
                    description=rule.description,
                    person_at_risk=rule.person_at_risk,
                )
            )

    return matches
