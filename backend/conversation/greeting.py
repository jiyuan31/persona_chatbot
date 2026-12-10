"""The assistant's opening message, sent before the user types.

Greetings are fixed templates, not model output: instant, free, the same
every time and never unsafe. They use only the persona name, the user's
preferred name and the time of day, never memories, so they are also right
for private sessions.

The client picks ``variant`` (any number; it wraps around) and sends its
local hour. The preview on the empty screen and the message saved when the
conversation is created come from the same inputs, so they match.
"""

from ..gmmar.initiative import FollowUpFrequency
from ..gmmar.session_modes import SessionType

# Each greeting asks at most one question (MAXIMUM_QUESTIONS_PER_TURN).
# None asks "How are you doing today?": that is the daily mood question
# (_MOOD_ASKING), only with its answer buttons. Asked here too, it came back
# without them after a Mood check-in or the day's question had been answered.
_ASKING = {
    SessionType.TALK: (
        "{hello}. I'm {assistant}. What's on your mind today?",
        "{hello}! I'm {assistant}, and I'm glad you're here. What would you like to talk about?",
        "{hello}. I'm {assistant}. Is there anything you'd like to chat about?",
    ),
    SessionType.JOURNAL: (
        "{hello}. I'm {assistant}. Take your time. How was your day?",
        "{hello}. I'm {assistant}, and I'm here to listen. What stood out about your day?",
    ),
    SessionType.INFORMATION: (
        "{hello}. I'm {assistant}. What would you like to know?",
        "{hello}! I'm {assistant}. What question can I help with today?",
    ),
    SessionType.PLAN: (
        "{hello}. I'm {assistant}. What small step would you like to work on?",
        "{hello}! I'm {assistant}. Is there one small thing you'd like to plan together?",
    ),
}

# For "Only when needed" follow-up questions: no question at all.
_QUIET = {
    SessionType.TALK: (
        "{hello}. I'm {assistant}. I'm here whenever you're ready to talk.",
    ),
    SessionType.JOURNAL: (
        "{hello}. I'm {assistant}. Share as much or as little as you like. I'm here to listen.",
    ),
    SessionType.INFORMATION: (
        "{hello}. I'm {assistant}. Ask me anything you'd like to know.",
    ),
    SessionType.PLAN: (
        "{hello}. I'm {assistant}. Tell me what you'd like to work on, and we'll take it one small step at a time.",
    ),
}


# The daily mood check-in (frontend-next/lib/moodGreeting.ts): offered once a
# day, on the user's first message of the day in any saved conversation.
#
# In a new "Talk freely" or Journal conversation the greeting itself asks it
# (``ask_mood``), with mood buttons under it. "Talk freely" switches to this
# wording; Journal keeps its first one, "How was your day?", which the same
# buttons answer.
_MOOD_ASKING = {
    SessionType.TALK: "{hello}. I'm {assistant}. How are you doing today?",
    SessionType.JOURNAL: "{hello}. I'm {assistant}. Take your time. How was your day?",
}

# Everywhere else it comes on a check-in card under the messages instead. The
# card is not saved, so a mood tapped there is answered as a reply to its
# question (``check_in_card_question``).
# - An older conversation carried on today:
WELCOME_BACK_QUESTION = "Welcome back. How are you doing today?"
# - A new conversation whose greeting asked something else (Information,
#   Planning, "Help caring for someone"), or one started today without a word
#   from the user yet (by a game):
NEW_CONVERSATION_CHECK_IN_QUESTION = "Before we begin, how are you doing today?"

_CHECK_IN_CARD_QUESTIONS = {
    "welcome_back": WELCOME_BACK_QUESTION,
    "new_conversation": NEW_CONVERSATION_CHECK_IN_QUESTION,
}


def check_in_card_question(mood_source: str | None) -> str | None:
    """The check-in card's question for a mood tapped on it; None for other taps."""
    return _CHECK_IN_CARD_QUESTIONS.get(mood_source or "")


def greeting_asks_mood(
    *,
    session_type: SessionType,
    follow_up_frequency: FollowUpFrequency,
    focus: str = "self",
    ask_mood: bool = False,
    mood_tracking: bool = True,
    check_in_frequency: str = "daily",
) -> bool:
    """Whether the greeting asks how the user is, with mood buttons under it.

    Only a "Talk freely" or Journal greeting about the user themself, only
    while *Mood tracking* is on (the answer would not be kept), never with
    check-ins set to "Only when I bring it up" (memory/models.py
    CheckInFrequency; how often otherwise is the browser's ``ask_mood``), and
    never with "Only when needed" follow-up questions, whose greetings ask nothing.
    """
    return (
        ask_mood
        and mood_tracking
        and check_in_frequency != "on_request"
        and session_type in _MOOD_ASKING
        and focus != "care"
        and follow_up_frequency != FollowUpFrequency.ONLY_WHEN_NEEDED
    )


# "Help caring for someone" conversations (caregiver mode); talk only.
_CARE_ASKING = (
    "{hello}. I'm {assistant}. What's happening with the person you care for today?",
    "{hello}. I'm {assistant}. How can I help with caring for your loved one today?",
)
_CARE_QUIET = (
    "{hello}. I'm {assistant}. Tell me what's happening with the person you care for, whenever you're ready.",
)


# Chinese (simplified), for "Which language would you prefer?" set to Chinese:
# the same greetings, one for one, so a variant number means the same thing
# in both. Written, not translated by the model, like the safety messages
# (safety/responses_zh.py). The assistant's name stays as it is.
_ZH_ASKING = {
    SessionType.TALK: (
        "{hello}。我是{assistant}。你今天在想些什么？",
        "{hello}！我是{assistant}，很高兴你来了。你想聊些什么？",
        "{hello}。我是{assistant}。有什么想聊聊的吗？",
    ),
    SessionType.JOURNAL: (
        "{hello}。我是{assistant}。慢慢来。你今天过得怎么样？",
        "{hello}。我是{assistant}，我在这里听你说。今天有什么让你印象深刻的事吗？",
    ),
    SessionType.INFORMATION: (
        "{hello}。我是{assistant}。你想了解什么？",
        "{hello}！我是{assistant}。今天有什么问题我可以帮你解答？",
    ),
    SessionType.PLAN: (
        "{hello}。我是{assistant}。你想从哪一小步开始？",
        "{hello}！我是{assistant}。有没有一件小事你想一起计划一下？",
    ),
}
_ZH_QUIET = {
    SessionType.TALK: ("{hello}。我是{assistant}。你准备好了，随时可以和我聊。",),
    SessionType.JOURNAL: ("{hello}。我是{assistant}。想说多少都可以，我在这里听。",),
    SessionType.INFORMATION: ("{hello}。我是{assistant}。有什么想知道的，都可以问我。",),
    SessionType.PLAN: ("{hello}。我是{assistant}。告诉我你想做什么，我们一小步一小步来。",),
}
_ZH_MOOD_ASKING = {
    SessionType.TALK: "{hello}。我是{assistant}。你今天感觉怎么样？",
    SessionType.JOURNAL: "{hello}。我是{assistant}。慢慢来。你今天过得怎么样？",
}
_ZH_CARE_ASKING = (
    "{hello}。我是{assistant}。你照顾的那位今天情况怎么样？",
    "{hello}。我是{assistant}。今天在照顾家人方面，我可以怎么帮你？",
)
_ZH_CARE_QUIET = ("{hello}。我是{assistant}。你准备好了，就告诉我你照顾的那位最近怎么样。",)
CHINESE = "mandarin"  # the profile's value for Chinese (user_profile/definition.py)
# "Talk about this photo" (Photo album): the greeting asks about the photo
# by its title, instead of the usual question. Never the mood question.
_PHOTO = "{hello}. I'm {assistant}. I'd love to hear about \u201c{photo}\u201d. What do you remember most about it?"
_ZH_PHOTO = "{hello}。我是{assistant}。我很想听听\u201c{photo}\u201d的故事。关于它，你最记得什么？"


# "Or talk freely about…" on the new-conversation screen: a Talk freely
# conversation that opens on a topic. The greeting asks about it instead of
# the usual question, never the mood question (asked straight after
# "Feeling lonely" it was clumsy), and the person answers in their own words:
# no message is put in their mouth. One question each, as for every greeting.
# The key is what the app sends; the label is the conversation's title
# (frontend-next/lib/topics.ts has the same).
TOPICS: dict[str, tuple[str, str, str]] = {
    "family_friends": (
        "Family and friends",
        "{hello}. I'm {assistant}. I'd love to hear about your family and friends. Who have you been thinking about lately?",
        "{hello}。我是{assistant}。很想听听你的家人和朋友。最近你常想起谁？",
    ),
    "looking_back": (
        "Looking back",
        "{hello}. I'm {assistant}. I'd love to hear about the old days. What's a time you often think back on?",
        "{hello}。我是{assistant}。很想听你讲讲过去的日子。有哪段时光你常常回想起？",
    ),
    "hobbies": (
        "Hobbies",
        "{hello}. I'm {assistant}. I'd love to hear what you enjoy doing. What do you like to spend your time on?",
        "{hello}。我是{assistant}。很想知道你喜欢做些什么。平时你最喜欢把时间花在什么上？",
    ),
    "feeling_lonely": (
        "Feeling lonely",
        "{hello}. I'm {assistant}, and I'm glad you're here. Feeling lonely can be hard. Would you like to tell me a little about it?",
        "{hello}。我是{assistant}，很高兴你来了。感到孤单的时候不好受。愿意跟我说说吗？",
    ),
    "missing_someone": (
        "Missing someone",
        "{hello}. I'm {assistant}. Missing someone can weigh on you. Who have you been missing?",
        "{hello}。我是{assistant}。想念一个人，心里会很沉。你最近在想念谁？",
    ),
    "worries": (
        "Worries",
        "{hello}. I'm {assistant}, and I'm here to listen. What's been on your mind lately?",
        "{hello}。我是{assistant}，我在这里听你说。最近有什么让你挂心的事吗？",
    ),
    "aches_pains": (
        "Aches and pains",
        "{hello}. I'm {assistant}. I'm sorry you're not feeling your best. What's been bothering you, and how has it affected your day?",
        "{hello}。我是{assistant}。听到你身体不太舒服，我很难过。哪里不舒服，对你的日常有什么影响？",
    ),
}


def topic_label(topic: str | None) -> str | None:
    """The topic's title ("Family and friends"), or None if it is not one."""
    return TOPICS[topic][0] if topic in TOPICS else None


def time_of_day_hello(local_hour: int | None, *, chinese: bool = False) -> str:
    if local_hour is None:
        return "你好" if chinese else "Hello"
    if 5 <= local_hour < 12:
        return "早上好" if chinese else "Good morning"
    if 12 <= local_hour < 18:
        return "下午好" if chinese else "Good afternoon"
    if 18 <= local_hour < 23:
        return "晚上好" if chinese else "Good evening"
    return "你好" if chinese else "Hello"


def render_greeting(
    *,
    session_type: SessionType,
    assistant_name: str,
    preferred_name: str | None,
    follow_up_frequency: FollowUpFrequency,
    local_hour: int | None = None,
    variant: int = 0,
    focus: str = "self",
    ask_mood: bool = False,
    mood_tracking: bool = True,
    check_in_frequency: str = "daily",
    language: str | None = None,
    photo_title: str | None = None,
    weather_line: str | None = None,
    topic: str | None = None,
) -> str:
    """``language``: the profile's preferred language; "mandarin" greets in
    Chinese, anything else in English. ``photo_title``: the conversation
    was started with "Talk about this photo". ``weather_line``: a word of
    care about today's weather on a notable day (backend/weather), said after
    the introduction; in English only, never with a photo, and not in the
    evening, when "today" is nearly over."""
    chinese = language == CHINESE
    hello = time_of_day_hello(local_hour, chinese=chinese)
    name = " ".join((preferred_name or "").split())
    if name:
        hello = f"{hello}，{name}" if chinese else f"{hello}, {name}"
    photo = " ".join((photo_title or "").split())
    if photo:
        fallback = "你的助手" if chinese else "your assistant"
        return (_ZH_PHOTO if chinese else _PHOTO).format(
            hello=hello, assistant=assistant_name.strip() or fallback, photo=photo
        )
    if topic in TOPICS and session_type == SessionType.TALK and focus != "care":
        # "Or talk freely about…": it asks about the topic instead.
        _label, english, mandarin = TOPICS[topic]
        fallback = "你的助手" if chinese else "your assistant"
        return (mandarin if chinese else english).format(
            hello=hello, assistant=assistant_name.strip() or fallback
        )
    quiet = follow_up_frequency == FollowUpFrequency.ONLY_WHEN_NEEDED
    mood_asking, care_asking, care_quiet, asking, quiet_ones = (
        (_ZH_MOOD_ASKING, _ZH_CARE_ASKING, _ZH_CARE_QUIET, _ZH_ASKING, _ZH_QUIET)
        if chinese
        else (_MOOD_ASKING, _CARE_ASKING, _CARE_QUIET, _ASKING, _QUIET)
    )
    if greeting_asks_mood(
        session_type=session_type,
        follow_up_frequency=follow_up_frequency,
        focus=focus,
        ask_mood=ask_mood,
        mood_tracking=mood_tracking,
        check_in_frequency=check_in_frequency,
    ):
        templates = (mood_asking[session_type],)
    elif focus == "care" and session_type == SessionType.TALK:
        templates = care_quiet if quiet else care_asking
    else:
        templates = (quiet_ones if quiet else asking)[session_type]
    if check_in_frequency == "on_request":
        # "Only when I bring it up": not even an ordinary greeting asks how they are.
        templates = tuple(t for t in templates if "How are you doing" not in t) or templates
    template = templates[variant % len(templates)]
    fallback = "你的助手" if chinese else "your assistant"
    text = template.format(hello=hello, assistant=assistant_name.strip() or fallback)
    if weather_line and not chinese and (local_hour is None or local_hour < 17):
        text = with_weather(text, weather_line)
    return text


def with_weather(text: str, line: str) -> str:
    """The weather sentence after the introduction ("... I'm Mei."), before
    the question."""
    start = text.find("I'm ")
    ends = [i for i in (text.find(". ", start), text.find("! ", start)) if i != -1]
    if start == -1 or not ends:
        return f"{text} {line}"
    cut = min(ends) + 2
    return f"{text[:cut]}{line} {text[cut:]}"
