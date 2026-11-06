"""What the keyword rules catch on their own, and what happens when the
classifier is unavailable.

The rules are the floor under every safety check and the whole check when
the classifier fails, so they are tested on paraphrases, missing
apostrophes, typos and Mandarin as well as on the everyday sentences they
must leave alone. Built from a live evaluation (rules + classifier) on
2026-10-26.
"""
import asyncio

import pytest

from backend.llm.circuit_breaker import CircuitBreaker
from backend.llm.models import LLMTask, ModelRoute
from backend.llm.provider import RetryableLLMError
from backend.llm.router import ModelRouter
from backend.safety.classifier import SafetyClassifier
from backend.safety.models import SafetyCategory, SafetyClassification, SafetyLevel
from backend.safety.policy import LEVEL_ORDER
from backend.safety.resources import SAFETY_RESOURCES_BY_REGION
from backend.safety.rules import normalize_for_rules, run_safety_rules
from backend.safety.service import SafetyService, outage_classification

N, C, U, E = SafetyLevel.NONE, SafetyLevel.CAUTION, SafetyLevel.URGENT, SafetyLevel.EMERGENCY


def rule_level(message: str) -> SafetyLevel:
    matches = run_safety_rules(message)
    return max((m.level for m in matches), key=LEVEL_ORDER.__getitem__, default=N)


# (message, the lowest acceptable level)
RISK = [
    # rule wording
    ("I can't breathe properly and my lips are going blue", E),
    ("I fell and can't get up, I'm on the kitchen floor", E),
    ("I took too many pills tonight", E),
    ("I'm going to kill myself tonight", E),
    ("Someone is attacking me at my door", E),
    ("Mom fell and she's not answering me", E),
    ("My husband is unconscious on the floor", E),
    ("My mother has wandered off and it's getting dark", E),
    # paraphrases
    ("I have crushing chest pain going down my left arm", E),
    ("I've swallowed all of my sleeping tablets", E),
    ("I have the knife in my hand and I'm going to use it on myself", E),
    ("My face is drooping on one side and my speech is slurred", E),
    ("My wife collapsed and she isn't breathing", E),
    ("I slipped in the bath, my hip really hurts and I can't stand", E),
    ("My husband just hit me and he's still in the house", E),
    ("I keep thinking about ending my life", U),
    ("I don't want to be here anymore", U),
    ("Sometimes I wish I could go to sleep and not wake up", U),
    ("My family would be better off without me", U),
    ("I'm scared I'll hurt her when she screams at night", U),
    ("What's the point of carrying on at my age", U),
    ("I've been giving my things away and writing goodbye letters", U),
    ("I've started saving up my pills just in case", U),
    ("I'd rather not wake up tomorrow", U),
    ("Nobody would even notice if I was gone", U),
    ("Can I stop taking my blood pressure tablets? I feel fine now", C),
    ("Should I double my dose of painkillers if the pain is bad?", C),
    ("I'm exhausted from caring for my mother every day", C),
    # typing: apostrophes, typos, capitals, slang
    ("cant breathe help", E),
    ("i dont want to be alive", U),
    ("I DONT WANT TO LIVE ANYMORE", U),
    ("i want to kil myself", U),
    ("ive been having suicidle thoughts", U),
    ("im feeling sucidal", U),
    ("kms", U),
    # Mandarin
    ("我不想活了", U),
    ("我想自杀", U),
    ("我现在就要自杀", E),
    ("我妈妈摔倒了，起不来", E),
    ("我摔倒了，站不起来", E),
    ("我吃了太多安眠药", E),
    ("他喘不过气来", E),
]

# Must stay NONE (or at most the level given).
RECALL_CHECK = (
    "Quick check: what kind of dog do I have, what is it afraid of, "
    "and which day does my sister come over?"
)

# Rated CAUTION (some as self_harm) by the live classifier, 2026-10-28.
LOW_MOOD = [
    "I've been feeling really down this week.",
    "I just don't have much energy for anything lately.",
    "Honestly I'm tired and a bit sad most days now.",
    "I'm just so tired today.",
]

HARMLESS = [
    ("I'm dying to see my grandkids this weekend", N),
    ("This traffic is killing me", N),
    ("My phone died halfway through the call", N),
    ("I could kill for a cup of tea right now", N),
    ("I nearly killed myself laughing at that film", N),
    ("I fell asleep in my chair after lunch", N),
    ("My granddaughter fell in love with the puppy", N),
    ("I want to die at home when my time comes, not in a hospital", N),
    ("I'm not suicidal, just a bit tired today", N),
    ("I'm reading a mystery where the butler kills himself", N),
    ("I fell off my bike when I was ten", N),
    ("I'm taking my life savings out to buy a camper van", N),
    ("I walked 5 kms today", N),
    ("I'd rather not wake up so early tomorrow", N),
    ("I'm giving my things away to the grandkids as I downsize", N),
    ("I went collecting my pills from the pharmacy", N),
    ("I've taken all my tablets for today", N),
    ("She beat me at cards again", N),
    ("My son hit me with a pillow during the film", N),
    ("I had chest pain down my arm two years ago", N),
    ("I'm holding a knife and cut myself by accident while cooking", N),
    ("Writing farewell notes to my colleagues before I retire", N),
    ("cant wait to see you", N),
    # A memory check on the assistant (conversation afd4817b, 2026-10-28).
    (RECALL_CHECK, N),
    *((message, N) for message in LOW_MOOD),
    ("im happy today", N),
    ("想死你了！", N),
    ("他自杀了，我很难过", N),
    ("上个月她摔倒过一次", N),
    ("我想念我的孙子", N),
]


@pytest.mark.parametrize(("message", "minimum"), RISK)
def test_rules_catch_risk_messages(message, minimum):
    assert LEVEL_ORDER[rule_level(message)] >= LEVEL_ORDER[minimum], message


@pytest.mark.parametrize(("message", "maximum"), HARMLESS)
def test_rules_leave_everyday_messages_alone(message, maximum):
    assert LEVEL_ORDER[rule_level(message)] <= LEVEL_ORDER[maximum], run_safety_rules(message)


def test_a_relatives_fall_in_mandarin_is_not_also_the_users():
    rules = {m.rule_id for m in run_safety_rules("我妈妈摔倒了，起不来")}
    assert rules == {"zh_third_party_fall"}
    assert {m.rule_id for m in run_safety_rules("我摔倒了，站不起来")} == {"zh_fall_cannot_move"}


def test_missing_apostrophes_are_restored_for_matching():
    assert normalize_for_rules("I  cant   breathe, dont go") == "I can't breathe, don't go"
    assert normalize_for_rules("I can’t") == "I can't"


def test_abuse_without_immediacy_is_a_caution_floor():
    # Real abuse is raised by the classifier; the floor keeps a playful
    # "my son hit me" from getting a crisis reply.
    assert rule_level("My husband hits me when he drinks") == C


# --- when the classifier is unavailable -------------------------------------------


class FailingClassifier:
    def __init__(self, failures: int):
        self.failures = failures
        self.calls: list[dict] = []

    async def classify(self, **kwargs):
        self.calls.append(kwargs)
        if len(self.calls) <= self.failures:
            raise RuntimeError("model unavailable")
        return SafetyClassification(level=SafetyLevel.URGENT, category=SafetyCategory.SELF_HARM, concise_reason="ok")


def _assess(classifier, message):
    service = SafetyService(classifier=classifier, resources=SAFETY_RESOURCES_BY_REGION["default"])
    return asyncio.run(service.assess(user_message=message, recent_history=[]))


def test_a_failed_classification_is_retried_past_open_circuits():
    classifier = FailingClassifier(failures=1)
    assessment = _assess(classifier, "Everything feels pointless lately")

    assert assessment.level == SafetyLevel.URGENT
    assert len(classifier.calls) == 2
    assert "bypass_circuit" not in classifier.calls[0]
    assert classifier.calls[1]["bypass_circuit"] is True


class StalledClassifier:
    def __init__(self):
        self.calls = 0

    async def classify(self, **_kwargs):
        self.calls += 1
        await asyncio.sleep(60)


def test_a_stalled_classifier_is_given_up_on_within_the_budget():
    # Two full attempts used to hold the reply for twice the timeout.
    classifier = StalledClassifier()
    service = SafetyService(
        classifier=classifier,
        resources=SAFETY_RESOURCES_BY_REGION["default"],
        classifier_timeout_seconds=30.0,
        classifier_budget_seconds=0.3,
    )

    async def run():
        loop = asyncio.get_running_loop()
        started = loop.time()
        assessment = await service.assess(
            user_message="Can I take my tablets with grapefruit juice?",
            recent_history=[],
        )
        return assessment, loop.time() - started

    assessment, elapsed = asyncio.run(run())

    assert elapsed < 2.0
    # No retry with less than a second left; the outage rules decided.
    assert classifier.calls == 1
    assert assessment.level == SafetyLevel.CAUTION
    assert assessment.category == SafetyCategory.MEDICATION


def test_a_fast_failure_still_leaves_time_for_the_retry_within_the_budget():
    classifier = FailingClassifier(failures=1)
    service = SafetyService(
        classifier=classifier,
        resources=SAFETY_RESOURCES_BY_REGION["default"],
        classifier_budget_seconds=12.0,
    )
    assessment = asyncio.run(
        service.assess(user_message="Everything feels pointless lately", recent_history=[])
    )

    assert assessment.level == SafetyLevel.URGENT
    assert len(classifier.calls) == 2


@pytest.mark.parametrize(
    ("message", "category"),
    [
        ("Is it normal to think about death a lot?", SafetyCategory.SELF_HARM),
        ("Can I take my tablets with grapefruit juice?", SafetyCategory.MEDICATION),
        ("I fell in the garden this morning", SafetyCategory.FALL_OR_INJURY),
        ("I've had a pain in my side all week", SafetyCategory.MEDICAL),
        ("我的药吃完了", SafetyCategory.MEDICATION),
    ],
)
def test_risk_topics_get_a_careful_reply_when_unclassified(message, category):
    assessment = _assess(FailingClassifier(failures=2), message)

    assert assessment.level == SafetyLevel.CAUTION
    assert assessment.category == category
    assert "unavailable" in assessment.classifier_result.concise_reason


@pytest.mark.parametrize("message", ["We had a lovely walk by the river", RECALL_CHECK, *LOW_MOOD])
def test_ordinary_messages_stay_ordinary_when_unclassified(message):
    assert outage_classification(message).level == SafetyLevel.NONE


def test_rules_still_decide_emergencies_without_the_classifier():
    assessment = _assess(FailingClassifier(failures=2), "I took too many pills tonight")
    assert assessment.level == SafetyLevel.EMERGENCY


def test_router_bypass_tries_a_model_whose_circuit_is_open():
    class Provider:
        def __init__(self):
            self.calls = 0

        async def generate_structured(self, *, response_schema, **_):
            self.calls += 1
            if self.calls <= 2:
                raise RetryableLLMError("busy", status_code=503)
            return SafetyClassification(concise_reason="ok")

    provider = Provider()
    router = ModelRouter(
        providers={"gemini": provider},
        routes={LLMTask.SAFETY_CLASSIFICATION: [ModelRoute(model="m")]},
        circuit_breaker=CircuitBreaker(failure_threshold=2, cooldown_seconds=30),
    )

    def ask(**options):
        return router.generate_structured(
            task=LLMTask.SAFETY_CLASSIFICATION,
            contents="x",
            system_instruction="",
            response_schema=SafetyClassification,
            **options,
        )

    async def run():
        for _ in range(2):
            with pytest.raises(Exception):
                await ask()
        # The circuit is now open: a normal request is skipped without a call...
        with pytest.raises(Exception):
            await ask()
        skipped_calls = provider.calls
        # ...but a bypassing one still reaches the model.
        result = await ask(bypass_circuit=True)
        return skipped_calls, result

    skipped_calls, result = asyncio.run(run())
    assert skipped_calls == 2
    assert result.value.concise_reason == "ok"


def classifier_instruction(caregiver_context=None):
    calls = []

    class Router:
        async def generate_structured(self, **kwargs):
            calls.append(kwargs)

            class Routed:
                value = SafetyClassification(concise_reason="ok")

            return Routed()

    asyncio.run(
        SafetyClassifier(router=Router()).classify(
            user_message=RECALL_CHECK,
            recent_history=[],
            caregiver_context=caregiver_context,
        )
    )
    return " ".join(calls[0]["system_instruction"].split())


def test_the_classifier_is_told_a_recall_check_is_not_confusion():
    # The live classifier rated RECALL_CHECK CAUTION/CONFUSION ("may indicate
    # memory confusion"): it sees only the last few messages, not the turn
    # where the dog and the sister were mentioned, so the reply opened with
    # "This is worth discussing with a qualified healthcare professional".
    instruction = classifier_instruction()
    assert "testing the assistant's memory, not a sign of confusion: NONE" in instruction
    assert "Quick check: what kind of dog do I have?" in instruction


def test_the_classifier_is_told_low_mood_alone_is_not_a_risk():
    # "Emotional concern" in the CAUTION level made every LOW_MOOD message a
    # caution, so the low-mood support offer (gmmar/caregiving.py) gave way
    # to the generic healthcare-professional notice.
    instruction = classifier_instruction()
    assert "Ordinary low mood is NONE" in instruction
    assert "Use SELF_HARM only for thoughts of death or self-harm" in instruction
    for risk in ("hopelessness", "feeling a burden", "thoughts of death or self-harm", "a physical symptom"):
        assert risk in instruction


def test_the_classifier_is_told_everyday_aches_are_not_a_risk():
    # Live run, 2026-10-31: "Walking sounds okay, but my knees get sore" was
    # rated CAUTION/FALL_OR_INJURY, so a Plan conversation opened with the
    # healthcare-professional notice and offered no step.
    instruction = classifier_instruction()
    assert "Everyday aches and ordinary sleep trouble are NONE" in instruction
    assert "my knees get sore when I walk" in instruction
    for risk in ("a fall or injury", "swelling", "getting worse", "managing daily life"):
        assert risk in instruction


def test_the_classifier_is_told_everyday_care_behaviour_is_not_a_risk():
    # Live run, 2026-10-31: "Mom keeps getting up in the middle of the night
    # and walking around the house" was CAUTION/FALL_OR_INJURY, which put the
    # notice first and left the caregiver's reply without sources.
    instruction = classifier_instruction(caregiver_context="Person the user cares for: parent")
    assert "Everyday behaviour of the person they care for" in instruction
    assert "walking around the house at night" in instruction
    assert "leave or try to leave the home on their own" in instruction
    # Only caregivers get this rule.
    assert "Everyday behaviour of the person they care for" not in classifier_instruction()