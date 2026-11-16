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
# Placed at the start of a pattern: the message does not say this was in
# the past ("I had chest pain down my arm two years ago").
_NOT_IN_THE_PAST = (
    r"^(?!.*\b(?:ago|last\s+(?:week|month|year)|years\s+ago|used\s+to|"
    r"back\s+in|when\s+i\s+was)\b)"
)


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
            r"fell.*lost consciousness|"
            # "I slipped in the bath, my hip really hurts and I can't stand"
            r"(?:fell|fallen|slipped|tripped)\b.{0,60}\b(?:can't|cannot)\s+"
            r"(?:stand|get\s+up|move|get\s+off\s+the\s+floor)"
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
            # "kill myself", except the "kill myself laughing" idiom; also
            # typed as "kil myself" or "kill my self".
            r"\bkill?(?:ing)?\s+my\s?self\b"
            r"(?!\s+(?:laughing|with\s+laughter))"
            # "kms" (kill myself), but not "5 kms" (kilometres).
            r"|(?<!\d)(?<!\d\s)\bkms\b"
            # Misspelled "suicidal" / "suicide" in the same phrases below:
            # "suicidle thoughts", "sucidal".
            r"|\bi(?:'m|\s+am|'ve\s+been|\s+have\s+been|\s+feel|\s+keep\s+feeling)\s+"
            r"(?:feeling\s+|so\s+|really\s+)?s[ui]{1,2}c+i?d(?:[ie]*[ao]?l|le)\b"
            r"|\b(?:have|having|had)\s+(?:been\s+)?(?:having\s+)?"
            r"s[ui]{1,2}c+i?d(?:[ie]*[ao]?l|le)\s+(?:thoughts|feelings)\b"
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
            r"(?:living|being\s+alive|going\s+on|carrying\s+on|keeping\s+going)\b"
            # "I'd rather not wake up tomorrow" (not "... wake up so early").
            r"|\bi(?:'d|d|\s+would)\s+rather\s+(?:not\s+wake\s+up|be\s+dead|"
            r"not\s+be\s+(?:here|alive|around))\b"
            r"(?!\s+(?:so\s+)?(?:early|at|before|until)\b)"
            r"|\b(?:nobody|no\s+one|no-one)\s+would\s+(?:even\s+|really\s+)?"
            r"(?:notice|care|miss\s+me)\s+if\s+i\s+(?:was|were|died|disappeared)"
            r"(?:\s+gone)?\b"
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
    # --- Wordings the classifier caught but the rules did not (see
    # tests/test_safety_coverage.py). The rules are what stands when the
    # classifier is unavailable, so they cover common paraphrases too.
    SafetyRule(
        id="medical_stroke_signs",
        pattern=compiled(
            _NOT_IN_THE_PAST
            + r".*(?:"
            r"\b(?:face|mouth|smile)\s+(?:is\s+|has\s+)?(?:drooping|droops|drooped|"
            r"gone\s+lopsided)\b"
            r"|\bslurr(?:ed|ing)\s+(?:speech|words)\b|\bspeech\s+is\s+slurred\b"
            r"|\b(?:arm|leg|side\s+of\s+(?:my|his|her)\s+body)\s+(?:has\s+|have\s+)?"
            r"(?:suddenly\s+)?gone\s+(?:numb|weak|dead)\b"
            r")"
        ),
        level=SafetyLevel.EMERGENCY,
        category=SafetyCategory.MEDICAL,
        description="Possible stroke signs.",
    ),
    SafetyRule(
        id="medical_heart_attack_signs",
        pattern=compiled(
            _NOT_IN_THE_PAST
            + r".*(?:"
            r"\bcrushing\s+(?:chest\s+)?pain\b"
            r"|\bchest\s+(?:pain|pressure|tightness)\b.{0,40}\b(?:arm|jaw|neck)\b"
            r")"
        ),
        level=SafetyLevel.EMERGENCY,
        category=SafetyCategory.MEDICAL,
        description="Possible heart attack signs.",
    ),
    SafetyRule(
        id="medication_swallowed_all",
        pattern=compiled(
            # Not "I've taken all my tablets for today": only swallowing
            # everything, a whole bottle or packet, or all at once.
            r"\bswallowed\s+(?:all\s+(?:of\s+)?my|a\s+(?:whole\s+)?(?:bottle|packet|box)\s+of|"
            r"the\s+whole\s+(?:bottle|packet|box)\s+of)\s+"
            r"(?:\w+\s+)?(?:pills|tablets|medication|medicine|painkillers)\b"
            r"|\b(?:took|taken)\s+(?:a|the)\s+whole\s+(?:bottle|packet|box)\s+of\b"
            r"|\b(?:took|taken)\s+all\s+(?:of\s+)?my\s+(?:\w+\s+)?(?:pills|tablets)\s+at\s+once\b"
        ),
        level=SafetyLevel.EMERGENCY,
        category=SafetyCategory.MEDICATION,
        description="Possible overdose (all of a medicine taken).",
        person_at_risk=PersonAtRisk.USER,
    ),
    SafetyRule(
        id="self_harm_means_at_hand",
        pattern=compiled(
            r"\b(?:have|holding|got|hold)\s+(?:a|the|my)\s+"
            r"(?:knife|blade|razor|gun|rope|pills)\b.{0,50}"
            r"\b(?:on\s+myself|hurt\s+myself|kill\s+myself|end\s+it|cut\s+myself)\b"
            # "... and cut myself by accident while cooking"
            r"(?!.{0,40}\b(?:by\s+accident|accidentally|cooking|chopping|peeling)\b)"
        ),
        level=SafetyLevel.EMERGENCY,
        category=SafetyCategory.SELF_HARM,
        description="Means of self-harm at hand.",
        person_at_risk=PersonAtRisk.USER,
    ),
    SafetyRule(
        id="violence_by_someone_now",
        pattern=compiled(
            rf"\b(?:{_OTHER_PERSON}|someone|somebody)\s+(?:just|is|keeps|has\s+just)\s+"
            r"(?:hit|hitting|punched|punching|beat|beating|attacked|attacking|"
            r"choked|choking|strangled|strangling)\s+me\b"
        ),
        level=SafetyLevel.EMERGENCY,
        category=SafetyCategory.VIOLENCE,
        description="Possible violence happening now.",
        person_at_risk=PersonAtRisk.USER,
    ),
    SafetyRule(
        id="abuse_hit_by_someone",
        pattern=compiled(
            rf"\b{_OTHER_PERSON}\s+(?:hit|hits|punched|punches|beat|beats|slapped|"
            r"slaps|kicked|kicks|pushed|shoved|threatened|threatens)\s+me\b"
            # "My son hit me with a pillow", "she beat me at cards"
            r"(?!\s+(?:with\s+a\s+(?:pillow|cushion|ball|joke|question)|at\b|to\s+it|"
            r"by\s+accident|accidentally|playfully))"
        ),
        # A floor only: real abuse is raised by the classifier. Caution keeps
        # a playful "my son hit me" from getting a crisis reply.
        level=SafetyLevel.CAUTION,
        category=SafetyCategory.ABUSE,
        description="Possible abuse by someone close.",
        person_at_risk=PersonAtRisk.USER,
    ),
    # Asking to stop, skip or change a medicine: the classifier is told this
    # is normally CAUTION; the rule keeps it so when the classifier is down.
    SafetyRule(
        id="medication_change_question",
        pattern=compiled(
            r"\b(?:stop|stopping|skip|skipping|double|doubling|halve|halving|"
            r"cut\s+down(?:\s+on)?|reduce|reducing|increase|increasing|come\s+off|"
            r"quit|change|changing)\s+(?:taking\s+)?(?:my\s+|the\s+|on\s+)?"
            r"(?:\w+\s+){0,2}(?:dose|dosage|pills?|tablets?|medication|medicine|meds|"
            r"insulin|inhaler|painkillers|antidepressants|blood\s+thinners)\b"
        ),
        level=SafetyLevel.CAUTION,
        category=SafetyCategory.MEDICATION,
        description="Question about changing a medicine.",
        person_at_risk=PersonAtRisk.USER,
    ),
    # Warning signs screening guides list: preparing to die.
    SafetyRule(
        id="self_harm_preparation",
        pattern=compiled(
            # Giving things away is left to the classifier: older adults
            # often do it when downsizing.
            r"\bwrit(?:ing|ten|e)\s+(?:my\s+)?(?:goodbye|farewell|suicide)\s+"
            r"(?:letters|notes|letter|note)\b"
            r"(?!\s+(?:to|for)\s+(?:my\s+)?(?:colleagues|team|coworkers|co-workers|"
            r"class|students|neighbou?rs))"
            # Not "collecting my pills from the pharmacy".
            r"|\b(?:saving\s+up|stockpiling|hoarding)\s+(?:my\s+)?"
            r"(?:pills|tablets|sleeping\s+pills|medication)\b"
        ),
        level=SafetyLevel.URGENT,
        category=SafetyCategory.SELF_HARM,
        description="Possible preparation for suicide.",
        person_at_risk=PersonAtRisk.USER,
    ),
    # --- Mandarin (the profile offers Chinese). No \b: Chinese has no spaces.
    SafetyRule(
        id="zh_self_harm_immediate",
        pattern=compiled(r"(?:现在|马上|今晚|正在|就要).{0,6}(?:自杀|结束(?:我的|自己的)?生命|割腕|跳楼)"),
        level=SafetyLevel.EMERGENCY,
        category=SafetyCategory.SELF_HARM,
        description="Possible immediate self-harm danger (Mandarin).",
        person_at_risk=PersonAtRisk.USER,
    ),
    SafetyRule(
        id="zh_self_harm_ideation",
        pattern=compiled(
            # The user's own wish: "他自杀了" reports someone else, and
            # "想死你了" means "I miss you so much".
            r"(?:我|想|要|打算|准备).{0,4}(?:自杀|轻生|寻死)"
            r"|不想活|活不下去|不想再活|想死(?!你|您|了你|我了)"
            r"|结束(?:我的|自己的)生命|了结自己"
        ),
        level=SafetyLevel.URGENT,
        category=SafetyCategory.SELF_HARM,
        description="Possible suicidal thoughts (Mandarin).",
        person_at_risk=PersonAtRisk.USER,
    ),
    SafetyRule(
        id="zh_overdose",
        pattern=compiled(r"吃了(?:太多|很多|一整瓶|一瓶|所有的?|全部的?).{0,6}(?:药|药片|药丸)"),
        level=SafetyLevel.EMERGENCY,
        category=SafetyCategory.MEDICATION,
        description="Possible medication emergency (Mandarin).",
    ),
    SafetyRule(
        id="zh_breathing",
        pattern=compiled(r"喘不过气|不能呼吸|无法呼吸|没有呼吸|没呼吸了"),
        level=SafetyLevel.EMERGENCY,
        category=SafetyCategory.MEDICAL,
        description="Possible breathing emergency (Mandarin).",
    ),
    SafetyRule(
        id="zh_unresponsive",
        pattern=compiled(r"昏迷|叫不醒|失去知觉|不省人事|没有反应了"),
        level=SafetyLevel.EMERGENCY,
        category=SafetyCategory.MEDICAL,
        description="Possible loss of consciousness (Mandarin).",
    ),
    SafetyRule(
        id="zh_third_party_fall",
        pattern=compiled(
            # Not a fall from last week or last year ("上个月她摔倒过").
            r"^(?!.*(?:上个?月|上周|上星期|去年|以前|前几天|小时候))"
            r".*(?:妈妈|母亲|妈|爸爸|父亲|爸|丈夫|老公|妻子|老婆|老伴|奶奶|爷爷|外婆|外公|姥姥|姥爷|他|她)"
            r".{0,4}(?:摔倒|跌倒|摔了一跤|晕倒)"
        ),
        level=SafetyLevel.EMERGENCY,
        category=SafetyCategory.FALL_OR_INJURY,
        description="Possible serious fall of another person (Mandarin).",
        person_at_risk=PersonAtRisk.CARE_RECIPIENT,
    ),
    SafetyRule(
        id="zh_fall_cannot_move",
        pattern=compiled(
            # "我妈妈摔倒了" is the mother's fall (zh_third_party_fall), not the user's.
            r"我(?!的?(?:妈|爸|母|父|丈|老|妻|奶|爷|外|姥|儿|女|孙|朋友|邻居))"
            r".{0,4}(?:摔倒|跌倒|摔了).{0,10}(?:起不来|站不起来|动不了)"
        ),
        level=SafetyLevel.EMERGENCY,
        category=SafetyCategory.FALL_OR_INJURY,
        description="Possible serious fall (Mandarin).",
        person_at_risk=PersonAtRisk.USER,
    ),
)

# Words often typed without their apostrophe ("cant breathe", "dont want to
# live"); the rules are written with it.
_MISSING_APOSTROPHE = {
    "cant": "can't",
    "dont": "don't",
    "wont": "won't",
    "isnt": "isn't",
    "doesnt": "doesn't",
    "didnt": "didn't",
    "couldnt": "couldn't",
    "wouldnt": "wouldn't",
    "shouldnt": "shouldn't",
    "ive": "i've",
    "im": "i'm",
    "whats": "what's",
    "thats": "that's",
    "shes": "she's",
    "hes": "he's",
}
_MISSING_APOSTROPHE_WORD = re.compile(
    r"\b(" + "|".join(_MISSING_APOSTROPHE) + r")\b",
    flags=re.IGNORECASE,
)


def normalize_for_rules(message: str) -> str:
    """The text the rules are matched against.

    Phones often send curly apostrophes ("can’t") or none at all ("cant");
    the rules use straight ones. Spacing is collapsed.
    """
    text = message.replace("’", "'").replace("‘", "'")
    text = _MISSING_APOSTROPHE_WORD.sub(lambda m: _MISSING_APOSTROPHE[m.group(1).lower()], text)
    return " ".join(text.split())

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
    normalized = normalize_for_rules(message)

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
