"""My Garden: look after a plant, a little each day, and watch it grow.

An ongoing game (GameDefinition.ongoing): one save per player, opened again
each visit. Nothing runs while the app is closed; refresh_state works out
the days away from the saved last day and the player's own date.

What a plant needs, in three rhythms:
- daily: water and sunlight (each counts once a day);
- weekly: plant food (it runs down a step every three days, and feeding
  counts once a week, as with a real pot plant);
- now and then: greenfly land on the leaves. "Wipe the leaves" clears them;
  left alone, a ladybird eats them overnight. They never harm the plant,
  only pause its growing that day.
"Talk to ..." is an extra with no need behind it: a warm reply, any time.

Gentle by design, for older adults and caregivers:
- nothing wilts, gets ill or dies: days away lower the needs, never below 1,
  and only pause growth, never undo it;
- no streaks and no penalty for a missed day;
- the plant grows at most one step a day, so there is no reason to keep tapping.
"""

from collections.abc import Sequence
from datetime import date, datetime
import hashlib
import os
import random
from typing import Any

from pydantic import BaseModel, Field, ValidationError, model_validator

from ...core.base import GamePlugin
from ...core.collection import zone_named
from ...core.models import GameAction, GameDefinition, GameMeter, GameOption, GameView


MEDIA_BASE_URL = os.getenv(
    "MEDIA_BASE_URL",
    "http://localhost:8000/media",
).rstrip("/")
MEDIA_URL = f"{MEDIA_BASE_URL}/games/my-garden"
ICON_URL = f"{MEDIA_URL}/icon.svg"

METER_MAX = 5
METER_MIN = 1  # Days away never take a need lower: nothing wilts.
START_LEVEL = 3
CARE_STEP = 2  # Water and sunlight, each a day.
FOOD_STEP = 3  # Plant food, once a week.
FOOD_DAYS_PER_STEP = 3  # Plant food runs down a step every three days.
FEED_EVERY_DAYS = 7
WELL_WATERED = 3  # Water and sunlight at least this...
WELL_FED = 2  # ...plant food at least this, and no greenfly: the plant grows.
GREENFLY_ONE_DAY_IN = 4  # About one day in four...
GREENFLY_FROM_STAGE = 2  # ...once it is a seedling, with leaves for them to land on.
PACKED_ONE_DAY_IN = 10  # The soil packs down now and then (about every week or two)...
PACKED_FROM_STAGE = 1  # ...once something is growing in it.

# Short effects the screen plays over the plant after a move, one after
# another ("water", then "grow"); "name:detail" where it needs one (the
# flower's colour for "bloom", where the ladybird is for "friend").
PETAL_COLOURS = {
    "sunflower": "#f2c14e", "poppy": "#d63c3c", "daisy": "#ffffff",
    "rose": "#d64d6a", "bluebell": "#5b6fd6", "marigold": "#f08a24",
}

# (name, growth needed): one step of growth a well-cared-for day.
STAGES = (
    ("Seed", 0),
    ("Sprout", 1),
    ("Seedling", 3),
    ("Bud", 5),
    ("Flower", 7),
)
# The seeds to choose from, and the flower each opens into (its bud is that
# colour too): (name, kind, "a ..." for "Poppy has bloomed into a red poppy!",
# the seed packet's label).
PLANTS = (
    ("Sunny", "sunflower", "a sunflower", "Sunflower"),
    ("Poppy", "poppy", "a red poppy", "Red poppy"),
    ("Daisy", "daisy", "a daisy", "Daisy"),
    ("Rosie", "rose", "a rose", "Rose"),
    ("Bluebell", "bluebell", "bluebells", "Bluebells"),
    ("Marigold", "marigold", "a marigold", "Marigold"),
)
PLANTS_BY_KIND = {plant[1]: plant for plant in PLANTS}
KINDS = set(PLANTS_BY_KIND)
# Other colours a flower can bloom in, all real ones: (colour, its word,
# "a ..." it blooms into, its petals' colour). A kind's first bloom is its classic
# colour; later ones sometimes come out in one of these, a small surprise
# (the seed packet stays the same, and the bud hints at it). Pictures:
# bud-<kind>-<colour>.svg and flower-<kind>-<colour>.svg.
COLOURS = {
    "sunflower": (("red", "deep red", "a deep red sunflower", "#b33a2c"),),
    "poppy": (("orange", "orange", "an orange poppy", "#f07b2a"), ("pink", "pink", "a pink poppy", "#ec8db0")),
    "daisy": (("pink", "pink", "a pink daisy", "#f7c3d4"),),
    "rose": (("white", "white", "a white rose", "#fdf8ee"), ("yellow", "yellow", "a yellow rose", "#f4cc4a")),
    "bluebell": (("white", "white", "white bluebells", "#fbf8f0"),),
    "marigold": (("lemon", "lemon-yellow", "a lemon-yellow marigold", "#f5d03a"),),
}
COLOUR_ONE_IN = 2  # About one bloom in two, once a kind has been grown before.


def colour_of(kind: str, colour: str | None) -> tuple[str, str, str, str] | None:
    """(colour, word, "a ...", petal colour) of a flower's other colour; None for
    its classic one."""
    return next((c for c in COLOURS[kind] if c[0] == colour), None) if colour else None


def bloom_colour(plant_number: int, kind: str, grown_before: bool) -> str | None:
    """The colour a newly planted seed will bloom in: classic the first time
    a kind is grown, then now and then another (the same answer each time
    it is asked, so it can be tested)."""
    if not grown_before:
        return None
    digest = hashlib.sha256(f"{plant_number}:{kind}:colour".encode()).digest()
    if digest[0] % COLOUR_ONE_IN:
        return None
    return COLOURS[kind][digest[1] % len(COLOURS[kind])][0]
# A "Surprise me" seed: named so as not to give away what it will become.
MYSTERY_NAME = "Pip"
SEED = "seed:"  # Option ids "seed:poppy", ..., "seed:surprise".
SURPRISE = "surprise"
MONTHS = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)

WATER, SUN, FEED, WIPE, TALK, PLANT_NEW = "water", "sun", "feed", "wipe", "talk", "plant"
LOOSEN = "loosen"
# How the plant is, a few ways each, so visits do not read the same.
STATUS_LINES = {
    "greenfly": (
        "A few greenfly have landed on {name}’s leaves.",
        "Some greenfly are visiting {name}’s leaves.",
        "There are greenfly on {name}’s leaves today.",
    ),
    "bloom": (
        "{name} is in full bloom!",
        "{name} is blooming beautifully.",
        "{name}’s flower is wide open today.",
    ),
    "thirsty": (
        "{name} looks a little thirsty.",
        "{name} would love a drink of water.",
        "{name}’s soil is feeling dry.",
    ),
    "light": (
        "{name} would love some sunlight.",
        "{name} is hoping for a little light.",
        "{name} is reaching towards the window.",
    ),
    "food": (
        "{name} could do with some plant food.",
        "{name} is ready for a little plant food.",
    ),
    "packed": (
        "{name}’s soil looks dry and packed down.",
        "{name}’s soil could do with loosening.",
    ),
    "ladybird": (
        "A friendly ladybird is visiting. Ladybirds help the garden.",
        "A friendly ladybird has come to call. Ladybirds help the garden.",
    ),
    "done": (
        "{name} has had a lovely day. Come back tomorrow!",
        "{name} is happy and well looked after. See you tomorrow!",
        "{name} is basking in the light. What a lovely day.",
        "All done for today. {name} is resting contentedly.",
    ),
    "well": (
        "{name} is doing well.",
        "{name} is looking healthy.",
        "{name} is growing nicely.",
    ),
}
TALK_REPLIES = (
    "{name} seems happy to hear your voice.",
    "{name}'s leaves give a little rustle, as if listening.",
    "{name} likes your company.",
)


def stage_of(growth: int) -> int:
    return max(i for i, (_, needed) in enumerate(STAGES) if growth >= needed)


def greenfly_day(plant_number: int, day: date) -> bool:
    """Whether greenfly land on this plant on this day: about one day in four,
    the same answer every time it is asked (so a visit can be tested)."""
    digest = hashlib.sha256(f"{plant_number}:{day.isoformat()}".encode()).digest()
    return digest[0] % GREENFLY_ONE_DAY_IN == 0


def packed_day(plant_number: int, day: date) -> bool:
    """Whether the soil packs down on this day: about one day in ten, the
    same answer every time it is asked."""
    digest = hashlib.sha256(f"{plant_number}:{day.isoformat()}".encode()).digest()
    return digest[3] % PACKED_ONE_DAY_IN == 0


GREENFLY_LOOKS = 4  # Drawn arrangements of two or three: greenfly-1 ... greenfly-4.


def greenfly_look(plant_number: int, day: date) -> int:
    """Which of the arrangements this landing uses (1 to 4): a little
    different from visit to visit, but the same all day."""
    digest = hashlib.sha256(f"{plant_number}:{day.isoformat()}".encode()).digest()
    return digest[1] % GREENFLY_LOOKS + 1


# What a visiting ladybird does that day: walk along the rim, rest on it
# (antennae twitching), or climb a little way up the stem.
LADYBIRD_LOOKS = ("walk", "rest", "climb")


def ladybird_look(plant_number: int, day: date) -> int:
    """Which of them (1 to 3), the same all day."""
    digest = hashlib.sha256(f"{plant_number}:{day.isoformat()}".encode()).digest()
    return digest[2] % len(LADYBIRD_LOOKS) + 1


def greenfly_layer(picture: str, look: int) -> str:
    """The greenfly drawn for a plant picture: on its leaves. Flowering
    bluebells grow differently (an arching stem, lower leaves): their own."""
    return f"greenfly-bluebell-{look}" if picture.startswith("flower-bluebell") else f"greenfly-{look}"


WHEN_WORDS = {
    "morning": " in the morning light",
    "day": " in the daylight",
    "evening": " in the golden evening light",
    "night": " at night, with the moon and stars outside",
}


def time_of_day(hour: int) -> str:
    """The windowsill's sky for an hour of the player's day."""
    if 5 <= hour < 10:
        return "morning"
    if 10 <= hour < 17:
        return "day"
    if 17 <= hour < 21:
        return "evening"
    return "night"


def player_hour(user_context: dict[str, Any]) -> int:
    """The hour on the player's own clock (their browser's time zone; UTC
    without one)."""
    return datetime.now(zone_named(user_context.get("time_zone"))).hour


def meter_word(value: int, well: int) -> str:
    """A need in a word, one for each level, read against what the plant
    needs to grow (`well`): full, above it, just at it, one short, more."""
    if value >= METER_MAX:
        return "Plenty"
    if value > well:
        return "Good"
    if value == well:
        return "Just enough"
    if value == well - 1:
        return "A little low"
    return "Needs some"


def meter(label: str, value: int, well: int, colour: str, action: str) -> GameMeter:
    """One need's row: the picture of the button that fills it, its dots in
    its own colour, and how it is in a word."""
    return GameMeter(
        label=label,
        value=value,
        max=METER_MAX,
        colour=colour,
        low=value < well,
        icon_url=f"{MEDIA_URL}/actions/{action}.svg",
        word=meter_word(value, well),
    )


def hello(hour: int | None) -> str:
    """A greeting for the hour on the player's clock (the same hours as the
    chat's greeting): never "Good morning" late at night."""
    if hour is None:
        return "Hello"
    if 5 <= hour < 12:
        return "Good morning"
    if 12 <= hour < 18:
        return "Good afternoon"
    if 18 <= hour < 23:
        return "Good evening"
    return "Hello"


GREENHOUSE_HOLDS = 8  # Two shelves of four pots; then a new greenhouse.


def short_date(iso: str) -> str:
    """ "2 Nov": short enough for a plant label."""
    day = date.fromisoformat(iso)
    return f"{day.day} {MONTHS[day.month - 1][:3]}"


def long_date(iso: str) -> str:
    day = date.fromisoformat(iso)
    return f"{day.day} {MONTHS[day.month - 1]}"


class PickedFlower(BaseModel):
    """A flower in the player's garden: who it was, what it became, and when."""

    name: str
    kind: str
    # The player's date it was picked, "YYYY-MM-DD"; None for flowers from
    # before the garden kept them (saved only as a count).
    picked_on: str | None = None
    # One of its kind's other colours (COLOURS); None for the classic one,
    # as every flower picked before there were colours.
    colour: str | None = None

    @model_validator(mode="after")
    def known_kind(self):
        if self.kind not in KINDS:
            raise ValueError("Unknown flower.")
        if self.colour is not None and colour_of(self.kind, self.colour) is None:
            raise ValueError("Unknown colour.")
        return self

    @property
    def becomes(self) -> str:
        """ "a white rose", or for the classic colour "a rose"."""
        other = colour_of(self.kind, self.colour)
        return other[2] if other else PLANTS_BY_KIND[self.kind][2]

    @property
    def picture(self) -> str:
        return f"flower-{self.kind}-{self.colour}" if self.colour else f"flower-{self.kind}"


class GardenState(BaseModel):
    plant_number: int = Field(default=0, ge=0)
    # The growing plant's kind; None while a seed is being chosen.
    kind: str | None = None
    # Planted from "Surprise me": called Pip until it blooms.
    mystery: bool = False
    # The colour it will bloom in (one of COLOURS for its kind), set when it
    # is planted; None for the classic one.
    colour: str | None = None
    growth: int = Field(default=0, ge=0)
    water: int = Field(default=START_LEVEL, ge=METER_MIN, le=METER_MAX)
    sun: int = Field(default=START_LEVEL, ge=METER_MIN, le=METER_MAX)
    food: int = Field(default=START_LEVEL, ge=METER_MIN, le=METER_MAX)
    # Days since plant food last ran down a step (a step every three days).
    food_days: int = Field(default=0, ge=0)
    # The player's date of the last feed, "YYYY-MM-DD"; None before the first.
    fed_on: str | None = None
    # Water and sunlight given today (each counts once a day).
    cared_today: list[str] = Field(default_factory=list)
    grown_today: bool = False
    greenfly: bool = False
    # Which drawn arrangement of greenfly (1 to 4): where on the leaves.
    greenfly_look: int = Field(default=1, ge=1, le=GREENFLY_LOOKS)
    # A ladybird ate yesterday's greenfly overnight: shown for the day.
    ladybird_today: bool = False
    # What it is doing (1 to 3: LADYBIRD_LOOKS).
    ladybird_look: int = Field(default=1, ge=1, le=len(LADYBIRD_LOOKS))
    # A ladybird has visited before: its first visit says why it is welcome.
    met_ladybird: bool = False
    # The soil has packed down: "Loosen the soil" until it is loosened. It
    # never holds back growing; a little job now and then, nothing more.
    packed: bool = False
    # The effects to play for the last move or arrival, and a number that
    # changes each time there are new ones (the screen plays each once).
    effects: list[str] = Field(default_factory=list)
    effect_key: int = Field(default=0, ge=0)
    talks: int = Field(default=0, ge=0)
    # The player's date at the last visit, "YYYY-MM-DD"; None before the first.
    last_day: str | None = None
    # Every flower picked, oldest first: the garden.
    garden: list[PickedFlower] = Field(default_factory=list)
    feedback: str | None = None

    @model_validator(mode="before")
    @classmethod
    def from_older_saves(cls, data: Any) -> Any:
        """Gardens saved by earlier versions: one that kept only a count of
        its flowers gets that many, of the kinds those plants were, undated;
        the "happiness" need (now "Talk to ...", with no need) is dropped."""
        if not isinstance(data, dict):
            return data
        data = dict(data)
        if "flowers_grown" in data:
            count = data.pop("flowers_grown") or 0
            if not data.get("garden"):
                data["garden"] = [
                    {"name": PLANTS[n % len(PLANTS)][0], "kind": PLANTS[n % len(PLANTS)][1]}
                    for n in range(count)
                ]
        data.pop("happiness", None)
        data["cared_today"] = [c for c in data.get("cared_today", []) if c in (WATER, SUN)]
        # Before seeds were chosen they came in a fixed order: the one growing
        # is the one that order gave.
        if "kind" not in data:
            data["kind"] = PLANTS[(data.get("plant_number") or 0) % len(PLANTS)][1]
        return data

    @model_validator(mode="after")
    def known_kind(self):
        if self.kind is not None and self.kind not in KINDS:
            raise ValueError("Unknown flower.")
        if self.colour is not None and (self.kind is None or colour_of(self.kind, self.colour) is None):
            raise ValueError("Unknown colour.")
        return self

    @property
    def choosing(self) -> bool:
        """No seed planted yet: the seed packets are shown."""
        return self.kind is None

    @property
    def plant(self) -> tuple[str, str, str]:
        """(name, kind, "a ...") of the growing plant ("a white rose" for one
        blooming in another colour)."""
        name, kind, becomes, _ = PLANTS_BY_KIND[self.kind or PLANTS[0][1]]
        other = colour_of(kind, self.colour)
        return (MYSTERY_NAME if self.mystery else name), kind, (other[2] if other else becomes)

    @property
    def petals(self) -> str:
        """Its petals' colour, for the petals that fall as it blooms."""
        kind = self.plant[1]
        other = colour_of(kind, self.colour)
        return other[3] if other else PETAL_COLOURS[kind]

    @property
    def name(self) -> str:
        return self.plant[0]

    def fed_recently(self, today_iso: str | None) -> bool:
        if not self.fed_on or not today_iso:
            return False
        return (date.fromisoformat(today_iso) - date.fromisoformat(self.fed_on)).days < FEED_EVERY_DAYS


class MyGardenGame(GamePlugin):
    @property
    def definition(self) -> GameDefinition:
        return GameDefinition(
            id="my_garden",
            version=1,
            title="My Garden",
            description="Look after a plant and watch it grow.",
            instructions=(
                "Choose a seed, or let it be a surprise. Give your plant water "
                "and light each day, and feed it once a week. Now and then "
                "greenfly visit: wipe the leaves, or a ladybird will see to "
                "them (ladybirds are friends of the garden), and the soil "
                "may need loosening. It grows on the days it is looked after, from a seed to "
                "a flower. There is no rush: if you are away, it simply waits "
                "for you."
            ),
            estimated_minutes=2,
            supports=["routine", "wellbeing", "nurturing"],
            icon_url=ICON_URL,
            uses_gemini=False,
            requires_images=True,
            ongoing=True,
        )

    async def create_initial_state(
        self,
        *,
        user_id: str,
        preferences: dict[str, Any],
        recently_seen: Sequence[str] = (),
    ) -> dict[str, Any]:
        # No seed yet: the first screen is the seed packets.
        # kind=None said outright: a save without "kind" is from before seeds
        # were chosen, and is given the one that fixed order planted.
        return GardenState(kind=None, feedback="Welcome to your garden! Choose a seed to plant.").model_dump()

    async def refresh_state(
        self, state: dict[str, Any], *, today: date, hour: int | None = None
    ) -> dict[str, Any]:
        current = GardenState.model_validate(state)
        if current.last_day is None:
            current.last_day = today.isoformat()
            return current.model_dump()
        last = date.fromisoformat(current.last_day)
        if today <= last:
            # The same day (or the clock went back): nothing has changed.
            return current.model_dump()
        days = (today - last).days
        name = current.name
        for meter in ("water", "sun"):
            setattr(current, meter, max(METER_MIN, getattr(current, meter) - days))
        current.food_days += days
        steps, current.food_days = divmod(current.food_days, FOOD_DAYS_PER_STEP)
        current.food = max(METER_MIN, current.food - steps)
        current.cared_today = []
        current.grown_today = False
        current.last_day = today.isoformat()
        current.effects = []  # Nothing to play for a new day, unless a visitor came.

        if current.choosing:
            current.feedback = "Welcome back! Choose a seed to plant."
            return current.model_dump()
        news = (
            f"{hello(hour)}! A new day in the garden with {name}."
            if days == 1
            else f"Welcome back! {name} missed you."
        )
        # Greenfly left on the leaves: a ladybird came overnight and ate them.
        current.ladybird_today = current.greenfly
        current.greenfly = False
        if current.ladybird_today:
            # Said to be a friend, so it is not taken for one more pest; the
            # first time, with why and that nothing needs doing.
            news += " A friendly ladybird came overnight and ate the greenfly."
            if not current.met_ladybird:
                news += " Ladybirds are a gardener’s friend: they eat greenfly. You don’t need to do anything."
                current.met_ladybird = True
            current.ladybird_look = ladybird_look(current.plant_number, today)
            # A little heart from it, as the garden opens: a friend.
            self._play(current, f"friend:{LADYBIRD_LOOKS[current.ladybird_look - 1]}")
        elif stage_of(current.growth) >= GREENFLY_FROM_STAGE and greenfly_day(current.plant_number, today):
            current.greenfly = True
            current.greenfly_look = greenfly_look(current.plant_number, today)
        # The soil packs down now and then; never the same day greenfly land,
        # so there is at most one small job at a time.
        if (
            not current.greenfly
            and not current.packed
            and stage_of(current.growth) >= PACKED_FROM_STAGE
            and packed_day(current.plant_number, today)
        ):
            current.packed = True
            news += f" {name}’s soil has dried and packed down: it could do with loosening."
        current.feedback = news
        return current.model_dump()

    async def validate_state(self, state: dict[str, Any]) -> dict[str, Any]:
        try:
            return GardenState.model_validate(state).model_dump()
        except ValidationError as exc:
            raise ValueError("The saved garden is invalid.") from exc

    async def is_complete(self, state: dict[str, Any]) -> bool:
        return False  # A garden is never finished.

    async def render(
        self,
        *,
        state: dict[str, Any],
        user_context: dict[str, Any],
    ) -> GameView:
        current = GardenState.model_validate(state)
        if current.choosing:
            return self._seed_packets(current, user_context)
        when = time_of_day(player_hour(user_context))
        name, kind, becomes = current.plant
        stage = stage_of(current.growth)
        stage_name = STAGES[stage][0]
        flowering = stage == len(STAGES) - 1
        # Young plants look alike; the bud is the flower's colour, then it opens.
        # Another colour shows from the bud on: a hint of the surprise.
        shade = f"-{current.colour}" if current.colour else ""
        picture = ("stage-0", "stage-1", "stage-2", f"bud-{kind}{shade}", f"flower-{kind}{shade}")[stage]
        looks = becomes if flowering else f"a {stage_name.lower()}"
        visitors = (
            (" The soil is dry and packed down." if current.packed else "")
            + (" Greenfly are on its leaves." if current.greenfly else "")
            + (" A friendly ladybird is visiting." if current.ladybird_today else "")
        )

        # Short actions, each with a small picture of itself (media/games/my-garden/actions).
        # Care already given shows as done (quieter, with a tick), so what is
        # left stands out; it can still be tapped, for a friendly reply.
        def action(option_id: str, label: str, description: str | None = None) -> GameOption:
            return GameOption(
                id=option_id,
                label=label,
                description=description,
                image_url=f"{MEDIA_URL}/actions/{option_id}.svg",
                state="done" if description and description.startswith("Done") else None,
            )

        options = [
            action(WATER, "Water", "Done today" if WATER in current.cared_today else None),
            action(SUN, "Give light", "Done today" if SUN in current.cared_today else None),
            action(
                FEED,
                f"Feed {name}",
                "Done this week" if current.fed_recently(current.last_day) else "Once a week",
            ),
        ]
        if current.greenfly:
            options.append(action(WIPE, "Wipe the leaves"))
        if current.packed:
            options.append(action(LOOSEN, "Loosen the soil"))
        options.append(action(TALK, f"Talk to {name}"))
        if flowering:
            options.append(action(PLANT_NEW, "Pick it and plant a new seed"))
        # A mystery seed's flower is a surprise until it opens (its bud's
        # colour is the only hint).
        other = colour_of(kind, current.colour)
        title_kind = (f"{other[1]} {kind}" if other else kind) if flowering else stage_name

        return GameView(
            type="choice",
            title="My Garden",
            message=f"{name} the {title_kind.lower()}\n{self._status(current, flowering)}",
            # The plant drawn on its own (media/.../plain), standing on a
            # windowsill whose sky follows the player's time of day.
            image_url=f"{MEDIA_URL}/plain/{picture}.svg",
            image_backdrop=f"{MEDIA_URL}/wide-{when}.svg",
            image_alt=f"{name}, {looks}, in a flower pot on a windowsill{WHEN_WORDS[when]}.{visitors}",
            # Drawn over the plant, whatever its stage or flower: packed soil
            # first (on the soil), then visitors.
            image_layers=(
                ([f"{MEDIA_URL}/packed-soil.svg"] if current.packed else [])
                + ([f"{MEDIA_URL}/{greenfly_layer(picture, current.greenfly_look)}.svg"] if current.greenfly else [])
                + (
                    [f"{MEDIA_URL}/ladybird-{LADYBIRD_LOOKS[current.ladybird_look - 1]}.svg"]
                    if current.ladybird_today
                    else []
                )
            ),
            feedback=current.feedback,
            meters=[
                meter("Water", current.water, WELL_WATERED, "water", WATER),
                meter("Sunlight", current.sun, WELL_WATERED, "sun", SUN),
                meter("Plant food", current.food, WELL_FED, "food", FEED),
            ],
            options=options,
            can_skip=False,
            can_pause=False,
            can_end=False,
            progress_text=f"Stage {stage + 1} of {len(STAGES)}",
            progress_done=stage,
            progress_total=len(STAGES),
            ongoing=True,
            effects=current.effects,
            effect_key=current.effect_key,
            **self._garden(current, user_context),
        )

    def _seed_packets(self, current: GardenState, user_context: dict[str, Any]) -> GameView:
        """Choosing what to grow: a packet for each flower, and one to be
        surprised by (it prefers flowers not grown yet)."""
        packets = [
            # Just the name: the picture shows what it grows into ("Grows into
            # a sunflower" under "Sunflower" only repeated it, over two lines).
            # A close-up of the bloom, as on a real seed packet: the potted
            # plants differ only by a small flower head, the close-ups by shape.
            GameOption(id=f"{SEED}{kind}", label=packet, image_url=f"{MEDIA_URL}/packet-{kind}.svg")
            for _, kind, _, packet in PLANTS
        ]
        packets.append(
            GameOption(
                id=f"{SEED}{SURPRISE}",
                label="Surprise me",
                description="A mystery seed",
                image_url=f"{MEDIA_URL}/surprise.svg",
            )
        )
        return GameView(
            type="image_choice",
            title="My Garden",
            message="Which seed would you like to plant?",
            feedback=current.feedback,
            options=packets,
            can_skip=False,
            can_pause=False,
            can_end=False,
            ongoing=True,
            **self._garden(current, user_context),
        )

    def _garden(self, current: GardenState, user_context: dict[str, Any]) -> dict[str, Any]:
        """The greenhouse, under the plant: every flower picked, oldest first,
        each potted on its shelves (eight to a greenhouse) and labelled with
        its name and the day it was picked."""
        count = len(current.garden)
        if not count:
            # No greenhouse yet: it is revealed with the first flower picked.
            # Until then, one quiet line saying where flowers will go.
            plant = "your plant" if current.choosing else current.name
            return {"shelf_empty": f"When {plant} flowers, you can pick it for your greenhouse."}
        return {
            "shelf": [
                GameOption(
                    id=f"flower-{n}",
                    label=flower.name,
                    image_url=f"{MEDIA_URL}/plain/{flower.picture}.svg",
                    description=self._picked(flower),
                    caption=short_date(flower.picked_on) if flower.picked_on else None,
                )
                for n, flower in enumerate(current.garden)
            ],
            "shelf_title": (
                "Your greenhouse"
                if not count
                else f"Your greenhouse · {count} {'flower' if count == 1 else 'flowers'}"
            ),
            "shelf_empty": "The flowers you pick will live here.",
            "shelf_scene": f"{MEDIA_URL}/greenhouse-{time_of_day(player_hour(user_context))}.svg",
        }

    @staticmethod
    def _picked(flower: PickedFlower) -> str:
        what = flower.becomes
        what = what[0].upper() + what[1:]
        return f"{what}, picked {long_date(flower.picked_on)}" if flower.picked_on else what

    @staticmethod
    def _status(current: GardenState, flowering: bool) -> str:
        """How the plant is, in one of a few warm ways for each case (the same
        all day, so it does not change while being read)."""
        if current.greenfly:
            case = "greenfly"
        elif flowering:
            case = "bloom"
        elif current.water < WELL_WATERED or current.sun < WELL_WATERED:
            case = "thirsty" if current.water <= current.sun else "light"
        elif current.food < WELL_FED:
            case = "food"
        elif current.packed:
            case = "packed"
        elif current.ladybird_today:
            case = "ladybird"
        elif {WATER, SUN} <= set(current.cared_today):
            case = "done"
        else:
            case = "well"
        lines = STATUS_LINES[case]
        digest = hashlib.sha256(f"{current.plant_number}:{current.last_day}:{case}".encode()).digest()
        return lines[digest[0] % len(lines)].format(name=current.name)

    async def handle_action(
        self,
        *,
        state: dict[str, Any],
        action: GameAction,
        user_context: dict[str, Any],
    ) -> dict[str, Any]:
        current = GardenState.model_validate(state)
        if action.type in {"start", "resume", "pause"}:
            return current.model_dump()
        if action.type != "choose":
            raise ValueError("That action is not supported by My Garden.")
        choice = action.option_id or ""

        if current.choosing:
            if not choice.startswith(SEED):
                raise ValueError("Choose a seed to plant first.")
            return self._plant(current, choice.removeprefix(SEED)).model_dump()
        if choice.startswith(SEED):
            raise ValueError("A seed is already growing.")
        name = current.name

        if choice == PLANT_NEW:
            if stage_of(current.growth) != len(STAGES) - 1:
                raise ValueError("The plant has not flowered yet.")
            # refresh_state has set last_day to the player's today.
            current.garden.append(
                PickedFlower(name=name, kind=current.plant[1], picked_on=current.last_day, colour=current.colour)
            )
            current.plant_number += 1
            current.kind = None  # The seed packets, to choose the next one.
            current.mystery = False
            current.colour = None
            current.growth = 0
            current.greenfly = False
            current.ladybird_today = False
            current.grown_today = True  # The next seed starts growing tomorrow.
            picked = len(current.garden)
            if picked == 1:
                # The greenhouse appears with its first flower.
                current.feedback = (
                    f"Your greenhouse is ready! {name} is the first flower in it. "
                    "Which seed would you like next?"
                )
            elif picked > GREENHOUSE_HOLDS and picked % GREENHOUSE_HOLDS == 1:
                # The last greenhouse was full: a new one, and a little occasion.
                current.feedback = (
                    f"{name} is in your greenhouse. Your last greenhouse was full, so a new one has "
                    "been built for your flowers! Which seed would you like next?"
                )
            else:
                current.feedback = f"{name} is now in your greenhouse. Which seed would you like next?"
            return current.model_dump()

        if choice == TALK:
            current.talks += 1
            current.feedback = TALK_REPLIES[current.talks % len(TALK_REPLIES)].format(name=name)
            self._play(current, "talk")
            return current.model_dump()

        if choice in (WATER, SUN):
            if choice in current.cared_today:
                current.feedback = f"{name} has had that today. Come back tomorrow for more."
                return current.model_dump()
            current.cared_today.append(choice)
            if choice == WATER:
                current.water = min(METER_MAX, current.water + CARE_STEP)
                message = f"{name} drank up the water."
            else:
                current.sun = min(METER_MAX, current.sun + CARE_STEP)
                message = (
                    # After dark there is no sunshine to move into: a lamp.
                    f"You switched on the lamp for {name}. {name} loves the light."
                    if time_of_day(player_hour(user_context)) == "night"
                    else f"You moved {name} into the sunshine. {name} loves the light."
                )
        elif choice == FEED:
            if current.fed_recently(current.last_day):
                current.feedback = (
                    f"{name} had plant food on {long_date(current.fed_on)}. It lasts about a week."
                )
                return current.model_dump()
            current.food = min(METER_MAX, current.food + FOOD_STEP)
            current.food_days = 0
            current.fed_on = current.last_day
            message = f"{name} soaked up the plant food. That will last about a week."
        elif choice == WIPE:
            if not current.greenfly:
                raise ValueError("There are no greenfly to wipe away.")
            current.greenfly = False
            message = f"You wiped the greenfly away. {name}’s leaves are clean again."
        elif choice == LOOSEN:
            if not current.packed:
                raise ValueError("The soil is not packed down.")
            current.packed = False
            message = f"You loosened the soil. Now {name}’s roots can breathe."
        else:
            raise ValueError("That is not one of the available choices.")

        before = current.growth
        current.feedback = message + self._grow(current)
        # The care shown over the plant, then a sparkle if it grew, or petals
        # in its colour if it opened.
        effects = [choice]
        if current.growth > before:
            flowering = stage_of(current.growth) == len(STAGES) - 1
            effects.append(f"bloom:{current.petals}" if flowering else "grow")
        self._play(current, *effects)
        return current.model_dump()

    @staticmethod
    def _play(current: GardenState, *effects: str) -> None:
        """Effects for the screen to play over the plant, once each."""
        current.effects = list(effects)
        current.effect_key += 1

    @staticmethod
    def _plant(current: GardenState, kind: str) -> GardenState:
        """Plant the chosen seed, or for "Surprise me" one of the flowers grown
        least so far (none yet, if any are left), named Pip until it blooms."""
        if kind == SURPRISE:
            grown = [flower.kind for flower in current.garden]
            fewest = min(grown.count(k) for k in KINDS)
            kind = random.choice(sorted(k for k in KINDS if grown.count(k) == fewest))
            current.mystery = True
        elif kind in KINDS:
            current.mystery = False
        else:
            raise ValueError("That is not one of the seeds.")
        current.kind = kind
        # Its colour is settled now (the bud shows it), not as it opens.
        current.colour = bloom_colour(
            current.plant_number, kind, any(flower.kind == kind for flower in current.garden)
        )
        current.growth = 0
        name = current.name
        current.feedback = (
            f"You planted a mystery seed. Its name is {name}. What will it grow into?"
            if current.mystery
            else f"You planted a {PLANTS_BY_KIND[kind][3].lower()} seed. Its name is {name}."
            " Look after it a little each day."
        )
        return current

    @staticmethod
    def _grow(current: GardenState) -> str:
        """One step of growth, at most once a day, when every need is met and
        no greenfly are on the leaves. What to add to the message, if anything."""
        before = stage_of(current.growth)
        well = (
            current.water >= WELL_WATERED
            and current.sun >= WELL_WATERED
            and current.food >= WELL_FED
            and not current.greenfly
        )
        if not well or current.grown_today or before == len(STAGES) - 1:
            return ""
        current.growth += 1
        current.grown_today = True
        after = stage_of(current.growth)
        name = current.name
        if after == len(STAGES) - 1:
            if current.colour:
                return f" {name} has bloomed into {current.plant[2]}! A new colour this time."
            return f" {name} has bloomed into {current.plant[2]}!"  # The surprise.
        if after != before:
            return f" {name} has grown into a {STAGES[after][0].lower()}!"
        return f" {name} grew a little today."
