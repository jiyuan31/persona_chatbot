"""Short, optional wellbeing questionnaires and how their answers are scored.

The user chooses whether to answer them, on the Wellbeing check-ins page;
nothing in a conversation asks for them. Each is short so it does not become
another chore (CareMirror, Shi et al. 2026, §6.1.2, §7.3.1), and a result is
never a diagnosis: it says in plain words what the answers suggest and, when
they suggest strain, where support can be found (§6.2.2, §7.1.2: visibility
should come with a way to respond). Scores are kept only for the user.

Instruments and terms of use (non-commercial, academic use):

- PHQ-4 (Kroenke et al., 2009) and GAD-7 (Spitzer et al., 2006): the PHQ
  screeners are free to use without permission (Pfizer). PHQ-4 is PHQ-2
  plus GAD-2. GAD-7 is offered only as a follow-up when the PHQ-4 anxiety
  items score 3 or more, since its first two items are GAD-2. PHQ-9 is not
  used: its self-harm item would need a crisis response protocol.
- Three-Item Loneliness Scale (Hughes, Waite, Hawkley & Cacioppo, 2004),
  derived from the R-UCLA Loneliness Scale. It is not officially named the
  "UCLA 3-item" scale. No published terms were found for the short form;
  the full UCLA scale needs no permission for non-profit research.
- Rapid Caregiver Well-Being Scale, Version 3.0 (Tebb, Berg-Weger & Rubio,
  2015): "This version 3.0 carries no copyright." Offered only to
  caregivers. Answer order is as on the Version 3.0 form (Frequently = 4,
  Usually = 5).
"""

from dataclasses import dataclass, field
from typing import Callable

# The answer scale of the PHQ and GAD screeners.
PHQ_OPTIONS = (
    ("Not at all", 0),
    ("Several days", 1),
    ("More than half the days", 2),
    ("Nearly every day", 3),
)
TILS_OPTIONS = (
    ("Hardly ever", 1),
    ("Some of the time", 2),
    ("Often", 3),
)
RCWBS_OPTIONS = (
    ("Rarely", 1),
    ("Occasionally", 2),
    ("Sometimes", 3),
    ("Frequently", 4),
    ("Usually", 5),
)

PAST_TWO_WEEKS = "Over the last 2 weeks, how often have you been bothered by the following problems?"


@dataclass(frozen=True)
class Section:
    prompt: str
    items: tuple[str, ...]


@dataclass(frozen=True)
class Band:
    """A score band as the page shows it: a plain label and a tone
    ("good", "mild" or "concern") for its colour. ``low``/``high`` are the
    band's total scores; None when the band comes from single items
    (R-CWBS), which the page then shows without a score meter."""

    key: str
    label: str
    tone: str
    low: int | None = None
    high: int | None = None


@dataclass(frozen=True)
class Result:
    total: int
    # Named parts of the score, such as PHQ-4's anxiety and depression items.
    subscores: dict[str, int]
    # A stable key for the score band ("none", "mild", ...).
    band: str
    # What the answers suggest, in plain words; never a diagnosis.
    summary: str
    # Whether to show where support can be found.
    support: bool
    # A questionnaire worth offering next, if any.
    follow_up: str | None = None
    # Items that stood out, in the user's terms (R-CWBS: needs not met).
    highlights: tuple[str, ...] = ()


@dataclass(frozen=True)
class Questionnaire:
    id: str
    title: str
    # One line on what it asks about.
    about: str
    sections: tuple[Section, ...]
    options: tuple[tuple[str, int], ...]
    # Days between suggested check-ins; None: only offered as a follow-up.
    every_days: int | None
    citation: str
    score: Callable[[list[int]], Result]
    bands: tuple[Band, ...]
    # About how long it takes, for the page.
    minutes: int
    caregivers_only: bool = False
    follow_up_only: bool = False
    items: tuple[str, ...] = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "items", tuple(item for section in self.sections for item in section.items))

    @property
    def values(self) -> set[int]:
        return {value for _, value in self.options}

    @property
    def score_range(self) -> tuple[int, int]:
        values = [value for _, value in self.options]
        return min(values) * len(self.items), max(values) * len(self.items)

    def band(self, key: str) -> Band:
        return next(band for band in self.bands if band.key == key)


NOT_A_DIAGNOSIS = "This is not a diagnosis."

def strain_bands(cuts: tuple[tuple[int, int], ...]) -> tuple[Band, ...]:
    """The four PHQ/GAD bands with plain labels, never clinical ones
    ("severe"), since the page is for the user."""
    keys = (("none", "Little", "good"), ("mild", "Some", "mild"), ("moderate", "A fair amount", "concern"),
            ("severe", "A lot", "concern"))
    return tuple(Band(key, label, tone, low, high) for (key, label, tone), (low, high) in zip(keys, cuts))


def _phq4_mostly(anxiety: int, depression: int) -> str:
    """Which half of PHQ-4 the score comes from: "worry", "low mood" or
    "both". A half at its screening cut-off (3 or more) counts first, so a
    result that offers the Worry questions never says "mostly low mood"."""
    if anxiety >= 3 and depression >= 3:
        return "both"
    if anxiety >= 3:
        return "worry"
    if depression >= 3:
        return "low mood"
    if anxiety != depression:
        return "worry" if anxiety > depression else "low mood"
    return "both"


def _score_phq4(answers: list[int]) -> Result:
    anxiety = answers[0] + answers[1]
    depression = answers[2] + answers[3]
    total = anxiety + depression
    # Say which half it is: "low mood or worry" alone left people expecting
    # the Worry questions after a score that came from the low-mood ones.
    mostly = _phq4_mostly(anxiety, depression)
    what = "both low mood and worry" if mostly == "both" else "low mood or worry"
    which = "" if mostly == "both" else f", mostly {mostly}"
    if total <= 2:
        band, summary = "none", "Your answers don’t suggest much low mood or worry over the last two weeks."
    elif total <= 5:
        band, summary = "mild", f"Your answers suggest some {what.removeprefix('both ')} over the last two weeks{which}."
    elif total <= 8:
        band, summary = "moderate", f"Your answers suggest you’ve been carrying a fair amount of {what}{which}."
    else:
        band, summary = "severe", f"Your answers suggest you’ve been carrying a lot of {what}{which}."
    support = total >= 6 or anxiety >= 3 or depression >= 3
    if support:
        summary += f" {NOT_A_DIAGNOSIS} It may help to talk it over with your doctor or someone you trust."
    return Result(
        total=total,
        subscores={"anxiety": anxiety, "depression": depression},
        band=band,
        summary=summary,
        support=support,
        follow_up="gad7" if anxiety >= 3 else None,
    )


def _score_gad7(answers: list[int]) -> Result:
    total = sum(answers)
    if total <= 4:
        band, summary = "none", "Your answers don’t suggest much worry over the last two weeks."
    elif total <= 9:
        band, summary = "mild", "Your answers suggest some worry over the last two weeks."
    elif total <= 14:
        band, summary = "moderate", "Your answers suggest worry has been taking up a fair amount of your days."
    else:
        band, summary = "severe", "Your answers suggest worry has been taking up a lot of your days."
    support = total >= 10
    if support:
        summary += f" {NOT_A_DIAGNOSIS} It may help to talk it over with your doctor."
    return Result(total=total, subscores={}, band=band, summary=summary, support=support)


def _score_tils(answers: list[int]) -> Result:
    total = sum(answers)
    if total >= 6:
        # 6 is "Some of the time" to all three: "often" would contradict what
        # the person said. Mostly "Often" (8 or 9) says often.
        how_often = "often" if total >= 8 else "at times"
        return Result(
            total=total,
            subscores={},
            band="lonely",
            summary=f"Your answers suggest you’ve {how_often} felt lonely or cut off from others lately.",
            support=True,
        )
    return Result(
        total=total,
        subscores={},
        band="none",
        summary="Your answers don’t suggest you’ve felt very lonely lately.",
        support=False,
    )


# How each R-CWBS item reads when it is rarely or only occasionally met.
RCWBS_NEEDS = (
    "your own daily needs, such as meals and rest",
    "time for fun with friends or family",
    "treating or rewarding yourself",
    "getting the health care you need",
    "feeling good about yourself",
    "feeling secure about money",
)


def _score_rcwbs(answers: list[int]) -> Result:
    total = sum(answers)
    # The scale has no clinical cut-off; an item met only rarely or
    # occasionally (1 or 2) is a need that may be going unmet.
    unmet = tuple(need for need, value in zip(RCWBS_NEEDS, answers) if value <= 2)
    if unmet:
        summary = "Some of your own needs may be going unmet lately."
    else:
        summary = "Most of your own needs seem to be met, at least some of the time."
    return Result(
        total=total,
        subscores={},
        band="unmet" if unmet else "met",
        summary=summary,
        support=bool(unmet),
        highlights=unmet,
    )


QUESTIONNAIRES: dict[str, Questionnaire] = {
    q.id: q
    for q in (
        Questionnaire(
            id="phq4",
            title="Stress and mood",
            # What it asks about; the card shows the number of questions and the
            # time beside the title. U+2011 keeps "PHQ‑4" from breaking at the hyphen.
            about="Worry and low mood over the last two weeks (PHQ‑4).",
            sections=(
                Section(
                    PAST_TWO_WEEKS,
                    (
                        "Feeling nervous, anxious or on edge",
                        "Not being able to stop or control worrying",
                        "Little interest or pleasure in doing things",
                        "Feeling down, depressed or hopeless",
                    ),
                ),
            ),
            options=PHQ_OPTIONS,
            every_days=14,
            citation="PHQ-4: Kroenke, Spitzer, Williams & Löwe (2009), Psychosomatics 50(6).",
            score=_score_phq4,
            bands=strain_bands(((0, 2), (3, 5), (6, 8), (9, 12))),
            minutes=1,
        ),
        Questionnaire(
            id="gad7",
            title="Worry",
            about="Worry over the last two weeks, in more detail (GAD‑7).",
            sections=(
                Section(
                    PAST_TWO_WEEKS,
                    (
                        "Feeling nervous, anxious or on edge",
                        "Not being able to stop or control worrying",
                        "Worrying too much about different things",
                        "Trouble relaxing",
                        "Being so restless that it is hard to sit still",
                        "Becoming easily annoyed or irritable",
                        "Feeling afraid as if something awful might happen",
                    ),
                ),
            ),
            options=PHQ_OPTIONS,
            every_days=None,
            citation="GAD-7: Spitzer, Kroenke, Williams & Löwe (2006), Archives of Internal Medicine 166(10).",
            score=_score_gad7,
            bands=strain_bands(((0, 4), (5, 9), (10, 14), (15, 21))),
            minutes=2,
            follow_up_only=True,
        ),
        Questionnaire(
            id="tils",
            title="Feeling connected",
            about="How connected or lonely you’ve felt lately (Three‑Item Loneliness Scale).",
            sections=(
                Section(
                    "These three questions are about how you’ve been feeling lately.",
                    (
                        "How often do you feel that you lack companionship?",
                        "How often do you feel left out?",
                        "How often do you feel isolated from others?",
                    ),
                ),
            ),
            options=TILS_OPTIONS,
            every_days=30,
            citation=(
                "Three-Item Loneliness Scale: Hughes, Waite, Hawkley & Cacioppo (2004), "
                "Research on Aging 26(6)."
            ),
            score=_score_tils,
            bands=(
                # Labels that hold for every total in the band: 5 can be
                # "Some of the time" twice (not "Rarely"), and 6 is "Some of
                # the time" to all three (not "Often").
                Band("none", "Mostly connected", "good", 3, 5),
                Band("lonely", "Feeling lonely", "concern", 6, 9),
            ),
            minutes=1,
        ),
        Questionnaire(
            id="rcwbs",
            title="Looking after yourself",
            about="Whether your own needs are being met (Rapid Caregiver Well‑Being Scale).",
            sections=(
                Section(
                    "Thinking over the past three months, how often has each of these been taken care of in a "
                    "timely way? You don’t have to be the one doing it.",
                    (
                        "Taking care of personal daily activities (meals, hygiene, laundry)",
                        "Taking time to have fun with friends and/or family",
                        "Treating or rewarding yourself",
                    ),
                ),
                Section(
                    "Thinking over the past three months, how often has each of these needs been met?",
                    (
                        "Receiving appropriate health care",
                        "Feeling good about yourself",
                        "Feeling secure about your financial future",
                    ),
                ),
            ),
            options=RCWBS_OPTIONS,
            # The form asks about the past three months.
            every_days=90,
            citation=(
                "Rapid Caregiver Well-Being Scale, Version 3.0: Tebb, Berg-Weger & Rubio (2015); "
                "see Tebb, Berg-Weger & Rubio (2013), Health & Social Work 38(4)."
            ),
            score=_score_rcwbs,
            # No clinical cut-off: the band comes from items met only rarely or occasionally.
            bands=(
                Band("met", "Your needs mostly met", "good"),
                Band("unmet", "Some needs going unmet", "concern"),
            ),
            minutes=2,
            caregivers_only=True,
        ),
    )
}


class InvalidAnswers(ValueError):
    pass


def result_name(questionnaire: Questionnaire, result: Result) -> str:
    """The result as it reads on its own, for the heading and the chips:
    "Some low mood", "A fair amount of worry", "Feeling lonely". The PHQ/GAD
    band labels alone ("Some") did not say of what, and "Some worry or low
    mood" beside "…mostly low mood" in the summary read as a contradiction."""
    label = questionnaire.band(result.band).label

    def amount(what: str) -> str:
        return f"{label} of {what}" if label in ("A fair amount", "A lot") else f"{label} {what}"

    if questionnaire.id == "phq4":
        if result.band == "none":
            return "Little worry or low mood"
        mostly = _phq4_mostly(result.subscores["anxiety"], result.subscores["depression"])
        return amount("low mood and worry" if mostly == "both" else mostly)
    if questionnaire.id == "gad7":
        return amount("worry")
    return label


def score(questionnaire: Questionnaire, answers: list[int]) -> Result:
    """Score a complete set of answers, one per item, in order."""
    if len(answers) != len(questionnaire.items):
        raise InvalidAnswers(f"Expected {len(questionnaire.items)} answers, got {len(answers)}.")
    if any(answer not in questionnaire.values for answer in answers):
        raise InvalidAnswers("An answer is not one of the choices.")
    return questionnaire.score(answers)
