# persona_chatbot

## Abstract
A conversational companion for older adults and the people who care for them. Each user sets up their own assistant (its name, picture, tone and how much it asks), and the assistant talks with them, remembers what they agree to keep, offers approved health information, reminders, games and local support, and stays safe: every message is checked for risk before a reply is written.

The app is built for a research study. It builds on **PersonaBot** (Gao et al., CHI '26): a user profile paired with an assistant persona the user picks, and the GMMAR conversation framework (Greeting → Mirror → Match → Ask → Recommend). The caregiver features (check-ins, mood buttons, support and resources) draw on **CareMirror** (Shi et al. 2026), research on supporting family caregivers of people living with dementia. Full references are under [Research background](#research-background).

**Try it:** https://personabot-yl0r.onrender.com, on a computer or phone,
with no VPN or install. Create an account, or choose *Start without an
account*. The first visit can take about a minute while the free server
wakes up. How it is hosted: [Deploying](#deploying).

## Contents

- [How it fits together](#how-it-fits-together)
- [Getting started](#getting-started)
- [Key ideas](#key-ideas)
- [Conversations](#conversations): the new conversation screen and topics, greeting, session types and journaling, follow-up questions, repetition, titles, private sessions, deleting
- [Memory and mood](#memory-and-mood): memories, mood tracking, the Mood check-in page, the daily mood question in Chat, wellbeing check-ins (questionnaires)
- [Caregiver mode](#caregiver-mode)
- [Safety](#safety)
- [Health information (approved sources)](#health-information-approved-sources)
- [Support and resources](#support-and-resources-find-a-group)
- [Photo album](#photo-album)
- [Reminders](#reminders)
- [Games](#games)
- [Text and voice (accessibility)](#text-and-voice-accessibility)
- [Feedback](#feedback): reply ratings, problem reports
- [Accounts and sign-in](#accounts-and-sign-in)
- [Operations](#operations): deploying, logs, model routing, reports
- [Research background](#research-background): the papers the app builds on
- [History and design notes](docs/history.md) (how things used to work, and
  measurements behind some decisions)

## How it fits together

```
Browser
  │
  ▼
Next.js app (frontend-next/, port 3000)   the interface; its /api/* routes
  │                                       pass requests on and keep the
  │                                       session in an HttpOnly cookie
  ▼
FastAPI backend (backend/, port 8000) ──► Gemini models (backend/llm/)
  │
  ▼
PostgreSQL (docker compose locally, Neon when deployed),
or SQLite (persona_chatbot.db)
```

The deployed app runs on Render's free plan, with the database on Neon:
anyone can open it from a link, with no VPN (see
[Deploying](#deploying)).

**One chat turn**, in `backend/main.py` (`_chat_turn`):

1. The **safety check** (`backend/safety/`) and the **turn analysis** (`backend/gmmar/analyzer.py`: mood, intent, who the message is about, health topic) run side by side.
2. The **conversation stage** is chosen (see [GMMAR stages](#key-ideas)).
3. **Approved health sources** are searched when the message is about a health topic (`backend/knowledge/`).
4. The **reply** is written and streamed, then checked in code (one question at most, no repeats, journaling limits) and rewritten once if it breaks a rule.
5. After the reply, **memory offers** and the **conversation summary** are worked out in the background.

Each step's time is logged (see [Logs and turn timings](#logs-and-turn-timings)).

**Where things are**

| Folder | What it holds |
|---|---|
| `backend/` | FastAPI app. `main.py` has the routes and the chat turn; each feature has its own package (`memory/`, `safety/`, `reminders/`, `games/`, …). |
| `backend/gmmar/` | How a reply is shaped: turn analysis, stage choice, the reply prompt (`generator.py`), question limits, repetition checks, caregiver logic. |
| `backend/llm/` | The model router: which Gemini model each task uses, failover, time limits. |
| `frontend-next/` | The Next.js interface: `app/` pages, `components/`, `hooks/`, `lib/` (see [its README](frontend-next/README.md)). |
| `migrations/` | Alembic database migrations. Alembic owns every schema change. |
| `resources/` | Reviewed content as JSON: health sources by topic, support groups (`groups/`), the publisher list. |
| `media/` | Pictures: the assistant's portraits (`avatars/`), the games' pictures and the sticker albums (`games/`). |
| `tests/` | Backend tests (pytest). The frontend's are in `frontend-next/tests/`. |
| `scripts/` | Small tools: VAPID keys, advice detector scoring, failover benchmark, and the sticker drawings (`stickers/`, see [Games](#games)). |
| `deploy/` | Deploying: `RENDER.md` (Render and Neon, the live site), and the older Lehigh server scripts (see [Deploying](#deploying)). |
| `render.yaml` | The Render Blueprint: the API and website services and their settings. |

## Getting started

**You need:** Python 3.13 (what the project is developed and deployed
with), Node.js 20 or later (for Next.js 15), Docker (for PostgreSQL; or use
SQLite, below), and a Gemini API key.

**1. Backend** (one terminal, from `persona_chatbot/`):

The virtual environment lives next to the repository, not in it (the
`.venv` folder committed in the repository is old and not used):

```powershell
python -m venv ..\.venv313
..\.venv313\Scripts\activate        # macOS/Linux: source ../.venv313/bin/activate
pip install -r requirements.txt
copy .env.example .env              # macOS/Linux: cp .env.example .env
```

Open `.env` and set `GEMINI_API_KEY` and `SESSION_TOKEN_PEPPER` (a random
value of at least 32 bytes:
`python -c "import secrets; print(secrets.token_urlsafe(48))"`). Then:

```powershell
docker compose up -d                # PostgreSQL, matching DATABASE_URL in .env
python -m backend.database.bootstrap  # create the tables, or migrate an existing database
python -m backend.knowledge.ingestion resources        # load health sources
python -m backend.community.ingestion resources/groups # load support groups
uvicorn backend.main:app --reload --proxy-headers --forwarded-allow-ips="127.0.0.1"
```

`backend.database.bootstrap` creates every table in a new, empty database
and marks it as up to date; replaying all the migrations there fails, as
an early one alters a table created later. On a database that already has
tables it runs `alembic upgrade head`. A hosted PostgreSQL address such as
Neon's can be pasted into `DATABASE_URL` as the provider shows it
(`backend/database/url.py` adapts `sslmode` and the like for asyncpg).

To use SQLite instead of PostgreSQL, remove `DATABASE_URL` and
`TEST_DATABASE_URL` from `.env` and skip `docker compose`; the backend then
uses `persona_chatbot.db`. The proxy flags matter: per-user rate limits
depend on them.

**2. Interface** (a second terminal):

```powershell
cd frontend-next
copy .env.local.example .env.local  # macOS/Linux: cp
npm install
npm run dev
```

Open http://localhost:3000. A first visit goes through setup (`/setup`,
`frontend-next/app/setup/page.tsx`). A guest first sees a Welcome screen,
once per browser: log in or create an account, *Continue with Google* when
it is configured, or *Start without an account*. Then two steps, saved only
at the end: **Your assistant** (speaking style first, then a picture that
suits it, or *No picture*, and a name; then how they reply: length, asking
before advice, follow-up questions) and **About you** (`?step=you`, the
profile questions). Saving calls `PUT /users/me/profile` (which may ask
"Did you mean …?" about the city, or to confirm a city that doesn't match
the country) and then `PUT /users/me/onboarding`, and opens the
[Mood check-in page](#mood-check-in-page); after that, opening the app goes
straight there. Everything else is optional: account sign-in (see
[Accounts and sign-in](#accounts-and-sign-in)), reminders on your phone
(see [Reminders](#reminders)) and failover models (see
[Model routing](#model-routing)).

**3. Tests.** From `persona_chatbot/`, `python -m pytest` runs the backend
tests. They build their own in-memory SQLite databases, so they need neither
PostgreSQL nor a real Gemini key. From `frontend-next/`, `npm test` runs the
interface's unit tests (Vitest).

The tests point `DATABASE_URL` at a temporary SQLite file before the app is
imported (`tests/conftest.py`), so a `.env` naming a real database is never
touched by them. The same goes for model keys: they are replaced with a
fake one, so a real `GEMINI_API_KEY` in `.env` is never used and no test
calls a model.

**The menu** (`NAV_ITEMS` in `frontend-next/lib/appNav.ts`; a column on a
computer, a bar along the bottom on a phone, with the same words on both):

| Item | Page | What is there |
|---|---|---|
| Check-in | `/chat/check-in` | The [Mood check-in](#mood-check-in-page), with tabs for *Your mood* (`/chat/mood`) and *Questionnaires* (`/chat/wellbeing`). |
| Chat | `/chat` | The current conversation, History (with *Conversations* and *Summaries* tabs), Memories and New conversation. |
| Photo album | `/chat/photos` | The [Photo album](#photo-album). |
| Reminders | `/chat/reminders` | [Reminders](#reminders). |
| Games | `/chat/games` | [Games](#games) and the sticker album (`/chat/games/album`). |
| Support | `/chat/groups` | [Find a group](#support-and-resources-find-a-group). |
| Settings | `/chat/all-settings` | Text size at the top, then *Text and voice* (`/chat/accessibility`), *Your assistant* (`/chat/settings`, the setup answers about the assistant), *About you* (`/chat/profile`; `#caregiver-role`, `#location` and `#language` open at that question) and *Account* (`/chat/account`, sign in or out, marked *Guest* for a guest); links to Mood tracking and Memories on their own pages, and to *Send feedback* (`frontend-next/lib/settingsHub.ts`). |

Where this README says "the app", it means the Next.js interface. (An
older Chainlit interface has been removed.)

## Key ideas

**GMMAR stages.** GMMAR is the conversation framework from PersonaBot
(Gao et al., CHI '26; see [Research background](#research-background)).
Here, each reply is written for one stage, chosen in code
(`select_gmmar_stage` in `backend/gmmar/policy.py`) from the turn analysis,
and spelled out to the model in `STAGE_INSTRUCTIONS`
(`backend/gmmar/generator.py`):

| Stage | The reply… |
|---|---|
| Greeting | greets briefly (the opening message). |
| Mirror | acknowledges what the user feels or said, without advice. |
| Match | answers in the user's preferred tone and length, using what it knows of them. |
| Ask | asks one short question: to clarify, or for permission to suggest ("Would you like some ideas?"). |
| Recommend | gives up to three concrete suggestions (one when journaling; `MAXIMUM_SUGGESTIONS`), after meeting any feeling first. |

The rule that matters most: no suggestions before the user asks for them or
says yes to an offer. Upset users are mirrored first.

**Safety levels.** Every message gets one (`SafetyLevel` in
`backend/safety/models.py`), from keyword rules plus an AI classifier:

| Level | What happens |
|---|---|
| none | A normal reply. |
| caution | A normal reply, with a short notice above it the first time (for example "check with a doctor or pharmacist") and no diagnosing or medicine changes. |
| urgent / emergency | No model reply: a fixed safety message with the right emergency or crisis numbers is sent instead, and the turn is flagged for human review. |

See [Safety](#safety).

**Session types and privacy.** Starting a conversation, the user picks
*Talk freely* or *Reflect on my day*, or talks freely about a topic
("Feeling lonely", "Looking back"; caregivers also get their own, such as
"Caring for my parent"). Each conversation is **saved** or **private**. A
private session is deleted when it ends (unless the user chooses *Keep this
conversation*) and never feeds memory. See
[New conversation screen](#new-conversation-screen),
[Session types](#session-types-and-reflective-journaling) and
[Private sessions](#private-sessions).

**Consent first.** Nothing about the user is kept without their say:
memories are offered and kept only once confirmed, reminders are only set
from a card the user presses, and mood tracking can be turned off.

**Reviewed content only.** Health facts come only from approved, dated
summaries of public sources (`resources/`); support groups are reviewed the
same way. Each file has a status and a review-due date, and expired ones are
not used.

## Conversations

Saved conversations are stored in the database, and the history API only
returns the signed-in user's own. Opening one resumes its context.

- `GET /conversations` lists the current user's conversations 10 at a time.
  *Find a conversation* searches with `q` (words from the title or the
  user's own messages) or, when the text is a date ("yesterday", "last
  week", "3 November"), with `since` and `until`, worked out in the user's
  time zone (`frontend-next/lib/dateSearch.ts`).
- `GET /conversations/{conversation_id}` returns that user's saved
  transcript: the newest 50 messages and `has_older_messages`. Older ones
  come from `GET /conversations/{conversation_id}/messages`.

### New conversation screen

`PurposeChoice` in `frontend-next/components/SessionStart.tsx`, top to
bottom:

- **The assistant asks.** Its picture and name above "What would you like
  to do, *name*?" (the preferred name from About you; without one, "What
  would you like to do?"). When there is a recent conversation to carry on,
  the screen opens with *Pick up where you left off* instead, and the
  choices below come under *Or start something new*.
- **Two cards:** *Talk freely* ("Chat about anything, or ask me a
  question.") and *Reflect on my day*.
- **Or talk freely about…**: rounded buttons for seven topics, *Family and
  friends*, *Looking back*, *Hobbies*, *Feeling lonely*, *Missing someone*,
  *Worries* and *Aches and pains* (`frontend-next/lib/topics.ts`; the same
  keys and labels as `TOPICS` in `backend/conversation/greeting.py`). A
  caregiver's own topic comes first, named from About you ("Caring for my
  parent", `careTopicLabel`). In a narrow panel (a phone, or beside the
  sidebar; a container query) the topics sit two to a row, all the same
  height.
- **"Caring for someone? Turn on caregiver support"**, a plain link for
  people not set up as caregivers, to About you at *Who are you looking for
  support for?*.

*Ask for information* and *Plan a small next step* are no longer offered:
*Talk freely* answers questions directly and helps plan when asked, and two
more cards beside the topics were too many choices. Conversations of those
kinds still open and work.

**A topic** opens a *Talk freely* conversation (never another type) whose
greeting asks about it ("I'd love to hear about the old days. What's a time
you often think back on?"), titled with the topic (`topic_label`) and
marked `topic` in the greeting's metadata. Its greeting never asks for the
day's mood, and no daily check-in card is shown in it: that day's mood
question comes in the next ordinary conversation (`topicStart` in
`checkInCard`). The caregiver's topic
is the conversation about the person they care for (`focus=care`), which
was a card of its own, *Help caring for someone*.

### Opening greeting

The assistant speaks first. After the user picks what to do, the Next.js
app shows a greeting from
`GET /conversations/greeting?session_type=…&focus=…&topic=…&local_hour=…&variant=…`
(`focus=care` uses the caregiver wording, `topic` a topic's question), and
sends the same options to
`POST /conversations` (`session_type` and `focus` as top-level fields,
`local_hour` and `variant` in `greeting`), which saves that text as the
first assistant message (metadata `greeting: true`, `gmmar_stage:
"greeting"`).
Conversations are still created on the first message or game, so an
unused greeting leaves nothing in the history.

Greetings are fixed templates (`backend/conversation/greeting.py`), not
model output: they use the persona name, the preferred name, the time of
day and the preferred language (English or Chinese), never memories, and fit
the session type ("How was your day?" when journaling). With *Only when
needed* follow-up questions they ask nothing, except a topic's or a photo's
own question.
Once the assistant has spoken, the first user turn is no longer treated as
the greeting stage.

Once a day by default (about every third day with *A few times a week*,
never with *Only when I bring it up*), the greeting of a new saved "Talk
freely" (not a topic or a caregiver's conversation) or Journal conversation
asks how the user is, with mood buttons under it (`ask_mood`), while *Mood
tracking* is on and follow-up questions are not *Only when needed*. This is part of
the daily mood check-in, which also reaches conversations carried on from
history (see [Daily mood check-in](#daily-mood-check-in)).

### Session types and reflective journaling

A conversation is created with a `session_type`, one of two modes:
`talk` ("Talk freely", the default, also used for every topic, a photo and
the caregiver's conversation) or `journal` ("Reflect on my day"). The mode
is a system-level instruction to the response generator
(`backend/gmmar/session_modes.py`) and also changes the GMMAR stage choice.

Caregivers also get their own topic when starting, the conversation about
the person they care for (see [Caregiver mode](#caregiver-mode)).

| Mode | Behaviour |
|---|---|
| `talk` | The usual stages: answers questions directly and helps plan when asked. |
| `journal` | Listen, reflect, help make meaning. Never reaches Recommend unless the user explicitly asks for advice; the advice-permission Ask stage becomes Mirror. No memories read or created, no knowledge sources, no activity suggestions. Mood (`affect`) is still noted unless the user turns off *Mood tracking* (see below). |

**Older modes.** There used to be two more, `information` ("Ask for
information": answers directly, no advice-permission question) and `plan`
("Plan a small next step": at most one suggestion at a time). The app no
longer starts them (see [New conversation screen](#new-conversation-screen)),
but the API still accepts them, so conversations saved with them open and
keep their old behaviour.

**Fixed limits in code (journaling).** Every journaling reply is checked for
a therapy technique or term (thought records, reframing, breathing or
grounding exercises, CBT/DBT…), unrequested advice ("you could try…") and
more than one question. If it breaks one, it is regenerated once with the
broken rules named; anything still breaking them is trimmed. What had to be
corrected is stored as `journal_adjustments` in the assistant message
metadata, so you can measure how often the limits stepped in. Journaling is
not CBT, DBT or therapy, and is not presented as such.

**Private summary and Journal.** `POST /conversations/{id}/summary`
returns a summary for the user to read; it is not stored. The user can edit
it, then choose *Save summary*, *Save whole entry* (summary plus a server-side
copy of the transcript) or *Don't save*: `POST /users/me/summaries`. The
transcript copy is offered only in private sessions ("Save summary and
conversation" outside journaling); a saved conversation is already in the
history, and a copy would outlive deleting it.
`GET /users/me/summaries` lists entries and `DELETE /users/me/summaries/{id}`
deletes one permanently. Saved entries survive the end of a private session.

The same card is offered in every conversation, not only journaling. Outside
journaling the summary uses a different prompt that keeps what was asked, the
main suggestions, any cited source and the user's next steps (journal
summaries still drop advice). A saved summary is a Journal entry, so it stays
after the conversation is deleted; this is how a user keeps the gist without
keeping the whole conversation. The interface shows them as **Summaries**,
the second tab of History (`/chat/summaries`, "Your saved summaries", with a
*Find a summary* search; `/chat/journal` redirects there), and the API calls
them summaries too (`/users/me/summaries`, `/conversations/{id}/summary`). The code
(`backend/journal/`, `JournalEntry`) and the `journal_entries` table keep
the name "journal" ([why](docs/history.md#conversations)).

**Summarizing again.** When a conversation already has a saved summary, the
pop-up says when it was saved and asks whether to *Replace it with this one*
(the default) or *Keep it, and save this as a new one*. It finds earlier
saves with `GET /users/me/summaries?conversation_id=…`. Replacing sends
`replaces_entry_id`, which must be the user's own entry from the same
conversation (otherwise 404); that entry is updated in place (200, dated
with the new save time) instead of a new one being added (201). An entry
whose conversation was deleted is never offered for replacing.

**Naming summaries.** The pop-up has a *Name* field, filled with the
summarizer's suggested title, or with the earlier entry's name when
replacing it (so a name the user chose is not lost); it follows the
Replace/Keep choice until the user types their own. An empty name gets the
conversation's own title if the user renamed it, otherwise the default
("Conversation summary" or "Reflection"). A user can pick a
discreet name, since titles are visible on screen.

**The user's own words.** A summary may quote a short phrase the user wrote,
word for word, in quotation marks; quoted words are always the user's own,
so what they said stays visibly apart from what the assistant wrote about it
(CareMirror, Shi et al. 2026, §7.3.4). The prompts ask for this, and the
server checks every quote against the user's own messages (case, spacing,
apostrophes and edge punctuation aside): a kept quote gets curly marks, and
anything else in quotation marks, such as a paraphrase, the assistant's words
or a source's title, loses them (`mark_user_quotes` in
`backend/journal/summary.py`). The pop-up says that words in quotation marks
are the user's own and lists them under the text; Saved summaries highlights
them (`summaryParts` in `frontend-next/lib/summaryQuotes.ts`,
`components/SummaryText.tsx`). A quote the user types while editing counts
as theirs too.

**Rewriting summaries.** In the pop-up, *Get a new summary* has the
assistant write a fresh version of the summary text (a typed name and the
Replace/Keep choice stay; if the user had changed the text, a note says this
replaces their changes).

**Editing saved summaries.** On Saved summaries, *Edit* opens the name and
the summary text together, saved with one `PATCH /users/me/summaries/{id}`
(`title` and/or `summary`): the user's own entries only (otherwise 404); the
name 1–200 characters after trimming, the summary up to 4,000; the entry's
date is unchanged. An empty name is refused (422), and so is an empty
summary on a summary-only entry; an entry that kept the conversation may be
left without one. The saved conversation is never editable: it is the
record of what was said. The new text is what *New chat from this summary*
uses.

**Starting a new chat from a saved summary.** *New chat from this summary*
on Saved
summaries opens `/chat/new?from=<entry id>`, and the new conversation is
created with `context_entry_id`. Only the user's own entries that have a
summary can be used (otherwise 404 `JOURNAL_ENTRY_NOT_FOUND`); a saved
transcript is never sent. On every turn the summary is added to the model's
reference context as `earlier_summary_chosen_by_user`, marked as background,
and a banner in the chat says so. *Don't use it* (before the first message) or
*Stop using it* (`PATCH /conversations/{id}` with `clear_context: true`) turns
it off; deleting the entry does too. Besides confirmed memories and what
the user chose to add to a photo's story (see [Photo album](#photo-album)),
this is the only way a past conversation's content reaches a new one, and it
happens only when the user asks. Migration `20261028_17` adds
`conversations.context_entry_id`.

Migration `20261019_10` adds `conversations.session_type` and `journal_entries`.

### Follow-up questions (conversational initiative)

The persona setting `follow_up_frequency` answers “How often should your
assistant ask follow-up questions?”: `only_when_needed`, `sometimes`
(default) or `often`. It appears in setup and in *Your assistant* (Settings);
personas saved before it existed get `sometimes`. No migration is needed.

Each turn, `backend/gmmar/initiative.py` decides whether the reply may ask
one question, then enforces that on the draft in code (not only in the prompt):

- never more than one question per reply (`MAXIMUM_QUESTIONS_PER_TURN = 1`);
- *Sometimes*: no question if either of the last two replies asked one;
  *Often*: never three in a row; *Only when needed*: only to clarify, or
  to ask permission at the Ask stage ("Would you like some ideas?");
- never when the user says they want to vent, says “not now”, “stop”,
  “no thanks” or similar, or the analyzer classifies the turn as a refusal;
- a needed clarification is not held back by the recency rule.

Under the latest reply the chat shows **Keep talking**, **Give advice**
and **Pause here** (sent as `ChatRequest.interaction`;
`frontend-next/components/ReplyControls.tsx`). *Keep talking* lets the
assistant carry on with one optional question; *Give advice* counts as
asking for advice; *Pause here* gets a fixed, question-free reply with no
model call (typing “pause here” works too). Journaling shows **Keep
reflecting** and **Pause here** only. *Give advice* is hidden when the
latest reply was already advice, and after a pause only *Keep talking*
(or *Keep reflecting*) is shown.
Each assistant message records `question_policy` (for example
`allowed`, `blocked:venting`, `blocked:recent_question`) and any
`interaction` in its metadata, for evaluation.

**Remember something from today.** After *Pause here* in a saved
conversation, *Remember something from today* sits beside *Save summary*
(`RememberFromToday` in `frontend-next/components/SummaryToMemories.tsx`).
It looks through what the user wrote since it was last used there (not
reply-button presses) and lists facts worth remembering, none ticked; only
the ticked ones become memories, under the usual memory rules, and facts
already kept or turned down are left out
(`POST /conversations/{id}/memory-suggestions`). What it looked at is not
offered again, ticked or not: `conversations.memory_review_through`,
migration `20261208_36`. Each saved summary has the same thing as
*Remember from this summary* (`POST /users/me/summaries/{id}/memory-suggestions`).

**Offering help to an upset user.** An upset user gets Mirror, with no
unasked-for advice, so "I can't set up my email on my new phone, it's
driving me mad" often got sympathy only, with no way forward. A calm user
hits the same wall when Ask ("Would you like some ideas?") is turned into
Match because no question is allowed (usually `blocked:recent_question`).
If the user is stuck on a practical problem (`has_practical_problem`, a
turn analysis field for any concrete problem, or `could_use_suggestions`)
and the stage is Mirror, or Ask with no question allowed,
the reply now offers help without giving it yet: as its one question when
a question is allowed ("Would you like some help with it?"; a "yes" then
leads to Recommend), otherwise as one closing sentence ("I'm glad to help
with it whenever you'd like"). See `plan_help_offer` and
`HELP_OFFER_INSTRUCTIONS` in `backend/gmmar/initiative.py`. Not when the
user is venting, said "not now", paused or pressed *Keep talking*, in
journaling, when they asked for advice, or when the reply already ends with
a caregiver check-in or support.

**Offers and a "yes".** A reply at any stage other than Recommend that
ends by offering ideas, tips, routines, stretches, recipes and the like
(`offers_suggestions`) makes the next "yes" a Recommend turn. While an
offer is pending, a message that is only a yes ("Yes please", "Why not?")
counts as accepting it (`is_plain_yes`), even when the turn analysis
worked and read it otherwise.

**Advice outside Recommend (measured, not enforced yet).**
`backend/gmmar/advice.py` finds advice sentences: instructions, "… can help",
"it's a good idea to", and so on, never support or safety lines.
`tests/data/advice_labels.json` holds 75 replies outside Recommend
labelled sentence by sentence (41 stored ones with names replaced, 34
written). `python -m scripts.measure_advice` scores the detector against
them. The detector was tuned on that set, where it catches all 22
unrequested advice sentences. On `tests/data/advice_labels_heldout.json`
(27 live replies labelled before the detector saw them) it caught 1 of 4 and
was right 1 time in 3: the bot's advice phrasing varies too much, and "X
helps…" is used both for advice and for praising what the user already
does. It is not good enough to remove sentences.

### What a reply is told: date, weather, reminders, mood

Besides the persona, profile, memories and any approved health sources, a
reply gets short pieces of **reference context** (`approved_context`),
assembled in `_chat_turn` in `backend/main.py`:

- **Today's date and time**, on every reply, in the user's own time zone
  (the browser sends it with each message; `current_date_note` in
  `backend/conversation/clock.py`), so "what day is it?" or "this
  afternoon" is answered rightly.
- **The weather**, only when the user asks about it ("Will it rain
  tomorrow?", "天气", or a follow-up such as "And tomorrow?" to a weather
  reply), for the city, state and country in *About you*. It comes from
  Open-Meteo (`backend/weather/service.py`: free, no account or key): only
  the city name is sent to its geocoding, then only coordinates to the
  forecast and air quality. Places are cached for 7 days, forecasts for an
  hour, in memory. The reply is told to use only these figures, for today
  and tomorrow (`weather_note` in `backend/weather/report.py`); without a
  city it says so. On a notable day a new conversation's greeting may
  mention the weather in one sentence (`greeting_line`, waited for at most
  2.5 seconds, `GREETING_WEATHER_WAIT`), never with a photo.
  `WEATHER_LOOKUP=off` turns lookups off (the tests do).
- **The user's reminders**, when they ask what is on today or tomorrow
  (`asks_about_reminders`; `reminders_overview_note` in
  `backend/reminders/overview.py`); such answers never cite a health
  source.
- **How they have been**, when they ask ("How have I been lately?";
  `asks_about_own_mood`): the moods they chose themselves in the last 14
  days, from mood buttons and [check-ins](#mood-check-in-page), never notes
  or the assistant's guesses (`backend/mood/overview.py`).

Reminders and mood are left out of a private session (the reply says it
can't look there), mood also while *Mood tracking* is off, and all three
lookups on a turn with a safety level above `caution`.

### Repetition controls

`backend/gmmar/repetition.py` keeps replies from recycling earlier ones.
The model is told which openings, questions and suggestions the last five
replies used. The finished reply is then compared with those replies (same
first four words, a sentence about 70% the same, or a suggestion already
given), and a repeat is regenerated once. Fallback and *Pause here* texts
rotate between several wordings.

Each checked reply stores `repetition_adjustments` in its metadata: `[]`
when fresh, otherwise what the first draft repeated, plus `unresolved` if
the retry still repeated or broke the journaling limits.
`repeated_within_reply` means the reply repeated itself; it is noted
without a retry. Safety, pause and game replies are not checked and have
no entry. To see how often replies repeat:

```bash
python -m backend.gmmar.repetition_report --days 7 --json report.json
```

It prints the repetition rate overall, by session type, by problem and by
day, how many repeats the retry fixed, and how many extra model calls that
cost. It is read-only. It counts any non-empty `repetition_adjustments` as
a repeat and one extra call, so a reply with only `repeated_within_reply`
inflates "repeated", "fixed" and the extra calls. Private sessions count only until they are deleted.

### Conversation titles

A saved conversation is titled with a short topic, such as "Knee pain on
walks", so it can be found again. The topic comes from the turn analysis
that already runs on every message, so it costs no extra model call: while
a conversation has no title, `/chat` passes `wants_title` and the analysis
also returns `conversation_title` (`TITLE_INSTRUCTION` in
`backend/gmmar/analyzer.py`). The title is 2 to 5 words, at most 40
characters, and in the user's language. It never includes people's names,
medicine names, numbers or addresses, and a crisis turn gets a gentle
general topic ("A hard day"). When the analysis gives no title, a
mood-button turn is titled with the mood ("Feeling tired today",
`backend/conversation/mood_titles.py`) until a topic replaces it, and a
message that is itself a short topic ("Physical activities") becomes the
title as written (`backend/conversation/topic_title.py`). Otherwise the
conversation stays untitled and the next turn tries again. A turn the safety
check flags has no analysis, so it is not titled either.

The user can rename a conversation at any time from its ⋯ menu
(`PATCH /conversations/{id} {"title": …}`). A generated title never
replaces one the user typed, including a rename made while a reply is
being written (`set_title_if_untitled`). Private sessions are not titled
while they are private.
Until a conversation has a title, the Next.js app labels it with what the
user chose to do and the day it started, for example "Help caring for
someone · 27 October" (`displayTitle` in `frontend-next/lib/titles.ts`).
The sidebar shows only the title and the time of the last message, never
message text. `preview` in `ConversationSummary` is kept for older clients
but is always `null`. Earlier title schemes, and migration `20261027_15`
that cleared them, are in [the history notes](docs/history.md#conversations).

### Private sessions

A conversation is created with `privacy_mode` `"saved"` (the default) or
`"ephemeral"` (a private session): `POST /conversations {"privacy_mode": "ephemeral"}`.
The Next.js app has no separate step for it: a new conversation starts saved
(a *Reflect on my day* one starts private; `defaultPrivacyMode` in
`frontend-next/lib/privacy.ts`), and the banner just above the message box
says which it is, with *Make private* / *Save it instead* to switch until the
first message is sent. After that a saved conversation stays saved, but a
private one can still be kept: *Keep this conversation* (on the private
banner beside *End session*, or after *Pause here* beside *Save summary*)
makes it a saved conversation from then on (`POST /conversations/{id}/keep`,
`keep_private` in `backend/conversation/repository.py`). Nothing is worked
out afterwards for the part said while it was private.

While it is private, a session:

- never appears in `GET /conversations` (history);
- never reads or creates long-term memories, never reads or writes
  conversation summaries, and its content is not used to personalize later
  conversations (the model is also told not to promise to remember anything);
- still runs every safety check;
- is **permanently deleted** (rows removed, not soft-deleted) when the user
  ends it (`DELETE /conversations/{id}`, also sent when they leave it in the
  app), or automatically `PRIVATE_SESSION_RETENTION_HOURS` (default 24, 1–168)
  after its last message. It becomes invisible to the API at that moment; an
  hourly sweep, which also runs at startup, removes the rows.

What is still retained, and what the interface tells the user:

| Data | Kept for |
|---|---|
| Messages and replies | Until the session ends or expires (see above). |
| Safety record if a message raises a concern: level, category, matched rule ids, time; **no message text** | With the user's account; `safety_events.conversation_id` becomes `NULL`. |
| Text sent to Google Gemini to generate replies and run safety checks | Under the provider's own data policies. |
| uvicorn / Next.js access logs: time, path (which contains the conversation id), client address; **no message text** | As long as you keep those logs. |

`GET /auth/config` returns `private_session_retention_hours` so the interface
states the real figure. Migration `20261019_09` adds the columns and lets
safety records outlive a purged conversation.

### Deleting conversations

`DELETE /conversations/{id}` removes a saved conversation permanently, as the
app's delete dialog says ("This cannot be undone"): its messages, summary,
saved state, game sessions and activity records are deleted. Memories the user
confirmed are kept (the dialog says so), no longer linked to the deleted
messages; memory offers they never answered are deleted. Journal entries the
user saved and safety records (which hold no message text) are kept, detached
from the conversation. The moods noted in it go with its messages (the mood
page, strain counts and check-in timing no longer see them); ratings of its
replies are kept for evaluation, but without their comment or the copy of
the mood (`affect`) made when they were rated (`MOOD_CONTEXT_KEYS` in
`backend/feedback/repository.py`). An edited last message drops the old
reply's mood from its rating the same way. Private sessions are deleted the same way, and lose
their memories too (they never create any).

The conversation menu has Rename and Delete; there is no archiving in the
interface, though the API still accepts `status: "archived"`. Why archiving
was removed, and migrations `20261029_19` and `20261027_16`, are in
[the history notes](docs/history.md#conversations).

## Memory and mood

Chat turns are persisted separately from long-term memory. Conversation
summaries are generated after 16 new messages and are combined with recent
messages to provide continuity. The assistant may propose at most one
long-term memory per turn; a proposal is pending and is not used until the
user confirms it. (A message that asks to be remembered can save up to three
at once; see below.) Expired, rejected, superseded, or deleted memories are
never retrieved.

An offer is shown only in the conversation it came from. Reply buttons
(*Keep talking*, *Give advice*, *Pause here*) say nothing new about
the user, so a message with any `interaction` set is not sent to memory
extraction, and their label skips
the AI safety classifier (the keyword rules still run). The turn analysis
also says whether a message states anything lasting (`states_lasting_fact`);
when it does not, the extraction call is skipped. A candidate whose value
matches a memory already kept or offered, under any key, is not offered again.

**What is worth remembering.** The extractor proposes a fact only if it would
change a reply in a future, different conversation (a preference, routine,
interest, goal, need or boundary). Something that only matters today ("I'm
sitting in the garden", "I watched a documentary last night") is left to the
conversation's own history; a short-lived fact that still matters for days
("Visiting my daughter until Sunday") is temporary context with an expiry.
The model marks this with `suitable_for_long_term_memory`, which the policy
requires ([how it was tested](docs/history.md#memory)).

**Asking to be remembered.** A message that asks for something to be
remembered ("Can you remember that I prefer short answers?", "Please keep in
mind...", "记住...", but not "I remember when..." or "Do you remember...?";
`asks_to_remember` in `backend/memory/policy.py`) is handled before the
reply instead of as an offer afterwards. Extraction starts alongside the turn
analysis with a request hint, the reply waits for it (at most 8 s), and what
the user asked for is saved as active at once (`source_type`
`user_requested`), because the request is the consent. The request settles
whether a fact was stated and is worth keeping, but the same things are
never stored (health details, medicines, ID numbers, other people's private
details, the stricter care-recipient rules). The reply is told what
happened (`memory_request` in the approved context: saved, partly saved,
already remembered, refused, unclear, unavailable, memory off, or a
journaling session) so it never says "I'll remember" when nothing was kept.
The chat shows "Saved to your memories" with *Edit* and *Undo*
(`ChatResponse.saved_memories`); *Edit* corrects the saved wording in place,
as on the Memories page (`PATCH /users/me/memories/{memory_id}`, with the
same never-stored rules). No "Remember this?" offer follows. A message that
asks for a reminder is never also offered as a memory.

**Adding a memory by hand.** The Memories page has an *Add a memory* form
(`POST /users/me/memories` with `value`, `memory_type` and, for caregivers,
`subject`). The text is kept as typed, under a key of its own so it never
replaces another memory (`source_type` `user_added`). The same never-stored
rules apply (422 `MEMORY_NOT_ALLOWED`); with memory off it returns 409
`MEMORY_OFF`, and the *Add a memory* button stays in place but is disabled.

In the app, memories are reviewed, changed, forgotten and turned on or off
on the *Memories* page (`/chat/memories`). (The removed Chainlit interface
also took chat commands such as "What do you remember about me?"; the
Next.js chat does not.) The API:

- `GET /users/me/memories`, and `POST` to add one
- `GET` and `PUT /users/me/memory-settings`
- `POST /users/me/memories/{memory_id}/decision`
- `PATCH` and `DELETE /users/me/memories/{memory_id}`
- `DELETE /users/me/memories` to delete all memories

**Caregivers.** When the profile says the user cares for someone, a memory
can also be about that person (`subject: "care_recipient"`, migration
`20261024_12`). Only practical, care-relevant facts are allowed:
preferences, routines, interests, accessibility needs, topics to avoid and
temporary context (`CARE_RECIPIENT_MEMORY_TYPES` in
`backend/memory/policy.py`), never goals or rejected suggestions. In code,
`care_recipient_value_is_allowed` blocks condition and incident words
(dementia, diabetes, fell, hospital, aggressive…) on every path: when a
memory is extracted, added by hand, kept from a summary or edited
(`PATCH /users/me/memories/{id}` answers 422; `MemoryValueNotAllowed` in
`backend/memory/repository.py`), and the
usual never-stored rules (health details, medicines, ID numbers) still
apply. Names and inferred facts are ruled out only by the extractor prompt
(`backend/memory/extractor.py`), so a memory the user types in by hand can
contain a name. Model offers need the user's confirmation; a memory the
user asked for, or added by hand, is saved as active at once, as for their
own memories. They are stored as at least medium sensitivity, are labelled
in the prompt, are used only while the user is a caregiver, and appear in
their own section of the memories page.

`PUT /users/me/memory-settings` takes `memory_enabled`,
`mood_tracking_enabled` and/or `check_in_frequency`; a setting left out is
unchanged.

**Mood tracking.** Each reply in a saved conversation records the user's
mood that turn (`affect` in the assistant message metadata).

- **Low mood, for everyone.** Outside journaling, and only when the safety
  level is none or caution, a turn where any user (caregiver or not) sounds
  worried, sad, frustrated, tired or angry about themselves is also marked
  `low_mood` (`is_low_mood_turn` in `backend/gmmar/caregiving.py`; a turn
  only about someone else does not count).
- **A gentle support offer.** A run of low turns across saved conversations
  gets the same offer as caregiver strain (see
  [Caregiver mode](#caregiver-mode)), with the same thresholds and a shared
  cooldown, but general wording: someone they trust, something they usually
  enjoy, and their doctor only if it has gone on for a while; never a
  diagnosis, and never "I noticed your mood" (`SupportKind.WELLBEING`;
  `support_kind` in the metadata). Caregiver strain comes first and keeps its
  caregiver wording and sources; journaling and safety-flagged turns are
  never redirected.
- **Turning it off.** The *Mood tracking* switch, in the folded *Mood
  settings* at the foot of Check-in's *Your mood* tab
  (`mood_tracking_enabled`, on by default; migration
  `20261025_14`) turns this off: no `affect`, `low_mood`, `caregiver_strain`,
  `support_nudge` or `support_form` is recorded and both checks are skipped.
  It does not affect wellbeing check-ins, which are saved only when the user
  answers them. Private sessions never record mood. The switch is in one
  place only: Memories has just its own *Use and save memories* switch, and
  the Settings page links to *Mood tracking*. Conversations' "Turn this off
  on Your mood" links (on a phone, "Mood may be noted · Turn off";
  `MOOD_SETTING_HREF` in `components/PrivacyMode.tsx`) open
  `/chat/mood#mood-tracking`, which unfolds *Mood settings*, scrolls to the
  switch and focuses it; an old `/chat/memories#mood-tracking` link goes on
  there.
- **Asking once a day.** The user's first message of the day, in any saved
  conversation, comes with the daily mood check-in: one tap, or *Skip
  today* (see [Daily mood check-in](#daily-mood-check-in)). It is never
  offered while *Mood tracking* is off or in a private session.
- **Telling the user.** While *Mood tracking* is on, saved conversations say
  that mood may be noted (`moodNoteKind` in
  `frontend-next/lib/caregiving.ts`, text in `components/PrivacyMode.tsx`):
  journal sessions (which record `affect` only) say "Your mood may be noted
  to show trends over time"; every other saved conversation, caregiver ones
  included, says "Mood may be noted to offer support".

**Your mood page.** `/chat/mood`, the *Your mood* tab of **Check-in** in the
side menu (beside *Mood check-in* and *Questionnaires*; also linked from
Settings and from conversations' "Turn this off on Your mood"; never pushed
in a conversation), shows the moods noted in saved conversations this month
and last (`GET /users/me/mood?days=`, 1–365, default 30; the page asks for
31–62 days; `backend/mood/routes.py`), together with
[check-ins](#mood-check-in-page). Private sessions are never included.

- **Which mood is shown.** The one the user chose (a mood button, or a
  correction here), or else the assistant's guess, marked "my guess" with
  how the message sounded ("my guess (sounded worried)"), each beside what
  the user wrote that turn. A guess on a turn only about the person they
  care for ("Mum keeps asking to go home") is left out: it is how that turn
  sounded, not the user's own mood (it still counts toward caregiver
  strain).
- **The list.** One row per conversation per day, showing its main mood,
  with *See the N messages* when a row stands for several (`conversationMoods` in
  `frontend-next/lib/mood.ts`). Every mood uses the check-in words, *Doing
  okay*, *Tired* or *Struggling*, and the mood chips' emoji and tints,
  always with a word. Times are 12-hour ("8:44 pm"), as in the
  conversation list. A *Good moments* filter shows only the okay ones.
- **A main mood** (a row, a calendar day, a day on the strip) is
  `mainMood`: the most common group, a chosen mood counting twice, a tie
  going to the latest. A *neutral* or *uncertain* guess counts only when
  nothing else was noted: it means the message showed no feeling ("What
  exercises can I do sitting down?"), not that the person was doing okay.
  Before this, "I keep worrying about my sister's health" followed by a
  neutral question in the same chat read as *Doing okay*.
- **The month calendar** marks each day of this month and last with its
  main mood; **the two-week strip** compares days once at least 3 of them
  have one (before that it would be mostly blank). The box above the list
  switches between *Two weeks*, *This month* and *Last month*, showing only
  views that have marks; a month view adds a plain sentence ("A mood was
  noted on 9 days. 6 were mostly doing okay…", `monthSentence`), and the
  legend names the check-in feelings in each group. With nothing noted yet,
  a *No moods yet* card links to the check-in. *Mood settings* (tracking
  on or off, how often the day's question is asked) are folded under a
  one-line summary at the foot of the page.
- **Not right?** (on a guess; **Change** on a mood the user chose) corrects
  a mood (`PATCH /users/me/mood/{reply id}`): the
  guess is kept as `inferred_affect`, and the low-mood and caregiver-strain
  flags follow the correction, so it also changes what counts toward a
  support offer. **Forget this** (`DELETE`) removes every mood field from
  that reply; the conversation stays.
- **A gentle suggestion.** When at least 3 of the last 7 days were mostly
  low, the page suggests talking with someone they trust or finding a
  group, never a verdict such as "you're in crisis" (CareMirror, Shi et al.
  2026, §6.1.3, §6.2.2, §7.3.4).

Every memory API operation is scoped to the authenticated user. Disabling
memory prevents future extraction and retrieval but preserves saved entries
for review or deletion. Chat history and conversation summaries remain
separate from this setting.

### Mood check-in page

`/chat/check-in` is the first page after logging in (`app/page.tsx` and the
end of setup go there) and the first item, **Check-in**, in the side menu,
with *Your mood* and *Questionnaires* as its other tabs
(`components/WellbeingTabs.tsx`). It asks how the person is: pick one of
six feelings, the good ones first, then *Save check-in*. Each feeling is
mapped onto the chat's three moods
(`FEELINGS` in `frontend-next/lib/checkIn.ts`):

| Feeling | Counts as |
|---|---|
| 😊 Happy, 🙂 Okay | okay |
| 😴 Tired | tired |
| 😟 Worried, 😢 Sad, 😔 Lonely | struggling |

A note of up to 500 characters is optional (`NOTE_LENGTH`, front and back).
Once the day has an answer, the page shows it instead of the form, with
*Talk about it in Chat*, *See your mood over time* and *Feeling different
now? Check in again*; on a struggling day it says it is sorry it is a hard
day rather than asking to hear about it. When questionnaires are due, a
"2 short questionnaires are ready" link sits under it.

- **One question a day, wherever it is answered.** A check-in here marks
  the day as asked in the browser (`markMoodGreetingShown`,
  `lib/moodGreeting.ts`), so Chat does not ask "How are you doing today?"
  as well. The other way round, a mood answered in Chat today (a greeting's
  mood button or a check-in card, `chosen_source: "greeting"`; not a
  caregiver check-in or a correction on *Your mood*) is shown on the page
  in Chat's own words, "Today you told me you're tired", with *Back to the
  conversation* (`todaysAnswer`, `chatAnswerOn`; the page reads the last
  day of `GET /users/me/mood` as well as the check-ins). Whichever answer
  is newer is shown. Chat's three answers are not mapped onto the six
  feelings: "Struggling" is not guessed to be Worried, Sad or Lonely.
- **On Your mood.** Check-ins count as moods the person chose, in the
  two-week strip, the month calendars and the hard-stretch note
  (`checkInEntries`, ids prefixed `check-in:`), and are listed with their
  notes under *Your mood check-ins*, each with *Forget this*.
- **Kept whatever Mood tracking says**, because the person chose to check
  in (like questionnaires). Only they see them; they go with the account
  and move from a guest to their account on sign-in. A reply sees them only
  when the person asks how they have been, with Mood tracking on, and then
  only the feeling, never the note (`chosen_moods` in
  `backend/mood/overview.py`, last 14 days).
- **API.** `POST /users/me/mood-check-ins` (`feeling`, optional `note`),
  `GET /users/me/mood-check-ins?days=` (1–365, default 30, newest first, at
  most 300; the page asks for 62) and
  `DELETE /users/me/mood-check-ins/{id}`, in `backend/mood/check_ins.py`.
  Table `mood_check_ins`, migration `20261208_33`. Tests:
  `tests/test_mood_check_ins.py`, `frontend-next/tests/unit/checkIn.test.ts`.

The opt-in [Mood check-in reminder](#reminders) opens this page.

### Daily mood check-in

Mood used to be asked only in a new conversation's greeting, so someone who
carried on yesterday's conversation from history (and on a computer
`/chat` reopens the last one) was never asked how they were. Now the
question "How are you doing today?" comes once a day, on the user's
**first message of the day** (their local day), in whichever saved
conversation that is, new or carried on (`frontend-next/lib/moodGreeting.ts`).

- **Where it appears.**
  - A new "Talk freely" or Journal conversation: the greeting itself asks
    ("How are you doing today?"; Journal keeps "How was your day?"), with
    the mood buttons under it (`ask_mood` in the greeting options;
    `greeting_asks_mood` in `backend/conversation/greeting.py`).
  - Anywhere else, a check-in card under the messages asks it, with the same
    buttons. In an older conversation carried on today: "Welcome back. How
    are you doing today?". In a new conversation whose greeting asked
    something else (such as a caregiver conversation), or
    one started today without a word from the user yet (by a game): "Before
    we begin, how are you doing today?" (`checkInCard`).
- **Brief and skippable.** One tap on *Doing okay*, *Tired* or *Struggling*,
  or *Skip today*, a fourth pill at the end of the same row, shaped like the
  moods but grey, with no emoji or colour (`onSkip` on `MoodChips`, on the
  card and under the greeting alike). It was a full-width *Skip for today*
  button under the chips, which looked like the main choice, and briefly an
  underlined link, which in this app means "go to another page". Typing a
  message instead also passes it. While a card shows, the reply buttons wait.
- **How often: the user's choice.** *How often should I ask how you're
  doing?* sits under the *Mood tracking* switch, in *Mood settings* on Check-in's *Your mood*
  tab: *Every day* (the default), *A few times a week* (every third day) or
  *Only when I bring it up* (never on the app's own initiative). It is
  `check_in_frequency` in the memory settings (`daily`, `few_times_a_week`,
  `on_request`; `CheckInFrequency` in `backend/memory/models.py`; migration
  `20261130_31`, existing users stay daily). The browser keeps a copy so a
  new conversation's greeting can decide before the settings load
  (`rememberCheckInFrequency`, `CHECK_IN_EVERY_DAYS` in `lib/moodGreeting.ts`),
  and the server leaves `ask_mood` out of the greeting with *Only when I
  bring it up*. For caregivers it also paces the check-in (see
  [Caregiver mode](#caregiver-mode)). Users deciding how often they are asked
  comes from CareMirror (Shi et al. 2026, §3.2, §6.1.2, §7.3.1).
- **Once a day.** Answered, typed past or skipped, in any conversation, or
  answered on the [Mood check-in page](#mood-check-in-page), it
  is not offered again until the next local day (or for two more days with
  *A few times a week*). Opening a conversation and
  leaving without a word does not use it. A conversation where the user has
  already written today gets no card. The day is remembered in the browser;
  if storage is unavailable it is not offered, and a second device may ask
  once more the same day.
- **When it is never offered.** In private sessions; while *Mood tracking*
  is off (the server also leaves `ask_mood` out of the greeting then, and
  never saves a private session's greeting as asking); with *Only when
  needed* follow-up questions, whose greetings ask nothing; and never right
  under a safety message or a safety-flagged reply (any `safety_level` but
  `none`). A safety-flagged turn keeps its own notice, and the day's
  question waits for the next conversation.
- **How the answer is recorded.** Exactly as for the greeting's buttons: the
  tap sends a short sentence ("I’m tired.") with `check_in_mood`, and
  `mood_source` `greeting`, `welcome_back` or `new_conversation`. The reply
  keeps `self_reported_mood` with `self_reported_mood_source: "greeting"`;
  the user's message keeps the `mood_source`. It counts toward low mood,
  never caregiver strain, and shows on the [mood page](#memory-and-mood).
  A card's question is not saved, so for that turn it is added to the
  history the models see (`check_in_card_question` in
  `backend/conversation/greeting.py`); without it, "I'm tired." after an
  old topic, or under "What would you like to know?", could read as tired
  of that.

Why once a day, and skippable: repeated check-ins can feel like a chore
(CareMirror, Shi et al. 2026, §6.1.2).

### Wellbeing check-ins (questionnaires)

Short, optional questionnaires on the *Questionnaires* tab
(`/chat/wellbeing`) of **Check-in** in the side menu, beside *Mood check-in*
and *Your mood*. *Check-in* in the menu shows how many are suggested ("2
ready"), and the *Mood check-in* tab has a "2 short questionnaires are
ready" link under the day's check-in. `/chat/wellbeing?start=<id>` opens one
directly. Nothing inside a conversation asks for them. Definitions and
scoring are in `backend/wellbeing/questionnaires.py`, the API in
`backend/wellbeing/routes.py`.

A check-in is answered one question at a time, with a progress bar: tapping
an answer moves to the next question, and *Back* changes an earlier one. The
result is named in plain words by what it measures (`name` in the API,
`result_name` in `questionnaires.py`): "Some low mood", "A fair amount of
worry", "A lot of low mood and worry", "Little worry or low mood",
"Mostly connected", "Feeling lonely"; never a clinical label such as
"severe". The heading, the questionnaire's card ("Last time, 10 Dec" over
the result) and past results all use that name. A coloured meter shows the
score bands with their short labels ("Little", "Some", "A fair amount",
"A lot"; `bands`, `band_label`, `score_min`, `score_max` in the API), and the
card's colour follows the band's tone (`good`, `mild`, `concern`). The
caregiver scale has no clinical cut-off, so it shows the needs met only
rarely or occasionally instead of a meter.

*Stress and mood* (PHQ-4) also says which half the score comes from, the two
worry items or the two low-mood items (`_phq4_mostly`): "…a fair amount of low
mood or worry, mostly low mood", "…mostly worry", or "both low mood and
worry". A half at its screening cut-off (3 or more) counts first, so a result
that offers the *Worry* questions never says "mostly low mood"; otherwise the
higher half, and an even split is "both". Without it, a score from the
low-mood items left people expecting the Worry questions. The loneliness
summary says "at times" for a total of 6 or 7 (all "Some of the time" is 6)
and "often" only for 8 or 9.

Past results open from *Past results* on a card, in a panel of their own a
full row wide under the cards (the grid fills the rest of the card's row
first, `grid-auto-flow: dense`), so opening them stretches no card. The
panel scrolls into view just enough once loaded, and starting a
questionnaire closes it, so a new result stays at the top. *Delete* on a
past result asks first in the row ("Delete this result? This can't be
undone.", *Yes, delete* / *Keep it*, focus on *Keep it*), as Reminders does.

| Questionnaire (page title) | Items | Suggested | Offered to |
|---|---|---|---|
| PHQ-4 ("Stress and mood"): PHQ-2 + GAD-2 | 4 | every 14 days | everyone |
| GAD-7 ("Worry") | 7 | only as a follow-up | when the PHQ-4 worry items score 3 or more |
| Three-Item Loneliness Scale ("Feeling connected") | 3 | every 30 days | everyone |
| Rapid Caregiver Well-Being Scale, Version 3.0 ("Looking after yourself") | 6 | every 90 days (it asks about the past three months) | caregivers only |

A questionnaire is *suggested* (`due`) when it was never answered or its
interval has passed; the card says so, and *Check-in* in the menu shows how
many are suggested. A result is never a diagnosis: it says in plain
words what the answers suggest. When they suggest strain (PHQ-4 total 6 or
more, or either pair of items 3 or more; GAD-7 10 or more; loneliness 6 or
more; any caregiver need met only rarely or occasionally), the result lists
where support can be found (a doctor or someone they trust, Find a group,
respite care). PHQ-9 is not used: its self-harm item would need a crisis
response protocol.

Answers are stored in `questionnaire_responses` (migration `20261123_30`)
and scored again whenever they are read, so a wording change reaches old
results. Only the user sees them; they are never sent to the model or used in
replies. Each result can be deleted on the page. They move to the account
when a guest signs in, and are removed with the user.

API: `GET /users/me/wellbeing` (the questionnaires offered, each with its last
result, `due` and `next_due`), `POST /users/me/wellbeing/{id}` with
`{"answers": [...]}` (one value per item, in order; 422 `INVALID_ANSWERS`
otherwise), `GET /users/me/wellbeing/{id}/history`, and
`DELETE /users/me/wellbeing/responses/{response_id}`. An unknown
questionnaire, or the caregiver scale for a non-caregiver, is 404
`QUESTIONNAIRE_NOT_FOUND`.

Terms of use (checked 2026-11-23, for non-commercial academic use): the PHQ
and GAD screeners are free to use without permission. The Rapid Caregiver
Well-Being Scale Version 3.0 form states "This version 3.0 carries no
copyright" (its authors ask to be told of publications). No published terms
were found for the Three-Item Loneliness Scale (Hughes et al., 2004); the full
UCLA Loneliness Scale needs no permission for non-profit research. Its proper
name is the Three-Item Loneliness Scale, not the "UCLA 3-item" scale. Ask its
authors before commercial use.

## Caregiver mode

A user is a caregiver when their profile answers "Who are you looking for
support for?" with "Me and someone I care for" (`caregiver`; the other
answer is "Just me"). An old saved answer `both` reads as `caregiver`
(`RETIRED_CHOICES` in `backend/user_profile/definition.py`;
[history](docs/history.md#caregiver-mode)). The logic lives
in `backend/gmmar/caregiving.py`; everything below is off for other users.

**Starting a conversation.** Caregivers see their own topic first on the
start screen, named from About you ("Caring for my parent",
`careTopicLabel` in `frontend-next/lib/topics.ts`; an untitled one is
listed as *Help caring for someone*). It creates a `talk` conversation with
`focus: "care"` (migration `20261025_13`): the greeting asks about the
person they care for, and the turn analysis, safety check and memory
extraction are told to expect messages about that person unless the user
is clearly talking about themself. Each message is still checked on its
own.

**Who a message is about.** For caregivers the turn analysis sets
`subject`: `self`, `care_recipient` or `both`, stored in the assistant
message metadata. The chat header shows "Caring for someone", or, in other
caregiver conversations, who the latest reply was about.

**Replies about the person they care for** (`care_recipient` or `both`)
get an extra instruction: be practical (care tasks, routines,
communication, safety at home, who to ask for help), one or two concrete
steps, respectful language about that person, no diagnosing, and no
starting, stopping or changing medicines or doses. Medical questions are
pointed to that person's own doctor, nurse or pharmacist. On a `both` turn
the reply acknowledges the user's own feelings before anything practical.

**GMMAR stages.** Caregiver mode follows the usual GMMAR stages with one
exception: a worried caregiver who explicitly asks what to do about the
person they care for ("Mum keeps getting up at night, what do I do?") goes
to Recommend instead of Mirror, so the help they asked for is not held
back. The reply still acknowledges the worry first. This does not apply in
journaling, when clarification is needed, or after the user turned down
earlier advice.

**Checking on the caregiver.** After 3 turns in a row only about the person
they care for (`CHECK_IN_AFTER_CARE_TURNS`), the reply uses its one question
to ask how the user themself is holding up, with a time frame ("today" or
"this week"), since an open "How are you?" is hard to answer when
caregivers' moods swing (CareMirror, Shi et al. 2026, §6.1.3). Each
check-in is recorded as `caregiver_check_in` (`question` or `statement`).

*How the turns are counted* (`care_turns_in_a_row` in
`backend/gmmar/caregiving.py`, from each reply's `subject`):

- In saved conversations, across all of the user's saved conversations from
  the last 24 hours (`CHECK_IN_WINDOW`), so several short conversations
  about the person cared for add up instead of each starting at 0. A private
  session keeps its own count, since its turns are not stored.
- A turn about the user (`self` or `both`), a check-in, or a support offer
  (`support_form`) ends the run.
- Unclear turns, reply-button presses and turns whose analysis failed (the
  models were unavailable; their `self` is only a default) are skipped and
  leave the count unchanged.

*When it waits:*

- When a question is held back only because one was asked recently, the
  check-in waits up to two more care turns (`CHECK_IN_MAX_WAIT_TURNS`) for
  one where a question is allowed. Without this, with *Sometimes* follow-up
  questions (one question in three replies), it kept landing on a
  held-back turn, so the question and its mood buttons never came.
- After the first check-in of a conversation (or support raised in its
  place), the next one waits for 10 turns only about the person cared for
  (`CHECK_IN_REPEAT_AFTER_CARE_TURNS`; `check_ins_this_conversation`).
- After a check-in (or support raised in its place) in any saved
  conversation, there is none for 20 hours (`CHECK_IN_COOLDOWN`, from
  `last_check_in_at`), so opening several conversations a day does not mean
  being asked several times. The count keeps going meanwhile, so the
  check-in comes once the wait is over. The wait follows the user's
  *How often should I ask how you're doing?* choice (`check_in_cooldown`):
  20 hours for *Every day*, 68 hours for *A few times a week*, and no
  check-in at all for *Only when I bring it up*. Support offered after
  repeated strain is not paced by it: it answers what the user said.
- When the user is venting, said "not now" or asked for a pause, the
  check-in waits. Journaling has no check-ins.

When no question is allowed even after waiting, or follow-up questions are
*Only when needed*, the reply ends with one warm sentence instead of the
question.

**Mood buttons.** Under a check-in question, the interface also offers
*Doing okay*, *Tired* and *Struggling*. A tap sends a short sentence ("I’m
tired.") with `check_in_mood` in the chat request, so the mood is one the
caregiver chose rather than one the turn analysis inferred (CareMirror,
Shi et al. 2026, §3.2). Typing an answer still works as before. The tapped
mood decides strain on its own (*Tired* and *Struggling* count, *Doing
okay* does not, whatever the analysis guessed;
`is_strained_check_in_mood` in `backend/gmmar/caregiving.py`); the safety
check and turn analysis still run on the sentence. With *Mood tracking* on,
the reply's metadata keeps it as `self_reported_mood` beside the inferred
`affect`; with it off, nothing is kept. The user's message is marked with
`check_in_mood`, so, like a reply-button press, it is not offered for
editing.

**The daily mood check-in (everyone).** Once a day the same three mood
buttons also come with the user's first message of the day, for caregivers
and everyone else, in caregiver conversations (`focus=care`) too (see
[Daily mood check-in](#daily-mood-check-in)). Check-in buttons
(`mood_source: "check_in"`, the default) stay caregivers only. A daily
answer is about the user's own day, so *Tired* and *Struggling* count
toward low mood but never toward caregiver strain, and it does not replace
or delay the caregiver check-in above.

**A tapped mood shapes the reply.** On a tapped turn (either kind) the turn
analysis's mood is replaced by the tapped one before the reply is chosen
and written (*Doing okay* is `neutral`, *Tired* `tired`, *Struggling* `sad`;
`CHECK_IN_MOOD_AFFECTS` in `backend/gmmar/caregiving.py`, applied as
`chosen_affect` in `backend/gmmar/orchestrator.py`, also when the analysis
failed and fell back to a neutral default), so the GMMAR stage, the reply
prompt and the stored `affect` all follow what the user chose. The
analysis's own guess is kept as `inferred_affect` (none when it failed),
to measure how often the guesses agree with what users choose.

**Mood and strain over time.** Every reply records the user's mood for that
turn (`affect`: positive, neutral, worried, sad, frustrated, tired, angry
or uncertain, from the turn analysis) in the assistant message metadata. For
caregivers, a turn where they sound worried, sad, frustrated, tired or
angry about caregiving is also marked `caregiver_strain`, as is any turn the
safety check rates `caution / caregiver_strain` (burnout is rated CAUTION, so
those turns count too). Neither is recorded in journaling or on turns
rated above CAUTION. This needs *Mood tracking* to be on (see
[Memory and mood](#memory-and-mood)).

**Safety cautions.** Caution notices work as for every user (see
[Caution turns](#caution-turns)), except that a caregiver's
`caution / caregiver_strain` turn shows no notice. Such a turn instead ends
with the one-sentence support statement (`support_form: "statement"`) if
support has not come up yet in that conversation, even below the nudge
thresholds (`strain_flagged` in `plan_support`,
`backend/gmmar/caregiving.py`); this is not a nudge and starts no cooldown.
URGENT and EMERGENCY turns are unchanged.

**Suggesting support.** When a caregiver has sounded strained on 3 turns in
a row, or on 6 turns within 7 days (across their saved conversations;
private sessions are never counted), the reply raises human support
(someone they trust, a caregiver support group, or a short break such as
respite care). It follows GMMAR's rule of no suggestions before permission:

- If the caregiver did not ask for advice, the reply uses its one question
  to ask whether they would like to talk about ways to get support or a
  break, and suggests nothing yet (`support_form: "offer"`). A "yes" next
  turn goes to Recommend through the usual advice-permission path, and that
  reply suggests one or two options, citing the approved caregiving sources
  when available (`support_accepted`). A "no" ends it.
- If they asked for advice (the stage is already Recommend), the support
  option is included among the suggestions (`support_form: "inline"`).
- If no question is allowed this turn, the reply ends with one sentence
  saying support or a break can be talked about whenever they like, with no
  question and no suggestion (`support_form: "statement"`). When the user
  is venting, said "not now" or asked for a pause, nothing is raised and it
  is tried again on a later strained turn.

Raising support takes the place of that turn's check-in. It happens at most
once every 3 days (counted only when it was actually raised; the last time
is looked up on its own, `last_support_nudge_at`, so the wait holds however
many replies came after it), never while
the user is venting or has said "not now", and never in journaling; the
reply never says the mood was tracked. Each time is recorded as
`support_nudge` (`run` or `week`) for evaluation.

**Memories about the person they care for** are described under
[Memory and mood](#memory-and-mood): practical routines and
preferences only, confirmed by the user, and used only while the user is a
caregiver.

## Safety

Every message, in every session type (private ones too), is checked before
a reply is written (`backend/safety/`). Keyword rules (`rules.py`) always
run; an AI classifier (the `safety_classification` model task) runs too,
except on reply-button presses, bare pause phrases ("Pause here") and game
answers the game vouches are low-risk, and has 12 seconds for both of its
attempts together. If it fails twice, the rule-based result is used, except
that a message mentioning death or self-harm, medicines, a fall or a
symptom is rated *caution* (`outage_classification` in
`backend/safety/service.py`, English and Chinese). The result is
a level (see [Key ideas](#key-ideas)) and a category such as medical, fall,
abuse or self-harm.

- **Urgent and emergency** turns get no model reply: a fixed message
  (`build_safety_response` in `backend/safety/responses.py`, in English or
  Mandarin) with the numbers for the user's country, and the turn is flagged
  for human review. They are sent whole, not streamed.
- **Caution** turns get the normal reply, streamed, with a short notice sent
  first (details below). Elder abuse, violence, a fall, confusion and
  self-harm have their own notes rather than the medical one, worded so they
  also fit an innocent explanation; when the concern is about someone else,
  abuse and violence point to an elder abuse helpline or Adult Protective
  Services, and a fall to their doctor.
- **Emergency numbers** follow the profile's country: U.S. users get 911 and
  988; anyone else gets `DEPLOYMENT_REGION`'s numbers (none by default;
  `SG` gives Singapore's). See
  [Health information](#health-information-approved-sources).
- A **safety record** (level, category, matched rules, time; no message
  text) is kept for every flagged turn, even after the conversation is
  deleted.
- The chat always shows a line under the message box: not a substitute for
  professional care, with 911 and 988 for U.S. users.

### Caution turns

For every user, caregiver or not, a CAUTION turn still gets the normal
reply: the turn analysis's `possible_safety_concern` does not replace it with
the fixed escalation text, because the safety check has already rated the
turn (a medication question gets "check with a doctor or pharmacist" and
then an answer, not a second, generic warning).

- The caution notice is shown once above the reply, and the reply is told
  not to repeat it.
- A notice already shown in an earlier reply of the conversation is not
  shown again: later caution turns keep the caution constraint, and the
  reply is told the user has seen the notice.
- The fixed escalation text is still used when the turn analysis suspects a
  concern the safety check did not raise. It names the user's region's
  emergency number (U.S.: "call emergency services at 911", followed by what
  to do outside the U.S.; no number without a country), in Mandarin for
  Mandarin users (`possible_concern_response` in
  `backend/safety/responses.py`).
- Caregivers: see [Caregiver mode](#caregiver-mode) for strain cautions.

## Health information (approved sources)

When a chat message is about sleep, nutrition, physical activity,
hydration, caregiving (caring for someone else: wandering, respite,
adult day programs, the caregiver's own stress), falls (preventing them,
fear of falling, what to do after one), social connection (loneliness,
making friends), local services (meals, help at home, transportation,
Medicare), medication safety (general habits only: medicine lists,
reminders, disposal) or brain health (memory changes with age, signs of
dementia, getting checked), `/chat` searches the
approved knowledge base and, if anything matches, adds a
`knowledge_sources` entry to the prompt telling the model to use only those
sources (labelled `S1`, `S2`, …) for health facts. Caution turns use
them too (the caution constraint still rules out diagnosis and medication
changes); urgent and emergency turns, journaling turns, and questions about
the user's own schedule ("Did I take my pill today?") or mood skip this step.

**Which topic a turn is about** is decided by the turn analyzer, which
already runs on every turn (`health_topics` in `TurnAnalysis`). It
understands paraphrases ("tossing and turning all night"), follow-ups
("what about at night?" after a sleep question) and non-health uses of
words like "water" or "walk" ("watering the plants", "walking the dog").
It also writes `knowledge_query`, a standalone search query that carries
context from earlier turns. If the analysis fails or is not running, the
keyword lists in `backend/knowledge/policy.py` (`HEALTH_TOPIC_KEYWORDS`) are
used instead. To add a topic, add it to `HealthTopic`
(`backend/gmmar/models.py`), to `HEALTH_TOPIC_KEYWORDS`, and to the topic
list in the analyzer prompt (`backend/gmmar/analyzer.py`); a test checks
that the first two match. When a caregiver under strain is offered support,
caregiving sources are also searched so the reply can cite respite and
support resources. A health question about the person a caregiver cares for
("how can I help Mom sleep?", subject `care_recipient` or `both`) also
searches the caregiving sources, and the needs chosen in the profile are
added to the search query (dementia or memory problems → "dementia
Alzheimer's", moving around or falls → "falls moving around";
`add_care_recipient_context` in `backend/knowledge/policy.py`). This needs a
successful turn analysis, which decides who the message is about.

Source ids the model cites are checked against the retrieved sources and
returned as `citations` (title, publisher, URL, review date) in the
`ChatResponse`; unknown ids are dropped.

Each reply also gets a `grounding` state, decided in code
(`backend/knowledge/grounding.py`), never by the model rating itself:

| State | When | Shown under the reply |
|---|---|---|
| `none` | No health topic (or journaling, a safety concern, the activity flow); or a health topic but no question and no source used ("Thanks, that helps" after a sleep question) | Nothing |
| `sourced` | A health topic, and the reply has at least one valid citation | "From approved sources: CDC" with a "Show sources" button (title, link, review date) |
| `partial` | As above, but the model set `not_covered` (what the sources don't cover) | The same, plus that sentence |
| `unsourced` | The user asked a health question and the reply has no valid citation | "Not from approved sources" and a note to check with a doctor, pharmacist or official site |

"Asked a question" comes from the analyzer's intent (an information or
advice request, or `explicitly_requests_advice`); without an analysis, a
question mark or a question opening ("how", "should", "is", …) counts
(`asks_for_information` in `backend/knowledge/grounding.py`). Review dates
are shown as a calendar month and year, without a time-zone shift.

Separately, the analyzer sets `personal_health_question` when the user asks
what to do about their own (or the care recipient's) medicines, symptoms or
conditions; the reply then carries a "general information, not medical
advice for a particular person" note. The note is left out when the safety
check already put its "talk to a qualified healthcare professional" notice
at the top of the reply. All of this is stored in the assistant message
metadata, so it reappears when a conversation is reopened, and is read out
by the live region after the reply.

Search uses PostgreSQL full-text search (`to_tsvector`, with a GIN index
from migration `20261010_03` that SQLite does not create) on PostgreSQL and
a term-matching search on SQLite. Both only return resources that are
`approved`, match the locale, and are not past `review_due_at`. The locale
comes from the user's profile country (United States → `en-US`,
`backend/user_profile/country.py`); for *Another country* or no answer it
comes from `KNOWLEDGE_LOCALE` (default `ACTIVITY_LOCALE`, then `en-US`).

On PostgreSQL, when the turn has topics, only chunks of those topics are
candidates, ranked by `ts_rank_cd` on the question's words (`to_tsquery`
with `|`, the words from `postgres_query_words`) plus `TOPIC_MATCH_SCORE`
(0.05), cast to `double precision` in the SQL; without topics, a chunk
needs any one of the words. Both were fixes found
on the deployed app: needing every word (`websearch_to_tsquery`) found
nothing for "How can I sleep better at night?", and without the cast asyncpg
sent the topic score as an integer, so topic chunks scored 0 and fell under
the retrieval cut-off (above 0.01): "What are some easy exercises I can do
sitting in a chair?" got no approved sources. Tests:
`tests/test_postgres_search_words.py`.
The profile offers only the United States for now; Singapore's option was
removed, and its settings (`en-SG`, region `SG`) come back in `country.py`
if it returns. The same country answer picks the emergency and crisis
numbers in safety replies (U.S.: 911 and 988; anyone else:
`DEPLOYMENT_REGION`, which gives no numbers by default;
`DEPLOYMENT_REGION=SG` gives 995, 999 and Samaritans of Singapore 1767).
The chat also shows a standing line under the message box: "Not a substitute
for professional care.", followed by 911 and the 988 crisis line for U.S.
users and "call local emergency services" for everyone else
(`chatSafetyNote` in `frontend-next/lib/safetyNote.ts`; on a phone the shorter
"Not professional care · 911 · Crisis line 988", `chatSafetyNoteShort`). On
SQLite the same rule applies (with topics, only those topics' chunks;
otherwise any word), ranked by how many query terms they contain.

The knowledge tables start empty. Load the knowledge-resource JSON files under
`resources/` (one resource per file, see the existing examples; community-group
files under `resources/groups/` are loaded separately) with:

```bash
python -m backend.knowledge.ingestion resources
```

Run it from `persona_chatbot/` after `alembic upgrade head`. It writes to the
database in `DATABASE_URL` (PostgreSQL in `.env.example`; `persona_chatbot.db`
when unset), so set
`DATABASE_URL` to try it on a copy first. Re-running it updates resources by
`external_id` and replaces their chunks. Deploys run it after the
migrations: on Render in the API's start command (`render.yaml`), on the
old server in `deploy/remote_update.sh` (a failure there only warns).

### Resource status

Each resource file has a `status`. The database accepts only these four
values; a typo such as `"aproved"` is rejected when the files are loaded.

| Status | Meaning | Used by `/chat`? |
|---|---|---|
| `draft` | Still being written | No |
| `under_review` | Written; waiting for a person to check it against the source | No |
| `approved` | Checked and signed off | Yes, until `review_due_at` passes |
| `retired` | No longer used (source changed, replaced or withdrawn), kept as a record | No |

The usual path is `draft` → `under_review` → `approved` → `retired`. When a
source changes, move the resource from `approved` back to `under_review`,
re-check it, and approve it again.

An `approved` resource whose `review_due_at` has passed is skipped by search
even though its status still says `approved`. The source checker flags it as
`REVIEW_OVERDUE`; review it again or set it to `retired`.

> **The `*-en-sg.json` samples are placeholders.** The four files in
> `resources/{activity,local_services,nutrition,sleep}` ending in `-en-sg`
> use a made-up publisher (“Approved health authority”) and `example.gov`
> URLs. They are `draft`, so search never uses them, whatever the locale.
> No profile country maps to `en-SG` now, so they would be used only with
> `KNOWLEDGE_LOCALE=en-SG`, and real `en-SG` resources would be needed
> first. The `local_services` file's topic, `local_resource`,
> is also not one of the topics above, so it would not be searched even if
> approved.

### U.S. resources (`*-en-us.json`)

Twenty-nine resources summarize U.S. sources in our own words. All are
`"status": "approved"`, so `/chat` uses them for `en-US` users (see the
sign-off note below the table). The last column is the date the summary
was last checked against the source page (`metadata.source_checked_on`):

| Topic | File | Source | Checked |
|---|---|---|---|
| sleep | `sleep/cdc-sleep-basics-en-us.json` | CDC, About Sleep (ages 18–60, 61–64, 65+) | 2026-10-25 |
| sleep | `sleep/nhlbi-healthy-sleep-habits-en-us.json` | NHLBI, Healthy Sleep Habits | 2026-10-19 |
| physical_activity | `activity/cdc-physical-activity-older-adults-en-us.json` | CDC, guidelines for adults 65+ | 2026-10-19 |
| nutrition | `nutrition/dga-2025-2030-older-adults-en-us.json` | Dietary Guidelines for Americans 2025–2030 | 2026-10-19 |
| nutrition | `nutrition/nia-healthy-meal-planning-en-us.json` | NIA, Healthy Meal Planning: Tips for Older Adults | 2026-11-15 |
| nutrition | `nutrition/foodsafety-gov-older-adults-cooking-en-us.json` | FoodSafety.gov (HHS), Food Safety for Older Adults: Cooking Safely at Home | 2026-11-15 |
| hydration | `hydration/nasem-water-intake-en-us.json` | National Academies, water intake | 2026-10-19 |
| hydration | `hydration/dga-older-adults-water-en-us.json` | DGA older-adults fact sheet (thirst) | 2026-10-19 |
| hydration | `hydration/cdc-water-healthy-drinks-en-us.json` | CDC, water and healthier drinks | 2026-10-19 |
| hydration | `hydration/niddk-fluid-limits-dialysis-en-us.json` | NIDDK, fluid limits on dialysis (safety) | 2026-10-19 |
| caregiving | `caregiving/nia-respite-care-en-us.json` | NIA, What Is Respite Care? | 2026-10-25 |
| caregiving | `caregiving/nia-caregiver-self-care-en-us.json` | NIA, Taking Care of Yourself: Tips for Caregivers | 2026-10-25 |
| caregiving | `caregiving/nia-alzheimers-wandering-en-us.json` | NIA, Wandering and Getting Lost | 2026-10-25 |
| caregiving | `caregiving/nia-alzheimers-behavior-changes-en-us.json` | NIA, Managing Personality and Behavior Changes | 2026-10-25 |
| caregiving | `caregiving/alzheimers-gov-everyday-care-en-us.json` | Alzheimers.gov (NIA), Tips for Caregivers and Families | 2026-10-25 |
| caregiving | `caregiving/acl-eldercare-locator-en-us.json` | ACL, Eldercare Locator | 2026-10-25 |
| caregiving | `caregiving/nia-alzheimers-managing-medicines-en-us.json` | NIA, Managing Medicines for a Person With Alzheimer's | 2026-10-31 |
| falls | `falls/cdc-preventing-falls-en-us.json` | CDC, Preventing Falls and Hip Fractures | 2026-10-31 |
| falls | `falls/cdc-falls-facts-risk-factors-en-us.json` | CDC, Facts About Older Adult Falls (risk factors, after a fall) | 2026-10-31 |
| social_connection | `social_connection/cdc-loneliness-health-effects-en-us.json` | CDC, Health Effects of Social Isolation and Loneliness | 2026-10-31 |
| social_connection | `social_connection/cdc-improving-social-connection-en-us.json` | CDC, Improving Social Connectedness | 2026-10-31 |
| local_services | `local_services/acl-eldercare-locator-older-adults-en-us.json` | ACL, Eldercare Locator (worded for older adults; the caregiving copy stays as it is) | 2026-10-31 |
| local_services | `local_services/medicare-contact-help-en-us.json` | Medicare.gov, Talk to Someone | 2026-10-31 |
| medication_safety | `medication_safety/cdc-medication-safety-habits-en-us.json` | CDC, Medication Safety and Your Health (adult tips) | 2026-10-31 |
| medication_safety | `medication_safety/cdc-medicines-fall-crash-risk-en-us.json` | CDC, Medicines Risk (falls and car crashes; overview only) | 2026-10-31 |
| medication_safety | `medication_safety/fda-disposing-unused-medicines-en-us.json` | FDA, Disposal of Unused Medicines | 2026-10-31 |
| brain_health | `brain_health/cdc-dementia-signs-vs-normal-aging-en-us.json` | CDC, Signs and Symptoms of Dementia | 2026-10-31 |
| brain_health | `brain_health/cdc-reducing-dementia-risk-en-us.json` | CDC, Reducing Risk for Dementia | 2026-10-31 |
| brain_health | `brain_health/cdc-memory-problems-get-checked-en-us.json` | CDC, About Dementia (treatable causes, getting checked) | 2026-10-31 |

The last thirteen (the medicines file and the falls, social connection,
local services, medication safety and brain health files) were written as
drafts for review, but their files already say `approved`, so `/chat`
serves them now. Set them to `"under_review"` and re-run the ingestion if
they should wait for a reviewer. The two later nutrition files (NIA meal
planning and FoodSafety.gov, added 2026-11-15) are also `approved` and are
chat-only (no `browse_section`).

Points for the reviewer, also in each file's `license_notes`:

- The loneliness file leaves out "suicidality and self-harm" from CDC's list
  of health risks on purpose. It is retrieved when someone says they feel
  lonely, and suicide risk is handled by the safety module.
- Medicare.gov pages show no date, so the source checker cannot tell when
  they change (`NO_SOURCE_DATE`). Re-check the phone numbers by hand at each
  review.
- Crisis lines such as 988 are not knowledge resources; the safety module
  (`backend/safety/resources.py`) gives them.
- The medicine files hold general habits only. Lists of specific drug types
  were left out on purpose, and a question about a person's own medicine or
  dose is a `personal_health_question` for their doctor or pharmacist; a
  possible overdose is a safety concern.
- The brain-health files explain normal changes and when to see a provider.
  The descriptions of each type of dementia were left out so the chatbot
  does not match someone's symptoms to a type.
- NIA and alzheimers.gov pages now show a human-verification check to
  scripts, so they were not used for these two topics.

> **The approvals still need a person's sign-off.** All 29 files say
> `"reviewed_by": "developer"`. The first 27 say `"reviewed_at":
> "2026-10-01"` and `"review_due_at": "2027-10-01"`; the two later nutrition
> files say `"2026-11-01"` and `"2027-11-01"`. Each recorded review date is
> earlier than the date its summary was last checked, so the recorded review
> predates the summaries as they are now. Before any study use, have a reviewer check
> each file (steps below) and record their own name and date. Read each
> file's `license_notes` as part of that: for example, the respite-care file
> asks for its Medicare statements to be confirmed on medicare.gov.

To approve a new file, or re-approve one after editing it:

1. Open the `source_url` and check every sentence in `sections` against it.
   Read `license_notes` too: it lists anything left out on purpose (for
   example, parts of the 2025–2030 Dietary Guidelines) for you to decide on.
2. Set `"status": "approved"`, `"reviewed_by"` to the reviewer's name,
   `"reviewed_at"` to now, and `"review_due_at"` to when it must be checked
   again (for example, one year later). After that date it stops being used.
3. Re-run the ingestion command above. It updates resources by `external_id`.

Keep the NIDDK fluid-limits file approved whenever any other hydration file
is, so "drink more water" advice always comes with the medical-limit caveat.

`KNOWLEDGE_LOCALE` defaults to `en-US` (and `.env.example` sets it), so
users who chose *Another country* or gave no answer get these files too;
users who chose the United States always get them.

### Checking sources and publishers

```bash
python -m backend.knowledge.source_check resources
```

This loads each resource's `source_url` and reports what the page says about
itself: when it was last updated or reviewed, and the reviewer if one is named.
It flags anything a person should look at. It is read-only: it never edits a
resource and never approves one. It exits with status 1 when something needs
attention, so it can run on a schedule. `--json report.json` saves the report.

| Flag | Meaning | What to do |
|---|---|---|
| `SOURCE_UPDATED` | The page's date is later than `metadata.source_page_date` (the version you summarized), or than `reviewed_at` when that is missing | Re-check the summary, then update `source_page_date` |
| `NO_BASELINE` | The page is dated, but the resource has neither `source_page_date` nor `reviewed_at` to compare with | Record `source_page_date` |
| `SOURCE_CHANGED` | A PDF's contents differ from `metadata.source_sha256` | Same as above |
| `GONE` / `MOVED` / `UNREACHABLE` | The page returns 404, redirects, or does not load | Find the new page or a replacement source |
| `BLOCKED` | The site refused the automatic check (401/403/429) | Check the page by hand in a browser |
| `NO_SOURCE_DATE` | The page states no date and has no stored fingerprint | Check by hand. For PDFs, copy the printed `source_sha256` into `metadata` when approving |
| `REVIEW_OVERDUE` / `REVIEW_INCOMPLETE` | An approved resource is past `review_due_at`, or lacks reviewer details | Review it again |
| `PUBLISHER_NOT_LISTED` / `PUBLISHER_UNCHECKED` | The website is not in `resources/publishers.json`, or nobody has checked it yet | See below |

Only dates a page shows readers count (for example CDC's `cdc:last_updated`,
"Last updated on …", "Last Reviewed …", acl.gov's "Last Modified:
03/02/2026" and FDA's "Content current as of: 10/31/2024", read as
month/day/year). A hidden `dateModified` that is later
than the shown date is reported as `PAGE_RESAVED`, a note rather than a
warning, because sites often re-save pages without changing them.

**Publishers.** A site's mission, funding and medical review board are on
separate "About" pages written as free text, so they cannot be checked
reliably by a script. `resources/publishers.json` lists each allowed
publisher's website with links to those pages (links were confirmed to load
on 2026-10-19, and on the dates in each publisher's notes for NIA and ACL,
2026-10-25, and Medicare.gov and FDA, 2026-10-31; `null` means none was
found). A person reads them once and fills in `checked_by`, `checked_at`
and `check_due_at`. The checker then only reminds you when a check is
missing or due. The ingestion command skips `publishers.json`. It lists the
nine publishers the U.S. resources use (CDC, NHLBI, NIDDK, the National
Academies, the Dietary Guidelines, NIA, ACL, Medicare.gov (CMS) and FDA);
none has been checked yet, so the source checker reports
`PUBLISHER_UNCHECKED` for all of them. FoodSafety.gov, used by one nutrition
file since 2026-11-15, is not listed yet, so that file is reported as
`PUBLISHER_NOT_LISTED` until it is added.

Some sites block or rate-limit scripts (nih.gov, hhs.gov and usda.gov returned
403, nia.nih.gov 405, and nationalacademies.org 429). The checker names itself honestly in its
`User-Agent`, waits one second between requests (`--delay`), and reports a
block as "check by hand".

## Support and resources (Find a group)

*Support and resources* (sidebar *Support*, `/chat/groups`) lists help from
outside the app, sorted by what the person needs, as in CareMirror's
resources page (Shi et al. 2026, Fig. 2d). Users never talk to each other
inside the app, and nothing about the user is sent to these organizations:
the page is the same for everyone in a country, apart from local groups for
the city in their profile (see *Local groups* below). The chat's *Find a
group* offer still opens it. In order:

1. *If you need help now* (below).
2. *People to talk with*: groups and phone lines led by an organization.
3. *Learn about caregiving* (caregivers only): approved health sources a
   reviewer opted in with `metadata.browse_section: "learn"`, shown as a
   title, publisher, the first sentence of our own summary, "Checked
   <month>" (the resource's recorded `reviewed_at`, not
   `metadata.source_checked_on`) and a *Read on nia.nih.gov*-style link. `GET /community/articles`
   (`backend/knowledge/browse.py`) returns them under the same rules as chat
   grounding: `approved`, the user's locale and not past `review_due_at`.
   Resources without `browse_section` (nutrition, sleep and so on) stay
   chat-only.
4. *A break and practical help*: articles tagged `"respite"` (caregivers
   only) and groups tagged `"practical"` (the Eldercare Locator and ARCH's
   National Respite Locator). People who are
   not caregivers see this as *Practical help*, with the groups only.
5. *Online communities*: message boards and Reddit, with *Staying safe*.

Each group's section comes from `metadata.browse_section`
(`support`/`practical`/`community`), or by default `community` for message
boards and `support` for everything else (`group_section` in
`backend/community/models.py`; returned as `section`). Below the help box,
each section that has something in it is one row to tap, closed at first,
with its icon, title, a one-line description and how many items it has, so
the page opens on a few clear choices instead of a long list (`SupportSection`
in `frontend-next/app/chat/groups/page.tsx`). Several can be open at once.
An open section shows three items before *Show N more*, except *A break
and practical help*, which lists everything. The page has no
format filter: each card still says how people meet.

To keep the page short to scan, a group card shows only the first sentence
of its description, plus any sentence starting "Run by" (who runs or pays
for it), and the rest goes under *More details* (`splitDescription` in
`frontend-next/lib/groups.ts`; a test checks that no reviewed word is lost).
When every guide in *Learn about caregiving* was checked in the same month,
that date is said once under the heading instead of on each card.

Above the groups, an *If you need help now* box comes first, even when the
groups fail to load. For U.S. users it has call buttons for 911 (in red)
and the 988 Suicide & Crisis Lifeline ("You can also text 988"); everyone
else is told to call local emergency services (`urgentHelp` in
`frontend-next/lib/safetyNote.ts`). The Alzheimer's Association 24/7
Helpline is not in it: it is support rather than an emergency line, and is
the first card under *People to talk with*.

Groups are reviewed the same way as approved health sources. Each group is
one JSON file under `resources/groups/` (`CommunityGroupInput` in
`backend/community/models.py`: name, organization, plain description,
`formats` in_person/phone/online/forum, `cost` free/low_cost/varies, how to
join, phone, website, area, hours, who can join, `locale`, and the
official page the details were checked on). `GET /community/groups` returns
only `approved` groups in the user's locale (picked from the profile country
the same way as health sources) that are not past `review_due_at`. An
`approved` file must have `reviewed_by`, `reviewed_at` and
`review_due_at`, or loading fails. Load the files with:

```bash
python -m backend.community.ingestion resources/groups
```

Run it after `alembic upgrade head` (migration `20261028_18` adds
`community_groups`); on the server, `deploy/update.sh` runs it after the
migrations of every deploy. Re-running it updates groups by `external_id`. To drop
a group, delete its file and run it again: any group with no file in the
folder is set to `retired` (hidden, but kept as a record), and the command
prints its name. Always pass the whole `resources/groups` folder; an empty
folder is refused rather than retiring everything. The 19
country-wide files in the repo (16 U.S., 3 Singapore) are `approved` (`reviewed_by: "developer"`; `reviewed_at:
2026-10-01` and `review_due_at: 2027-10-01`, or 2026-11-01 and 2027-11-01
for the four Reddit communities, and 2026-11-23 and 2027-11-23 for ARCH's
respite locator), so they are shown. The three Singapore groups are shown
only with `KNOWLEDGE_LOCALE=en-SG`, since no profile country maps to it. Their details were checked against each organization's website by an
automated check on 2026-10-28 and 2026-10-29, and the four Reddit
communities on 2026-11-03 (`metadata.details_checked_on`
and `metadata.notes`), later than the recorded review, and each file's
`metadata.checked_by` asks for a person to confirm before approving. Have
a person confirm them, or set them to `under_review` to hide them; with no
approved group for the user's locale the page says no groups have been
checked for their country.

**Local groups.** A group that serves one area lists its places in
`metadata.serves_places` (and its U.S. state in `metadata.serves_state`),
and how big that area is in `metadata.area_scope`: `town`, `county`,
`region` or `state` (required on a local group; loading fails without it).
Local groups are listed smallest area first, then by name, so a town's own
group comes before a county programme and a statewide helpline comes last,
whatever their names (`area_rank` in `backend/community/local.py`).
It is shown only when the *City or region* in the user's profile names one
of those places as whole words, and not when the user also typed, or
chose under *State*, another state: "Bethlehem" and "Bethlehem, PA" match a
Lehigh Valley group, "Bethlehem, GA" and "Pittsburgh" do not. A state chosen
in About you is added to the city ("Bethlehem, Pennsylvania";
`profile_location` in `backend/community/routes.py`), so the state alone,
with no city, shows the statewide helplines. A place name shared by two states
with no state typed matches both, so each card says which area it serves.
The match runs on the server (`serves_location` in
`backend/community/local.py`); the city is never sent anywhere.
`GET /community/groups` marks them `local: true` and lists them first.

On the page they get their own **Near you** box, open and in the accent
colour, right under *If you need help now*, with "Groups and programs
checked for *city*", a *Change your city* link and the first three items
(*Show N more services* for the rest, as in the sections below) (`NearYou` in
`frontend-next/app/chat/groups/page.tsx`; `supportSections` keeps them out
of the closed sections below, so they are not listed twice). An earlier
version only added "Near you" to the card inside those closed sections, and
in testing nobody noticed the local groups. The box changes with the
profile:

- **No city on About you:** *See help near you* asks for one, with an *Add
  your city* button that opens About you at the *City or region* question
  (`#location`, marked and focused like `#caregiver-role`). In testing the
  user did not know local groups depended on it. The city question appears
  only once a country is chosen (*United States* or *Another country*,
  `show_if` in `backend/user_profile/definition.py`), as a city means little
  without one (York, PA or York in England); without a
  country, `#location` opens at the country question instead. The weather
  lookup uses the country too (`country_code_for`).
- **A city with no checked local groups:** one line says none have been
  checked for that city yet and that the services below can help find one.
- **A city with local groups:** the Near you box.

Saving About you refreshes the groups, so a new city shows at once.

When a chat turn asks about groups (`asks_about_groups`), the reply gets the
local groups shown to that user as reference context (`local_groups_note`).
It may name them, with their phone number and meeting time, and must not
name any local group that is not listed. With none for the user's city, the
reply says plainly that there are no checked local listings for their area
yet before pointing to national services. With no city in the profile, it
says they can add one. Before this, a question about groups "in Bethlehem"
got only national sources, with no word on why.

Five local files cover the Lehigh Valley: three county services and two
statewide Pennsylvania helplines. All were checked on their official pages
on 2026-11-23 and set to `approved` (`reviewed_by: "developer"`,
`review_due_at: 2027-05-23`, six months because local schedules change).
Like the files above, each file's `metadata.checked_by` asks for a person to
confirm the details before relying on them:

| File | What it is |
|--|--|
| `northampton-county-caregiver-support-group-en-us.json` | Monthly caregiver support group at the Human Services Building, 2801 Emrick Blvd, Bethlehem |
| `northampton-county-caregiver-support-program-en-us.json` | Northampton County's Caregiver Support Program (reimbursement for respite, supplies, home changes) |
| `lehigh-county-caregiver-support-program-en-us.json` | Lehigh County's Caregiver Support Program (advice, benefit forms, reimbursement, home-change grant) |
| `pa-211-en-us.json` | PA 211: dial 211 or text a ZIP code to 898-211 for local services, free, 24/7 |
| `pa-link-en-us.json` | PA Link to Aging and Disability Resources: the state helpline (800-753-8827) to county services |

The two statewide helplines list `"Pennsylvania"` and `"PA"` among their
places, so anyone who typed their state sees them, plus the Lehigh Valley
places (for people who typed only a city there) and Philadelphia,
Pittsburgh and Harrisburg. The county files stay in their counties.
PA 211's number is just "211": `telHref` in `frontend-next/lib/groups.ts`
dials three-digit helplines (211, 988 and the like) and still ignores other
short numbers.

One more country-wide file was added the same day:
`arch-national-respite-locator-en-us.json`, ARCH's National Respite
Locator, under *A break and practical help*. It says it is not a complete
list, so the card says so too, and its cost is `varies` because the page
calls the service free only for providers.

Bethlehem is split between Lehigh and Northampton counties, so a user in
Bethlehem sees both counties' programs; which applies depends on where the
person cared for lives. St. Luke's virtual caregiver group and the
Alzheimer's Association's local groups were left out: their official pages
give no current schedule or contact for the Lehigh Valley.

**Message boards** (online forums, `formats: ["forum"]`) are communities
where members post and may message each other. The page calls them
*Message boards* and `online` groups *Online meetings* (at set times, by
video), so the two are not confused. Their files also record in `metadata`
whether the forum is moderated, allows private messages and needs an
account. Prefer moderated forums run by charities.

- **Staying safe.** They are listed in the *Online communities* section,
  under one *Staying safe* note: other members, not staff, write the posts
  and may message the user; a real group never asks for money, gift cards or
  bank details; and anyone who does, or wants to move the chat to another
  app, is a reason to stop and talk to someone they trust. With no message
  boards shown, the note goes at the end of the list.
- **Reddit.** Communities on reddit.com (any group whose `website` is on
  reddit.com) are listed together in one last card in the section,
  *Message boards on Reddit*. The card always shows one note on how Reddit
  works (public posts, reading without an account, a free account to post,
  private messages from other users), so their files only describe the
  community itself; their cards leave out the facts line, *Run by* and *How
  to join*, which would be the same on every one (the note says volunteer
  moderators run each community). Under the note, *Show n communities* opens
  the list in place, closed by default to keep the page short.

Every other card's facts line names how people meet (except "Message
board", which the section already says), the cost and the area, plus *For
caregivers* for groups on the `caregivers` topic (`cardFacts` in
`frontend-next/lib/groups.ts`).

**The offer under a reply.** The turn analyzer sets `feels_lonely` ("nobody
calls me anymore") and `asks_about_groups` ("are there any groups I could
join?"). A reply then gets a *Find a group* card (*Show groups* / *Not
now*), never part of the reply text (`backend/community/offer.py`):

| Why | When |
|---|---|
| `asked` | The user asked about groups or meeting people. |
| `lonely` | The user said they feel lonely or cut off. At most once every 7 days across saved conversations, and only with *Mood tracking* on (so never in private sessions). |

There is no offer on a safety-flagged turn, in *Reflect on my day*
sessions, after a fixed control phrase, when the reply is a fallback or an
activity card, or when no approved group exists for the user's locale. The
reason is stored as `group_offer` in the assistant message metadata, so the
card comes back when the conversation is reopened. *Not now* is remembered
per reply in the browser only. Tests: `tests/test_community_groups.py`.

## Photo album

*Photo album* (`/chat/photos`) keeps the user's own photos, each with a
title ("What is this photo?", up to 80 characters), when it was taken (up
to 60, such as "Summer 1975") and the story behind it (up to 2,000). The
album is a masonry grid (`frontend-next/lib/albumTiles.ts`); a photo opens
large with *Talk about this photo*, *Change* and *Delete*.

- **Adding one.** The browser redraws the picture before it is sent
  (`prepareImageWithSize` in `frontend-next/lib/images.ts`): turned the
  right way up, its longest side at most 2,000 pixels, and its metadata,
  such as where it was taken, dropped. It is sent as PNG, or as JPEG when
  the PNG would be over 1.5 MB. The server takes PNG or JPEG only, judged by
  the file's first bytes rather than its stated type, up to 3 MB and 200
  photos a person (409 `ALBUM_FULL`). Photos are kept in the database
  (`user_photos.data`), not on disk; there are no separate thumbnails.
- **Talking about a photo.** *Talk about this photo* opens
  `/chat/new?photo=<id>`: a "Talk freely" conversation whose greeting asks
  about the photo, never the mood (`context_photo_id`, migration
  `20261209_37`). On each turn the photo's title, date and story are added
  to the reply's reference context (`photo_chosen_by_user`); the assistant
  never sees the picture and is told never to describe it, and to ask
  gently, one question at a time. A small thumbnail and "Talking about your
  photo … sees only its title, date and story, not the picture" sit above
  the chat (`ChatPanel.tsx`). *Stop using it* ends that; deleting the photo
  does too.
- **Adding to its story.** On *Stop using it*, the chat offers to add what
  the user told it to the photo's story: a model drafts one to three
  sentences in the first person from the user's own messages only, their
  words in quotation marks (`POST /conversations/{id}/photo-story`,
  `backend/photos/story.py`); the user edits it and *Add to story* appends
  it as a new paragraph (`POST /users/me/photos/{id}/story-addition`).
  Nothing is stored until then.
- **Privacy.** Only the owner can see a photo (`cache-control: private`);
  photos go with the account and move from a guest to their account on
  sign-in.

Routes (`backend/photos/routes.py`): `POST /users/me/photos` (a multipart
form: `image`, `title`, `taken`, `story`, `width`, `height`; needs
`python-multipart`), `GET /users/me/photos`,
`GET /users/me/photos/{id}/image`, `PATCH /users/me/photos/{id}`,
`DELETE /users/me/photos/{id}`. Table `user_photos`, migration
`20261208_34`. Tests: `tests/test_photos.py`, `tests/test_context_photo.py`.

## Reminders

*Reminders* (sidebar, `/chat/reminders`) lists the user's appointment,
medicine, activity and other reminders, with *Change*, *Pause*/*Resume* and
*Delete*, an opt-in **Mood check-in reminder** at a time the user picks, and an
opt-in switch for notifications on that device, which also
reach the phone while the app is closed (Web Push, below). There is one
mood check-in reminder per user (kind `check_in`, title `CHECK_IN_TITLE`,
"Mood check-in"; migration `20261208_35` renamed the old "Daily check-in"
ones), and it always repeats every day: the form has no
check-in kind, asking for a check-in reminder again (on the page or in chat)
turns the existing one on at the new time, and its kind, title and repeat
cannot change (the page offers only its time and on/off switch; the time
zone is the browser's). Each reminder keeps
wall-clock time in the browser's IANA time zone (`time_of_day` + `timezone`),
so "8:00 every morning" stays 8:00 across daylight-saving changes; the next
time is computed with `zoneinfo` in `backend/reminders/schedule.py` and
stored in UTC as `next_due_at` (migration `20261101_23`).

**Dispatcher.** `run_reminder_dispatch()` (started in `lifespan`) runs every
60 seconds. It claims each due reminder with an `UPDATE ... WHERE
next_due_at = <value read>` (safe with several workers, on SQLite and
PostgreSQL), records a `reminder_deliveries` row and moves `next_due_at` on.
A reminder more than 2 hours late (the server was down) is recorded as
`missed` and not shown; a repeating one skips ahead to its next future time.
The app polls `GET /users/me/reminders/due` every minute and shows a large
card with *Done*, *Snooze 10 min* and *Skip*
(`POST /users/me/reminders/deliveries/{id}/response`). A mood check-in
reminder also has *Check in now*, which counts as *Done* and opens the
[Mood check-in page](#mood-check-in-page)
(`frontend-next/components/DueReminders.tsx`). It is spoken with
`speechSynthesis` only when `spoken_responses_enabled` is on.

**No nagging.** An unanswered reminder is repeated once, gently, after 30
minutes ("Just checking in"), and closed as `missed` 2 hours after it was
shown. Nothing is repeated after that.

**From chat.** "Remind me to take my pills at 8 every morning" is read by
the `reminder_extraction` model task into a proposal, which the backend
checks (a clear time, a future date, no number the user did not write) and
stores in the reply's metadata as `reminder_proposal`. The reply shows a
*Set this reminder?* card; nothing is saved until the user presses *Set
reminder* (`POST /users/me/reminders` with `proposal_message_id`). *Edit* on
the card opens the same form as the Reminders page
(`frontend-next/components/ReminderForm.tsx`), filled in with the proposal,
so a misread time, date or title is fixed before it is set; saving it also
answers the card. A time without am or pm takes the usual daytime reading
("a meeting at 2:30" is 14:30).

When only the time is missing ("Set me a reminder about a meeting on
November 20th"), no card is offered yet and the reply asks for just the
time, naming what it is for (`missing_time` in
`backend/reminders/policy.py`). The next message is then read as the answer
even though it does not say "remind me" ("2:30";
`awaiting_reminder_time`), together with the earlier turns, and gets the
card. If it still gives no time, the reply says nothing was set and does
not ask again. Each reply to a reminder request records why it did or did
not get a card as `reminder_outcome` (`proposed`, `missing_time`,
`unclear`, `not_set`, `unavailable` or `private`). The reply waits up to
12 seconds for the extraction (`REMINDER_WAIT_SECONDS` in `backend/main.py`;
5 seconds per model, so a backup model still fits). The reply is told the
reminder is not set yet, never to say the app cannot set reminders or to
suggest a phone calendar instead, and never to give dose advice:
reminders only repeat the user's own schedule, and a question such as "I
missed a dose, should I take two?" goes through the safety check
(medication category) with no reminder offer. Reminders are never offered
in, or confirmed from, a private session, and they move to the account
when a guest signs in. Tests: `tests/test_reminders.py`.

**Notifications when PersonaBot is closed (Web Push).** Turning on
*Notifications on this device* asks the browser for permission, registers
the service worker `frontend-next/public/sw.js` and subscribes the device
with the server's VAPID public key (`GET /users/me/push`); the subscription
is saved with `PUT /users/me/push/subscription` and removed with `DELETE`
(table `push_subscriptions`, migration `20261101_24`; at most 10 devices per
user, and a device that signs in to another account moves with it). Each
dispatcher tick then pushes, through `pywebpush`, every delivery that has
just been shown and, 30 minutes later, its single follow-up
(`backend/reminders/push.py`): `reminder_deliveries.pushes` records what was
already considered, claimed with a conditional `UPDATE`, so a delivery is
pushed at most twice and never late after a restart. The notification shows
only "Reminder" (or "Just checking in") and the reminder's title, never its
notes; the follow-up replaces the first one (same tag), and tapping it
focuses an open PersonaBot tab or opens `/chat`, where the card is. A user
who is in a private session (a private conversation with a message in the
last 30 minutes) gets no push; the card still shows in the app. A
subscription the push service reports gone (404/410) is deleted. The in-app
card and its polling are unchanged, and nothing is pushed while the VAPID
keys are unset.

Setup: generate keys once (from `persona_chatbot/`, with the virtual
environment active), put them in `.env`, run `alembic upgrade head` and
restart the backend:

```powershell
python -m scripts.generate_vapid_keys
```

```
VAPID_PUBLIC_KEY=<base64url public key>
VAPID_PRIVATE_KEY=<base64url private key, keep secret>
VAPID_SUBJECT=mailto:<an address the push services can contact>
```

Changing the keys invalidates every saved subscription (each device turns
the switch on again). The backend needs outbound HTTPS to the push services
(for Android Chrome, `fcm.googleapis.com`).

**Testing on a phone.** Service workers and push need a secure context, so
over plain `http://<LAN IP>:3000` the switch says notifications need a
secure address, and reminders show only in the app. Any of these works:

- **USB (simplest).** Turn on USB debugging on the phone, connect it and run
  `adb reverse tcp:3000 tcp:3000`; open `http://localhost:3000` in Chrome on
  the phone. `localhost` counts as secure.
- **HTTPS on the LAN with a trusted local certificate.** Install
  [mkcert](https://github.com/FiloSottile/mkcert), then from
  `frontend-next`:

  ```powershell
  mkcert -install
  mkcert -key-file certs/lan-key.pem -cert-file certs/lan.pem 10.188.194.35 localhost
  npx next dev -H 0.0.0.0 --experimental-https --experimental-https-key certs/lan-key.pem --experimental-https-cert certs/lan.pem
  ```

  Copy `rootCA.pem` from the folder `mkcert -CAROOT` prints to the phone and
  install it (Settings → Security → Encryption & credentials → Install a
  certificate → CA certificate), then open `https://10.188.194.35:3000`.
  Remove that CA from the phone when you are done testing, and never share
  `rootCA-key.pem`. (`next dev --experimental-https` on its own makes a
  certificate for `localhost` only, which the phone will not accept for the
  LAN address.)
- **A tunnel.** `cloudflared tunnel --url http://localhost:3000` (or
  `ngrok http 3000`) gives a public `https://` address with a trusted
  certificate. Anyone with the link can reach the app while it runs, so stop
  the tunnel afterwards.

Then, on the phone, open *Reminders*, turn on *Notifications on this
device* and allow notifications; add a reminder two minutes ahead; close
the tab (or switch to another app). The notification arrives within a
minute of the reminder's time (the dispatcher runs every 60 seconds), and
tapping it opens PersonaBot with the reminder card. Leave it unanswered to
see the single "Just checking in" follow-up 30 minutes later. If nothing
arrives, check that Chrome may show notifications and is not restricted by
battery optimization. Tests: `tests/test_reminder_push.py` (web push
mocked), `frontend-next/tests/unit/push.test.ts`.

## Games

Short, gentle games for a break: from the *Games* page (`/chat/games`,
in the menu; these games belong to no conversation). Inside a conversation,
typing "play a game" or "resume game" opens one there. `GET /games` lists them; an unfinished game can be
resumed after a reload.

| Game | Plugin (`backend/games/plugins/`) | How it plays |
|---|---|---|
| Today’s puzzle | `daily_puzzle` | Three quick puzzles, new every day and the same for everyone (seeded by the date). Each day borrows one other game, at its easy level where it has one, in turn: Friendly Quiz, What Comes Next?, Odd One Out, Word Unscramble, Everyday Math (`KINDS`), with that game's own screens. It changes at the player's own midnight (the browser sends its date, `lib/dailyPuzzle.ts`, accepted within a day of the server's); "done today" is kept on the device. Shown as its own card at the top of the Games page (`DailyPuzzleCard`). |
| Friendly Quiz | `trivia` | General-knowledge questions (55), five a game, on a topic the player picks: *A bit of everything*, *Nature and animals*, *Food and drink*, *Places*, *Science and the home* (`TOPICS`). |
| Picture Matching | `picture_matching` | Turn over cards to find pairs: Easy 2 pairs, Medium 3, Hard 5, drawn from 12 pictures. |
| Odd One Out | `odd_one_out` | Pick the picture that does not belong, four pictures a round, five rounds a game: Easy (one clearly doesn't belong, 42 rounds) and Harder (all four are alike, spot the small difference, 21 rounds). |
| Word Unscramble | `word_unscramble` | Letter tiles to tap in order, or type the word; hints, *Remove last letter*, *Clear* (47 words). |
| Word Search | `word_search` | Tap a word's first letter, then its last (no dragging; tapping the same letter again cancels). Easy: 8×8, five words across or down. Harder: 10×10, seven words, diagonals too. 12 themes of 10 words (`content.json`), one theme a game; each word reads exactly once in the grid (`build_grid`). A hint lights the first letter of the next word. |
| Tic-Tac-Toe | `noughts_crosses` | Against the assistant (the player is X), taking turns to go first. *Relaxed* ("I often miss things") and *Thoughtful* ("I try to win, but I do slip up"): Relaxed takes a win or blocks only sometimes and never sets up a fork; Thoughtful always takes a win or a fork but blocks only about two times in three (`STYLE`), so a player wins about 75% of Relaxed games and 46% of Thoughtful ones. Drawn by `components/games/Board.tsx`. |
| Everyday Math | `everyday_maths` | Everyday sums told as a short scene (12 scenes in `scenes.json`, six a level), Easy and Harder (30 active questions each). |
| Memory Lane | `memory_lane` | Unscored reminiscence. *In words*: 30 gentle questions, typed answers never stored. *With pictures*: 24 everyday things from the past shown large, with *Things to ask* for a caregiver and the person they care for to talk about together. |
| What Comes Next? | `what_comes_next` | Finish a sequence of days, months, numbers or patterns; Easy and Harder (40 each). |
| Sort It Out | `sort_it_out` | One picture at a time into a group, such as *Fruit or vegetable?*: Easy has two groups (15 themes of 12–14 pictures), Harder three (8 themes of 10–12); one theme and 8 of its pictures a game. |
| My Garden | `my_garden` | An *ongoing* game: one plant with water and sunlight each day, plant food once a week (it runs down a step every three days), and greenfly now and then (about one day in four, from the seedling stage): *Wipe the leaves* clears them, or a ladybird eats them overnight; they never harm it, only hold back that day's growing. *Talk to …* is an extra with no need behind it. Now and then (about one day in ten, never with greenfly) the soil packs down: *Loosen the soil* clears it, and it never holds back growing. A friendly ladybird walks, rests or climbs the stem, and its first visit says it is a friend. The plant sways gently, fades from stage to stage, and each move plays a short effect over it (a watering can pours, a bag of plant food sprinkles, a gloved hand wipes the leaves or stirs the soil with a fork, petals burst as it blooms): `frontend-next/components/PlantPicture.tsx`, the game sending `effects` with an `effect_key` so each plays once. None of it plays where the device asks for less motion. The plant (drawn on its own, `media/games/my-garden/plain`) stands on a windowsill whose sky follows the player's own clock (`image_backdrop`: morning 5–10, day 10–17, evening 17–21, a starry night otherwise, the room kept warmly lit); after dark, giving light switches on a lamp. Picked flowers go to *Your greenhouse*, under the plant (until the first, only a line about it; the first flower reveals it, "Your greenhouse is ready!"): a glass greenhouse (`shelf_scene`, the same time-of-day sky) with each flower potted on its two shelves in the order picked, labelled with its name and the day; eight to a greenhouse, then ◀ ▶ pages opening on the newest, and filling one is announced ("a new one has been built"). It grows a step on each well-cared-for day, from a seed to a flower in about a week. The player chooses each seed from six packets (sunflower, red poppy, daisy, rose, bluebells, marigold: Sunny, Poppy, Daisy, Rosie, Bluebell, Marigold) or *Surprise me*: a mystery seed called Pip, of a flower they have grown least, revealed when it blooms (its bud's colour the only hint). The packets are paper seed packets in a wooden seed box, each with a close-up of its bloom. A kind's first bloom is its classic colour; later ones sometimes (about one in two, settled when planted and shown from the bud) come out in another real colour (`COLOURS`: a deep red sunflower, orange or pink poppy, pink daisy, white or yellow rose, white bluebells, lemon-yellow marigold), kept in the greenhouse ("A white rose, picked 14 December"), and the seed packets come back for the next one. The windowsill is wide (`wide-<time of day>.svg`, 3:1), with the plant's name, how it is and its needs on a wooden plaque beside it (under the scene on a narrow screen); care already given is marked `state="done"` and shown quieter, with a tick. Each need shows as a row of dots in its own colour (`GameMeter`), with the picture of the button that fills it and a word for its level, judged against what the plant needs to grow (`meter_word`: Plenty, Good, Just enough, A little low, Needs some). Pictures in `media/games/my-garden`. |

**Ongoing games** (`GameDefinition.ongoing`, My Garden) never finish: starting
one opens the player's single save, and `GamePlugin.refresh_state` catches it
up on the days away, counted in the player's own time zone (the browser's
`x-time-zone`). Nothing runs while the app is closed. My Garden is gentle by
design: days away lower its needs but never below 1 and never undo growth,
so nothing wilts or dies, and there are no streaks. The client shows *Done
for today* instead of pause and end, and an ongoing game does not take the
"game in progress" slot that a quiz is resumed from.

**Sticker albums.** The first game a player finishes each day (their own
day, from `x-time-zone`) earns one sticker for the season's album: at most
one a day, never a streak to lose, and nothing for a game stopped early
(`backend/games/core/collection.py`). There is an album a season, a calendar
quarter (*Winter cosy*, *Spring garden*, *Summer seaside*, *Autumn harvest*,
flipped for the southern hemisphere by the profile's country), of 33
stickers drawn from that season's pool (181 seasonal stickers in all, of
134 different pictures, seeded by season and
year, so everyone's album is the same and partly new each year). A year
after the first sticker comes a one-off "A year of games together". Nothing
new is stored: albums are worked out from finished games, so there is no
table or migration. The end screen shows the new sticker (`StickerNews`),
the Games page has an album card, and `/chat/games/album` ("Your sticker
album", `components/StickerAlbums.tsx`) shows them all; `GET
/games/collection`. The stickers are seasonal versions of the games' own
pictures, drawn by `scripts/stickers/` (`make_list.py`, then `measure.cjs`,
then `make_all.py --install`, which writes `media/games/stickers/` and
`backend/games/core/sticker_labels.json`; `make_variants.py` draws the five
hand-dressed stickers and the backdrops that `make_all.py` reuses, and
`check_contrast.py` flags colours in those too close to the backdrop).

**Personal bests.** A game's page shows "Your best so far" for each level
or topic played, and the end screen says "Your best yet!" when a score beats
it (`GET /games/bests`, `GameService.bests`): something to aim for, never a
leaderboard.

**How they are built.** Each game is a plugin registered in
`backend/games/bootstrap.py`; the shared engine is in `backend/games/core/`.
A new game takes the questions, words and pictures the player has not met in
their last 20 games of that kind first, then the ones seen longest ago
(`variety.py`). The end screen shows a row of marks for right and wrong
answers, never a running tally while playing (`progress.py`). Pictures are
in `media/games/`: Memory Lane's in `media/games/memory-lane/pictures`
(listed with their questions in the plugin's `pictures.json`), Sort It
Out's in `media/games/sort-it-out/items`. Typed answers get the full safety check, except attempts
at an unscrambled word, which need only the keyword rules. An urgent or
emergency safety result pauses the game. Tests: `tests/test_games.py`.

## Text and voice (accessibility)

Each user's text size, contrast, voice-message and spoken-reply settings are
stored in `user_accessibility_preferences` (`GET` and `PUT
/users/me/accessibility`; the questions come from `GET /accessibility/schema`,
defined in `backend/accessibility/definition.py`). Without saved settings a
user gets large text, standard contrast, voice messages on, transcripts to
confirm, and spoken replies off. In the Next.js app they are on *Text and
voice* (sidebar → Settings).

**Spoken replies.** With *Read replies aloud?* on, each new reply is read
aloud and every reply gets a *Listen* / *Stop* button. Opening a conversation
never reads earlier replies. Speech uses the browser's own voices (the Web
Speech API, `frontend-next/lib/speech.ts`): no audio is made on the server and
nothing more is sent anywhere, which also suits private sessions. Markdown is
removed first (so `**911**` is not read with its asterisks), long replies are
read sentence by sentence, the speed follows *How fast should replies be
read?* (very slowly 0.7, slowly 0.85, normal 1.0) and the voice matches the
language the reply is written in (English or Chinese, from its characters,
falling back to the profile's language on *About you*). Where it can, it
also picks a voice that matches the assistant's picture, female- or
male-sounding (`pickVoice` and `voicePresentation` in
`frontend-next/lib/speech.ts`); voices are recognised by name, so unknown
ones, including most on Android, are not matched. Reading stops when the user starts a
voice message or leaves the conversation. While spoken replies are on, the
screen-reader announcement of a new reply is skipped so the two do not talk
over each other. If the browser has no speech or no voice for the language,
*Text and voice* says so, and *Try it* plays a sample before saving.

**Voice messages.** The microphone in the message box records, and
`POST /speech/transcribe` turns the recording into text with the
`audio_transcription` model task. It writes what was said in the language
spoken, never translating; there is no language question for voice
messages, and the profile's language (*About you*) is only a hint for a
clip too short or unclear to tell (`backend/speech/transcription.py`).
Given silence, the speech model makes up
a sentence, which would be sent as the user's message, so nothing is sent
when there were no words: a recording under 1 second is dropped
(`MIN_RECORDING_MS` in `frontend-next/hooks/useVoiceRecorder.ts`), the
browser measures the microphone level while recording and drops one with
no speech in it (`frontend-next/lib/voiceLevel.ts`; if the level cannot be
measured the recording is transcribed as before), and a transcript that is
only a label for a sound ("<noise>", "[silence]") counts as no words
(`spoken_words` in `backend/speech/transcription.py`). Each case shows a
message asking the user to try again or type instead.

Voice warnings (above the message box, `components/VoiceInput.tsx`) never
fade on their own: some need the user to act ("Microphone access is
blocked"), and a message that disappears may go before it is read. Each has
a ✕ (*Close this message*) that dismisses it and puts the focus back on the
microphone; it also clears when the user records again, types or sends. The
"Transcript: …" note after a voice message is sent has the same ✕ and goes
by itself after 10 seconds, since the message is already in the chat.

## Feedback

Two kinds: a rating on one reply, and a report or suggestion about the app.

### Reply feedback

Every saved assistant reply (not the opening greeting) has 👍 / 👎 buttons.
👎 is saved at once and then offers optional reasons (*Not helpful*,
*Repeated itself*, *Too long*, *Advice I didn't ask for*, *Didn't understand
me*, *Health info seemed wrong*, *Something else*) and a comment of up to 500
characters. Pressing the same button again removes the rating.

- `PUT /messages/{message_id}/feedback` with `{"rating": 1 | -1, "reasons": [...], "comment": "..."}`
  saves or replaces the user's rating. Reasons are kept for 👎 only.
- `DELETE /messages/{message_id}/feedback` removes it.
- Each assistant message in `GET /conversations/{id}` (and `/messages`) has a
  `feedback` field.

Ratings are stored in `message_feedback` (migration `20261030_20`) with a
`context` copied from the reply's metadata: GMMAR stage, question policy,
safety level, grounding and citation count, whether repetition or journaling
limits stepped in, session type, privacy mode, focus and reply length. No
message text is copied.

Each reply a model wrote also records, in its metadata,
`answered_by` (the model that wrote the reply that was kept; with failover
this may be a fallback model, and a kept retry counts as the retry's model),
`prompt_version` (`PROMPT_VERSION` in `gmmar/generator.py`, the first 8 hex
digits of a SHA-256 of the reply instructions, so it changes whenever they
do), and `reply_settings` (the user's `response_length`, `ask_before_advice`
and `follow_up_frequency` as the reply read them). A rating copies these into
its `context`, the settings as top-level keys. Replies no model wrote (safety
notices, the "assistant is busy" reply, the fixed fallback, activity-flow
replies) record none of them. None of it is sent to the browser. To see the
current prompt version:

```bash
python -c "from backend.gmmar.generator import PROMPT_VERSION; print(PROMPT_VERSION)"
```

When a conversation is deleted (including private
sessions) or a turn is edited, the rating is kept but detached from the
message, and its comment and the mood noted with it are cleared. Ratings move with a guest's data on
sign-in. To see the results:

```bash
python -m backend.feedback.report --days 7 --json report.json
```

It prints the helpful rate overall, how many replies were rated, why replies
were not helpful, and the helpful rate by session type, GMMAR stage, question
policy, grounding, safety level, repetition check, focus, answering model,
prompt version, answer length, ask-before-advice, follow-up frequency and day.
Ratings from before these were recorded show as `unrecorded`. Prompt versions
follow one another in time, so a difference between two of them may also come
from who was using the app and what they talked about in each period. It is
read-only. `--comments` adds the written comments to the JSON.

### Send feedback (problems and suggestions)

*Send feedback* (sidebar → Settings, `/chat/feedback`) lets users tell the team
about a problem they ran into or suggest an idea, apart from rating a single
reply. They choose *Something went wrong* or *An idea or suggestion*,
optionally the part of the app it is about (Conversations, Memories,
Reminders, …), write up to 2,000 characters, and may add up to 3 pictures or
screenshots (*+ Add a picture*, or paste a screenshot into the message box).
The page says these messages are not read right away and to call 911 or the
local emergency number for urgent help, and that a screenshot may show their
conversations. Below the form, the user sees what they have sent, pictures
included.

The browser redraws each picture on a canvas before sending it
(`frontend-next/lib/images.ts`): that drops its metadata (camera, the place a
photo was taken), shrinks the longest side to 2,000 pixels, and sends PNG, or
JPEG when the PNG would be over 1.5 MB. A picture the browser can't read (an
iPhone HEIC photo in Chrome, for example) is refused on the page.

- `POST /users/me/feedback` is a multipart form: `kind` (`problem` | `suggestion`),
  `area` (optional), `message`, and up to 3 `images` files. It returns the
  report (201) with its `images: [{"id": …}]`. Spaces are tidied and blank
  lines dropped; line breaks are kept. At most 10 reports per user in 24 hours
  (then 429 `TOO_MUCH_FEEDBACK`). Pictures: more than 3 is 422
  `TOO_MANY_IMAGES`, one over 3 MB is 413 `IMAGE_TOO_LARGE`, and anything that
  is not PNG or JPEG by its own first bytes (the declared type is ignored) is
  415 `NOT_AN_IMAGE`; nothing is saved then.
- `GET /users/me/feedback` lists the user's own, newest first (up to 20).
- `GET /users/me/feedback/images/{id}` returns one of the user's own pictures
  (`cache-control: private`); another user's is 404.

Stored in `app_feedback` (migration `20261104_25`) with the browser's
User-Agent (forwarded by the Next.js proxy for this path only) to help
reproduce problems; pictures are in `app_feedback_images` (migration
`20261104_26`) and are deleted with their report. Reports move with a guest's
data on sign-in. When a guest's data is cleaned up, their reports and pictures
are kept without saying who sent them (`user_id` becomes NULL). To read them:

```bash
python -m backend.feedback.inbox --days 7 --save-images feedback-images
```

It counts each report's pictures, and `--save-images` writes them to that
folder as `<date>_<first 8 characters of the report id>_<n>.png|jpg`. `--kind problem|suggestion`,
`--limit N` and `--json feedback.json` are also available. It is read-only and
does not print who sent each one.

## Accounts and sign-in

Everyone starts as a **guest**: no sign-up is needed, and the guest's data
stays with that browser's session. Signing in with an account (Google, or
another OpenID Connect provider) is optional; it keeps the data when the
browser or device changes.

The app creates a server-issued guest session automatically; optional
account sign-in is a username and password (always offered), or the
backend's OIDC authorization-code flow (Google) when it is configured. The
backend issues bearer sessions (7 days for a guest, 30 for an account, by
default), which the Next.js server keeps in an HttpOnly `pb_session` cookie
(`frontend-next/lib/server/session.ts`; `SESSION_COOKIE_SECURE=true` adds
the Secure flag), and scopes conversation history to the authenticated
application user. Usernames and password hashes are in
`password_credentials` (migration `20261208_32`;
`POST /auth/register`, `POST /auth/password-login`).

How long things last, in `.env` (each 1–365 days):

| Setting | Default | What it sets |
|---|---|---|
| `GUEST_SESSION_DAYS` | 7 | How long a guest session lasts. |
| `ACCOUNT_SESSION_DAYS` | 30 | How long a signed-in session lasts, from sign-in (it is not extended by use). |
| `GUEST_DATA_RETENTION_DAYS` | 30 | A guest unused this long, with no session still valid, is deleted with their data by a daily cleanup (`backend/auth/cleanup.py`, started with the app); their feedback is kept without them. The Account page tells guests this. The same job removes expired sessions and login flows, and model-call logs older than `MODEL_CALL_RETENTION_DAYS`. |

`OIDC_SCOPES` (default `openid profile email`, must include `openid`) and
`OIDC_PROMPT` (default `select_account`, so Google always asks which
account; empty sends no prompt) tune the Google sign-in request.

Set `SESSION_TOKEN_PEPPER` in the untracked `.env` to a random value of at least
32 bytes (for example, `python -c "import secrets; print(secrets.token_urlsafe(48))"`).
The backend stores only HMAC hashes of application tokens and
temporarily encrypts OIDC PKCE verifiers with a key derived from this pepper.
Changing the pepper invalidates active application sessions and pending login
flows. Do not commit the pepper. On Render the Blueprint generates it
(`generateValue` in `render.yaml`).
Run `alembic upgrade head` before starting against an existing database;
the application checks database connectivity at startup but never changes
the schema itself: a new, empty database is created by
`python -m backend.database.bootstrap` (which builds the current tables and
stamps them at the latest migration), and an existing one is upgraded by
Alembic. `.env.example` fills in `OIDC_REDIRECT_URI` for convenience; with
the other three OIDC settings blank that is a partial configuration, which
`/auth/config` reports as an error, so leave it empty too unless you set
all four.

Configure `OIDC_ISSUER`, `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET`, and
`OIDC_REDIRECT_URI` only when enabling optional account sign-in: all four, or
none (with only some, `GET /auth/config` reports `account_login_error` and no
provider button is shown). Register the callback URL with the provider. OIDC
state, nonce, PKCE, and ID-token validation are handled by the backend flow.

**Google sign-in.** In Google Cloud Console create an OAuth client of type
*Web application* with the authorized redirect URI
`http://localhost:3000/auth/oidc/callback`, then set
`OIDC_ISSUER=https://accounts.google.com` and the client ID and secret.
While the consent screen is in *Testing*, only the test users listed there
can sign in. On the live site the redirect URI is the website's own address
followed by `/auth/oidc/callback` (`https://personabot-yl0r.onrender.com/auth/oidc/callback`),
registered in Google beside the `localhost` one and set as
`OIDC_REDIRECT_URI` on Render; the steps are in
[deploy/RENDER.md](deploy/RENDER.md), *Sign in with Google*.

The redirect URI is on the Next.js app, not the backend: Google sends the
browser to `app/auth/oidc/callback/route.ts`, which passes the code to the
backend and sends the same tab to `/signin` (`app/signin/page.tsx`). That
page returns it to where the sign-in started, the Welcome screen or the
Account page, where polling finishes the sign-in. Google accepts only HTTPS
or `localhost` redirect URIs and no raw IP addresses, so a phone on
`http://<LAN IP>:3000` cannot sign in. Use USB (`adb reverse tcp:3000
tcp:3000`, then `http://localhost:3000` on the phone, as for reminders), or a
tunnel with an HTTPS address: register `https://<tunnel host>/auth/oidc/callback`
in Google and set it as `OIDC_REDIRECT_URI`. Google's ID tokens may give the issuer as `accounts.google.com`;
both forms are accepted (`_accepted_issuers` in `backend/auth/oidc.py`).

**Welcome screen.** Setup opens for a guest with a Welcome screen: sign in
with a username and password, or with Google when it is configured (a
returning user gets their data back), *Create an account*, or *Start
without an account*, asked once per browser. The sign-in flow is
shared by the Welcome screen and Account (`frontend-next/lib/signIn.ts`,
`frontend-next/hooks/useSignInFlow.ts`). Signing out clears what the browser
kept for that person (drafts, unfinished games, the last-opened conversation,
today's mood greeting and the Welcome choice; `frontend-next/lib/signOut.ts`)
and turns off push notifications on that device, deleting its subscription
on the server. *Switch account* on Account goes back to the Welcome screen;
for a Google account it goes straight on to Google's account picker.

Going back from the provider's page with the browser's Back button cancels
the sign-in ("Sign-in was cancelled. You can keep using the app without
signing in."): on a page loaded as a Back navigation, or shown again from the
back/forward cache (`hooks/usePageRestore.ts`), a pending sign-in ends
instead of waiting. Before, the Welcome screen's button stayed on a disabled
"Starting…", or the page said "Finishing sign-in… Please wait" for up to ten
minutes. The provider's own return is a new page load and still completes.

Signing in to an existing account from a guest session, with Google or a
username and password, moves the guest's conversations, saved summaries,
memories, safety/activity/game history, reply feedback, problem reports,
questionnaire answers, mood check-ins, photos, reminders, push
subscriptions, and available settings into it
(`merge_guest_into_account` in `backend/auth/repository.py`); the person is
not asked. *Create an account* instead turns the guest itself into the
account, so nothing needs moving. The account's existing persona, avatar,
accessibility, profile and memory settings take precedence. The transfer is transactional and revokes the guest session.
User-profile settings are stored in the `user_profiles` table (migration
`20261031_22`) and transfer in the same transaction.

Guest creation, account creation, password and Google sign-in, chat
(streaming included) and speech transcription use per-IP, database-backed
fixed-window rate limits shared by application workers
(`backend/auth/rate_limit.py`; uvicorn runs with `--proxy-headers` so the
client's address is seen behind a proxy). Keep
the database clock synchronized and put a network-level rate limit in front of
the API as an additional production control.

## Operations

### Deploying

**The live app** runs on Render's free plan, at
`https://personabot-yl0r.onrender.com` (the website) and
`https://personabot-api.onrender.com` (the API), with the database on Neon's
free plan (project `morning-credit-11103098`: its production branch for
Render, a `dev` branch for local work). Anyone can open it from a link,
with no Lehigh VPN. The services are defined in [render.yaml](render.yaml)
(a Render Blueprint), and [deploy/RENDER.md](deploy/RENDER.md) walks through
setting it up, Google sign-in, and what to check when something fails.

- **Updating:** every push to `main` rebuilds and redeploys both services.
  The API's build installs the requirements, runs
  `python -m backend.database.bootstrap` (new tables, or the migrations),
  and loads the health source and Support group files; there is no separate
  pre-deploy step on the free plan.
- **Settings** marked `sync: false` in `render.yaml` (the database address,
  Gemini keys, the API address for the website, Google sign-in) are entered
  on each service's *Environment* page in Render, never in the repository.
  The website's `BACKEND_URL` is built into it, so changing it needs a
  redeploy of the website.
- **Free plan limits:** a service sleeps after 15 minutes without visitors
  and takes about a minute to wake, so open the site a few minutes before a
  demo. Reminders and push notifications do not fire while the API sleeps.
  Push also needs `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY` and
  `VAPID_SUBJECT` added on the API's Environment page; `render.yaml` does
  not set them, and without them reminders show only in the app.

**The older Lehigh server** (no longer used for the study): the app ran on
mercy behind CSE IT's HTTPS proxy at
`https://personabot.cse.lehigh.edu:8010`; the setup (services, ports,
sign-in and push keys) is in `deploy/APACHE_SETUP.md`. From your own PC (Git
Bash on Windows), `deploy/update.sh` deploys the current commit, or
`deploy/update.sh <ref>` a branch, tag or commit; only committed code goes.
On the server, `deploy/remote_update.sh` builds it in its own folder under
`releases/`, copies the database to `backups/`, runs the migrations, loads
the health source and Support group files, switches the `app` link to it and
checks that the app answers, switching back if it does not.
`deploy/update.sh --rollback` goes back to the previous release and
`--list` shows the three kept. The server keeps its own `.env`; a deploy
never copies settings or the database.

### Logs and turn timings

Backend logs go to the uvicorn console as `time LEVEL module: message`, at
`LOG_LEVEL` (default `INFO`); set `LOG_FILE` to also write them to a file,
rotated at 5 MB with five old files kept (`backend/logging_setup.py`). Only the
backend's own modules are configured, so third-party libraries stay at their
defaults. When the backend cannot be reached, the Next.js server logs the
failed request and the app gets a 502.

Each chat turn logs one `Turn timings:` line with the milliseconds from the
start of the turn to the end of each step (`setup`, `safety`, `analysis`,
`knowledge`, `weather` when looked up, `first_text` when streamed, `reply`,
`before_save`, `total`), with `safety_level` and `streamed`, and saves the
marks up to `before_save` as `timings_ms` in the reply's metadata
(`backend/timing.py`).
The safety classifier has 12 seconds for both of its attempts together
(`classifier_budget_seconds` in `backend/main.py`); when that runs out the
reply goes ahead with the rule-based outage result.

### Model routing

All model-backed tasks use a shared Gemini router. By default, each task
continues to use `GEMINI_MODEL`; no unverified fallback model is assumed.
Configure an ordered, comma-separated model pool per task to enable failover:

```env
LLM_CHAT_RESPONSE_MODELS=gemini-2.5-flash,another-enabled-model
LLM_SAFETY_CLASSIFICATION_MODELS=gemini-2.5-flash,another-enabled-model
```

The task names are `SAFETY_CLASSIFICATION`, `GMMAR_ANALYSIS`,
`CHAT_RESPONSE`, `MEMORY_EXTRACTION`, `SUMMARIZATION`, `ACTIVITY_SELECTION`,
`AUDIO_TRANSCRIPTION` and `REMINDER_EXTRACTION` (`LLMTask` in
`backend/llm/models.py`). These uppercase names are used in
`LLM_<TASK>_MODELS`; `LLM_ROUTES_JSON` uses the lowercase task values shown in
the JSON example. Models in an audio pool must support audio input.
For route-specific capabilities, timeouts, retries, or concurrency, set
`LLM_ROUTES_JSON` to a JSON object mapping task names to ordered route objects.
Only Gemini providers are registered, one per API key (see *Several API keys*
below). A route object uses
`provider`, `model`, `priority`, `timeout_seconds`, `maximum_attempts`,
`maximum_concurrency`, `enabled`, and `capabilities` fields. Audio route
capabilities must include both `text` and `audio`. Retryable capacity/network
errors use the next enabled compatible route; invalid requests, authorization
errors, and invalid structured output do not trigger model cycling. Each task
takes at most three models (or three `LLM_ROUTES_JSON` routes, or three per
key when the routes name their `provider`); a longer list stops the backend at
startup. Routing configuration is read once when the
backend starts, so restart the backend after changing it (`--reload` does not
watch `.env`).

**Gemma models.** Gemma rejects a structured-output schema that carries many
length and range limits with `400 INVALID_ARGUMENT`, and a 400 is not retried
on the next model: with Gemma first in `LLM_MEMORY_EXTRACTION_MODELS`, no
memory was ever offered. Models whose name starts with `gemma` are therefore
sent a simplified copy of the schema, with references inlined and those limits
removed (`gemma_json_schema` in `backend/llm/provider.py`); the full Pydantic
model still validates every reply, so the limits still apply. Gemma is slower
than the flash-lite models (about 11 seconds for a reply in a test run), so it
suits background work such as memory extraction better than the safety check
or the reply.

Each model has its own `timeout_seconds`, and a request also has an overall
time limit across all its models: 55 seconds by default
(`ModelRouter` in `backend/llm/router.py`). The turn analysis
(`gmmar_analysis`) has a shorter overall limit of 8 seconds
(`TASK_TIME_BUDGETS` in `backend/llm/config.py`). When the limit is reached,
the reply goes ahead without the analysis, as it does when every model fails,
instead of waiting for each model in turn during an outage. A model that fails
quickly (such as a 503) still leaves time to try the next one.

**Several API keys.** Extra keys go in `GEMINI_API_KEYS`, comma-separated;
`GEMINI_API_KEY` is still read and tried first, and a key listed twice is used
once (`load_gemini_api_keys` in `backend/llm/config.py`). Each key gets its own
provider, `gemini`, `gemini_2`, `gemini_3` and so on, and its own client, so the
logs name the provider, never the key. Every model in a task's list is tried
on each key before the next model: with two keys and
`LLM_CHAT_RESPONSE_MODELS=primary,fallback` the order is primary on `gemini`,
primary on `gemini_2`, fallback on `gemini`, fallback on `gemini_2`. An
`LLM_ROUTES_JSON` list whose routes do not name a `provider` is repeated for
each key the same way; one whose routes name their providers is used as
written. Quotas belong to a Google Cloud project, not a key, so extra keys add
capacity only when they come from other projects. An invalid or revoked key
(400, 401 or 403) still stops the request instead of moving to the next key.

**Skipping a failing model.** One retryable failure (408, 429, 5xx or a
timeout) skips that model for
two minutes (longer if the provider sends Retry-After), for every task: an
overload seen by the safety check also sends the turn analysis and the reply
straight to the next model (`CIRCUIT_*` in `backend/llm/config.py`). A 429 is
that key's quota, so it skips the model only on that key and the same model
is asked on the next key; a 503 or timeout is the model's, so the model is
skipped on every key (`KEY_LIMIT_STATUS_CODES` in `backend/llm/router.py`). A model
that answers 404 is still skipped only for the task that hit it, for 10
minutes (`MISSING_MODEL_COOLDOWN_SECONDS`). By default a reply
model has 15 seconds to start (streamed) or to finish (not streamed); once a
streamed reply has started it may run to 35 seconds
(`STREAMING_TIMEOUT_SECONDS`). Every skip moves work to the next model in the
list, so with gemini-3.6-flash as a fallback, an outage of the lite models
spends more of its quota. `python -m scripts.benchmark_failover` replays
measured model behaviour through the router to compare settings.

Example JSON route (including the capability required for transcription):

```json
{
  "chat_response": [
    {
      "provider": "gemini",
      "model": "your-enabled-primary-model",
      "priority": 1,
      "timeout_seconds": 30,
      "maximum_attempts": 1,
      "maximum_concurrency": 10,
      "capabilities": ["text", "structured_output"]
    },
    {
      "provider": "gemini",
      "model": "your-enabled-fallback-model",
      "priority": 2,
      "timeout_seconds": 30,
      "maximum_attempts": 1,
      "maximum_concurrency": 10,
      "capabilities": ["text", "structured_output"]
    }
  ],
  "audio_transcription": [
    {
      "provider": "gemini",
      "model": "your-audio-capable-model",
      "priority": 1,
      "capabilities": ["text", "audio"]
    }
  ]
}
```

Set that JSON as a single-line `LLM_ROUTES_JSON` environment value. The
configured model IDs must be available on every configured key
(`GEMINI_API_KEY` and `GEMINI_API_KEYS`).

### Reports and inboxes

All of these are read-only and run from `persona_chatbot/`. The first
eight read the database in `DATABASE_URL`; `source_check` reads
`resources/` and fetches the source pages; the two scripts need no
database. Most database reports take `--days N` (`persona.report`:
`--since YYYY-MM-DD`; `conversation.report` has no `--days`) and
`--json out.json`. None prints message text or who someone is, unless noted.

| Command | What it tells you |
|---|---|
| `python -m backend.feedback.report` | Reply ratings: helpful rate overall and by stage, session type, model, prompt version, settings…; `--comments` adds the written comments to the JSON (see [Reply feedback](#reply-feedback)). |
| `python -m backend.feedback.inbox` | Problem reports and suggestions users sent, printing their text and browser, with `--save-images` for their pictures (see [Send feedback](#send-feedback-problems-and-suggestions)). |
| `python -m backend.gmmar.repetition_report` | How often replies repeated earlier ones (see [Repetition controls](#repetition-controls)). |
| `python -m backend.conversation.report` | Do people come back: return within a week and in weeks 2–4, weekly active users, messages per user; guests and accounts apart. Only times are read. |
| `python -m backend.auth.report` | How people start: Welcome screen shown, chose guest, Google sign-ins started and finished by where they started, returning or new accounts. Username and password sign-ins are not counted. |
| `python -m backend.reminders.report` | What people did when a reminder came due (done, skipped, missed) by kind, with and without a phone notification. |
| `python -m backend.llm.report` | Model reliability per task: answered by the first route, key or model switches, failures, median and p95 time. |
| `python -m backend.persona.report` | Which setup answers people keep or change, per question; small counts are shown as "<5". |
| `python -m backend.knowledge.source_check resources` | Health source pages that changed, moved or need review (see [Checking sources and publishers](#checking-sources-and-publishers)). |
| `python -m scripts.measure_advice` | Scores the advice detector against labelled replies (see [Follow-up questions](#follow-up-questions-conversational-initiative)). |
| `python -m scripts.benchmark_failover` | Replays measured model behaviour through the router to compare settings (see [Model routing](#model-routing)). |

The sign-in counts come from `sign_in_events` (migration `20261106_27`).
The model figures come from `model_calls` (migration `20261106_28`): the
model, API key, tries and time of each model request, written in the
background; `MODEL_CALL_LOG=off` stops it, and rows are kept
`MODEL_CALL_RETENTION_DAYS` (90 by default).

## Research background

The app builds on two papers. The PDFs are kept outside this repository, in
`../papers/`, with a summary of CareMirror and what it means for this app in
`../plans/Paper review.md`.

**PersonaBot: the foundation.** Bo Gao, Zhiwei Zeng, Yue Yu, Iain Philip
Werry, Chung Leung Chan, Ming Chen, Huiguo Zhang, Bo Huang, Jun Ji, Cyril
Leung and Chunyan Miao. 2026. "It Seems to Understand My Heart": An Empirical
Study of Persona-Driven Persuasive AI Agent for Aging-in-Place in Singapore.
In *Proceedings of the 2026 CHI Conference on Human Factors in Computing
Systems (CHI '26)*, Barcelona, Spain. ACM.
https://doi.org/10.1145/3772318.3791422

- **Paired personas.** Their Dual-Persona Framework builds a persona of the
  user and pairs them with an assistant persona they prefer. Here, that is
  the *About you* profile and the assistant chosen at setup (picture, name,
  tone, how often it asks), both changeable later in Settings.
- **GMMAR.** Their conversation framework, Greeting → Mirror → Match → Ask →
  Recommend, is how every reply here is shaped (see
  [Key ideas](#key-ideas)).
- **Differences.** PersonaBot ran in Singapore homes with IoT sensing; this
  app is a web app with no home sensors, and its health sources, support
  groups and emergency numbers are set up for the United States.

**CareMirror: caregiver features.** Jiayue Melissa Shi, Ethan Nguyen,
Drishti Goel, Upasana Natarajan, Shashwat Srivatsa, Daniel S. Brown, Violeta
J. Rodriguez, Dong Whi Yoo, Ravi Karkar and Koustuv Saha. 2026. CareMirror:
Bringing Caregiver Wellbeing into the Dementia Care Ecosystem. arXiv
preprint arXiv:2609.17434. Cited in this README and in code comments as
"CareMirror, Shi et al. 2026", with section numbers (§) of the preprint.

- **What it shaped:** asking how the caregiver is holding up with a time
  frame ("today" or "this week"), mood buttons so the caregiver's own choice
  counts over the assistant's guess, the *Your mood* page and its gentle
  wording, and the *Support and resources* page sorted by what the person
  needs (see [Caregiver mode](#caregiver-mode),
  [Memory and mood](#memory-and-mood) and
  [Support and resources](#support-and-resources-find-a-group)).
- **Differences.** CareMirror also has a clinician-facing portal; this app
  has only the caregiver's side, and nothing is shared with clinicians.
