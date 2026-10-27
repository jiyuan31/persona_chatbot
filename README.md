# persona_chatbot
An AI assistant with user-defined persona.

## Authentication

The API no longer accepts `X-User-ID`. Chainlit creates a server-issued guest
session automatically; optional account sign-in uses the backend's existing
OIDC authorization-code flow. The backend issues short-lived bearer sessions
and scopes conversation history to the authenticated application user.

Set `SESSION_TOKEN_PEPPER` in the untracked `.env` to a random value of at least
32 bytes (for example, `python -c "import secrets; print(secrets.token_urlsafe(48))"`).
The backend stores only HMAC hashes of application tokens and
temporarily encrypts OIDC PKCE verifiers with a key derived from this pepper.
Changing the pepper invalidates active application sessions and pending login
flows. Do not commit the pepper.
Run `alembic upgrade head` before starting against an existing database;
the application checks database connectivity at startup but does not create or
alter schema tables. Alembic owns all schema changes.

Configure `OIDC_ISSUER`, `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET`, and
`OIDC_REDIRECT_URI` only when enabling optional account sign-in. Register the
backend callback URL with the provider. OIDC state, nonce, PKCE, and ID-token
validation remain handled by the backend flow; Chainlit's generic OAuth
callback is not used.

Signing in from a guest session explicitly confirms transferring its
conversations, memories, safety/activity/game history, and available settings.
Existing account persona, avatar, accessibility, and memory settings take
precedence. The transfer is transactional and revokes the guest session.
User-profile settings use the existing in-memory repository, so they transfer
only within the backend process that handled the confirmation.

Guest creation, OIDC login, chat, and speech transcription use
database-backed fixed-window rate limits shared by application workers. Keep
the database clock synchronized and put a network-level rate limit in front of
the API as an additional production control.

## Conversation memory

Chat turns are persisted separately from long-term memory. Conversation
summaries are generated after 16 new messages and are combined with recent
messages to provide continuity. The assistant may propose at most one
long-term memory per turn; a proposal is pending and is not used until the
user confirms it. Expired, rejected, superseded, or deleted memories are
never retrieved.

In Chainlit, users can ask **“What do you remember about me?”**, say
**“Forget [saved detail]”**, say **“Change memory [saved detail] to [new
detail]”**, or turn memory on/off. Memory can also be managed through:

- `GET /users/me/memories`
- `GET` and `PUT /users/me/memory-settings`
- `POST /users/me/memories/{memory_id}/decision`
- `PATCH` and `DELETE /users/me/memories/{memory_id}`
- `DELETE /users/me/memories` to delete all memories

**Caregivers.** When the profile says the user cares for someone, a memory
can also be about that person (`subject: "care_recipient"`, migration
`20261024_12`). Only practical routines and preferences the user stated
are allowed: no names, conditions, medicines or incidents
(`backend/memory/policy.py`). They are stored as at least medium
sensitivity, still need the user's confirmation, are labelled in the
prompt, are used only while the user is a caregiver, and appear in their
own section of the memories page.

`PUT /users/me/memory-settings` takes `memory_enabled` and/or
`mood_tracking_enabled`; a setting left out is unchanged.

**Mood tracking.** Each reply in a saved conversation records the user's
mood that turn (`affect` in the assistant message metadata), which caregiver
mode uses to notice strain over time. *Track my mood* on the Memories page
(`mood_tracking_enabled`, on by default) turns this off: no `affect`,
`caregiver_strain`, `support_nudge` or `support_form` is recorded and the
strain check is skipped. Private sessions never record mood. Saved journal sessions show
the user that mood may be noted. Migration `20261025_14` adds the column.

Every memory API operation is scoped to the authenticated user. Disabling
memory prevents future extraction and retrieval but preserves saved entries
for review or deletion. Chat history and conversation summaries remain
separate from this setting.

Apply the database schema with `alembic upgrade head` before starting the
application. SQLite does not create the PostgreSQL-only GIN full-text index.
Conversation history is stored in the application database and available from
the Chainlit **Conversation history** and **New conversation** controls. The
history API only returns conversations belonging to the current authenticated
user; opening one resumes its backend conversation context. Earlier messages
remain visible in the current Chainlit view after switching, while new replies
are saved to the selected conversation.

- `GET /conversations` lists the current user's conversations 10 at a time.
- `GET /conversations/{conversation_id}` returns that user's saved transcript.

## Opening greeting

The assistant speaks first. After the user picks what to do and saved or
private, the Next.js app shows a greeting from
`GET /conversations/greeting?session_type=…&local_hour=…&variant=…`, and
sends the same options as `greeting` in `POST /conversations`, which saves
that text as the first assistant message (metadata `greeting: true`).
Conversations are still created on the first message or game, so an
unused greeting leaves nothing in the history.

Greetings are fixed templates (`backend/conversation/greeting.py`), not
model output: they use the persona name, the preferred name and the time of
day, never memories, and fit the session type ("How was your day?" when
journaling). With *Only when needed* follow-up questions they ask nothing.
Once the assistant has spoken, the first user turn is no longer treated as
the greeting stage. The legacy Chainlit app does not send `greeting`.

## Session types and reflective journaling

A conversation is created with a `session_type`: `talk` (default),
`journal` ("Reflect on my day"), `information` or `plan` ("Plan a small next
step"). The mode is a system-level instruction to the response generator
(`backend/gmmar/session_modes.py`) and also changes the GMMAR stage choice
(table below).

Caregivers also see **Help caring for someone** when starting (see
[Caregiver mode](#caregiver-mode)).


| Mode | Behaviour |
|---|---|
| `talk` | Unchanged. |
| `journal` | Listen, reflect, help make meaning. Never reaches Recommend unless the user explicitly asks for advice; the advice-permission Ask stage becomes Mirror. No memories read or created, no knowledge sources, no activity suggestions. Mood is still noted unless the user turns off *Track my mood* (see below). |
| `information` | Answers directly; no advice-permission question. |
| `plan` | At most one suggestion at a time. |

**Fixed limits in code (journaling).** Every journaling reply is checked for
a therapy technique or term (thought records, reframing, breathing or
grounding exercises, CBT/DBT…), unrequested advice ("you could try…") and
more than one question. If it breaks one, it is regenerated once with the
broken rules named; anything still breaking them is trimmed. What had to be
corrected is stored as `journal_adjustments` in the assistant message
metadata, so you can measure how often the limits stepped in. Journaling is
not CBT, DBT or therapy, and is not presented as such.

**Private summary and Journal.** `POST /conversations/{id}/journal-summary`
returns a summary for the user to read; it is not stored. The user can edit
it, then choose *Save summary*, *Save whole entry* (summary plus a server-side
copy of the transcript) or *Don't save*: `POST /users/me/journal`.
`GET /users/me/journal` lists entries and `DELETE /users/me/journal/{id}`
deletes one permanently. Saved entries survive the end of a private session.
Migration `20261019_10` adds `conversations.session_type` and `journal_entries`.

## Caregiver mode

A user is a caregiver when their profile says they care for "Someone I care
for" or "Both". The logic lives in `backend/gmmar/caregiving.py`; everything
below is off for other users.

**Starting a conversation.** Caregivers also see **Help caring for
someone** when starting. It creates a `talk` conversation with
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
they care for, the reply uses its one question to ask how the user
themself is holding up. When no question is allowed that turn, it ends with
one warm sentence instead; when the user is venting, said "not now" or
asked for a pause, the check-in waits. A turn about the user (`self` or
`both`) resets the count, and journaling has no check-ins. Each check-in is
recorded as `caregiver_check_in` (`question` or `statement`).

**Mood and strain over time.** Every reply records the user's mood for that
turn (`affect`: positive, neutral, worried, sad, frustrated, tired, angry
or uncertain, from the turn analysis) in the assistant message metadata. For
caregivers, a turn where they sound worried, sad, frustrated, tired or
angry about caregiving is also marked `caregiver_strain`. This needs *Track
my mood* to be on (see [Conversation memory](#conversation-memory)).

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
- If no question is allowed this turn, nothing is raised and it is tried
  again on a later strained turn.

Raising support takes the place of that turn's check-in. It happens at most
once every 3 days (counted only when it was actually raised), never while
the user is venting or has said "not now", and never in journaling; the
reply never says the mood was tracked. Each time is recorded as
`support_nudge` (`run` or `week`) for evaluation.

**Memories about the person they care for** are described under
[Conversation memory](#conversation-memory): practical routines and
preferences only, confirmed by the user, and used only while the user is a
caregiver.

## Follow-up questions (conversational initiative)

The persona setting `follow_up_frequency` answers “How often should your
assistant ask follow-up questions?”: `only_when_needed`, `sometimes`
(default) or `often`. It appears in setup and in *Assistant settings*;
personas saved before it existed get `sometimes`. No migration is needed.

Each turn, `backend/gmmar/initiative.py` decides whether the reply may ask
one question, then enforces that on the draft in code (not only in the prompt):

- never more than one question per reply (`MAXIMUM_QUESTIONS_PER_TURN = 1`);
- *Sometimes*: no question if either of the last two replies asked one;
  *Often*: never three in a row; *Only when needed*: only to clarify;
- never when the user says they want to vent, says “not now”, “stop”,
  “no thanks” or similar, or the analyzer classifies the turn as a refusal;
- a needed clarification is not held back by the recency rule.

Under the latest reply the chat shows **Keep talking**, **Give me
suggestions** and **Pause here** (sent as `ChatRequest.interaction`). *Keep
talking* lets the assistant carry on with one optional question; *Give me
suggestions* counts as asking for advice; *Pause here* gets a fixed,
question-free reply with no model call (typing “pause here” works too).
Each assistant message records `question_policy` (for example
`allowed`, `blocked:venting`, `blocked:recent_question`) and any
`interaction` in its metadata, for evaluation.

## Repetition controls

`backend/gmmar/repetition.py` keeps replies from recycling earlier ones.
The model is told which openings, questions and suggestions the last five
replies used. The finished reply is then compared with those replies (same
first four words, a sentence about 70% the same, or a suggestion already
given), and a repeat is regenerated once. Fallback and *Pause here* texts
rotate between several wordings.

Each checked reply stores `repetition_adjustments` in its metadata: `[]`
when fresh, otherwise what the first draft repeated, plus `unresolved` if
the retry still repeated. Safety, pause and game replies are not checked
and have no entry. To see how often replies repeat:

```bash
python -m backend.gmmar.repetition_report --days 7 --json report.json
```

It prints the repetition rate overall, by session type, by problem and by
day, how many repeats the retry fixed, and how many extra model calls that
cost. It is read-only. Private sessions count only until they are deleted.

## Private sessions

A conversation is created with `privacy_mode` `"saved"` (the default) or
`"ephemeral"` (a private session): `POST /conversations {"privacy_mode": "ephemeral"}`.
The Next.js app asks which one before the first message and always shows the
current mode.

A private session:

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

## Approved knowledge sources

When a chat message is about sleep, nutrition, physical activity,
hydration, or caregiving (caring for someone else: wandering, respite,
adult day programs, the caregiver's own stress), `/chat` searches the
approved knowledge base and, if anything matches, adds a
`knowledge_sources` entry to the prompt telling the model to use only those
sources (labelled `S1`, `S2`, …) for health facts. Turns with a safety
concern and journaling turns skip this step.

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
support resources.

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

Search uses PostgreSQL full-text search (`to_tsvector`) on PostgreSQL and a
term-matching search on SQLite. Both only return resources that are
`approved`, match the locale, and are not past `review_due_at`. The locale
comes from the user's profile country (United States → `en-US`, Singapore
→ `en-SG`, `backend/user_profile/country.py`); otherwise from
`KNOWLEDGE_LOCALE` (default `ACTIVITY_LOCALE` or `en-SG`). The same country
answer picks the emergency and crisis numbers in safety replies (U.S.: 911
and 988; Singapore: 995, 999 and Samaritans of Singapore 1767; anyone else:
`DEPLOYMENT_REGION`, which gives no numbers by default). On SQLite, chunks from the
detected topic are always candidates and are ranked by how many query terms
they contain.

The knowledge tables start empty. Load the JSON files under `resources/`
(one resource per file, see the existing examples) with:

```bash
python -m backend.knowledge.ingestion resources
```

Run it from `persona_chatbot/` after `alembic upgrade head`. It writes to the
database in `DATABASE_URL` (default `persona_chatbot.db`), so set
`DATABASE_URL` to try it on a copy first. Re-running it updates resources by
`external_id` and replaces their chunks.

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
> Singapore users therefore get no approved sources until real `en-SG`
> resources are added. The `local_services` file's topic, `local_resource`,
> is also not one of the topics above, so it would not be searched even if
> approved.

### U.S. resources (`*-en-us.json`)

Fourteen resources summarize U.S. sources in our own words. All are
`"status": "approved"`, so `/chat` uses them for `en-US` users. The last
column is the date the summary was last checked against the source page
(`metadata.source_checked_on`):

| Topic | File | Source | Checked |
|---|---|---|---|
| sleep | `sleep/cdc-sleep-basics-en-us.json` | CDC, About Sleep (ages 18–60, 61–64, 65+) | 2026-10-25 |
| sleep | `sleep/nhlbi-healthy-sleep-habits-en-us.json` | NHLBI, Healthy Sleep Habits | 2026-10-19 |
| physical_activity | `activity/cdc-physical-activity-older-adults-en-us.json` | CDC, guidelines for adults 65+ | 2026-10-19 |
| nutrition | `nutrition/dga-2025-2030-older-adults-en-us.json` | Dietary Guidelines for Americans 2025–2030 | 2026-10-19 |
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

> **The approvals still need a person's sign-off.** Every file says
> `"reviewed_by": "developer"` and `"reviewed_at": "2026-10-01"`, which is
> earlier than the dates in the table, so the recorded review predates the
> summaries as they are now. Before any study use, have a reviewer check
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

Set `KNOWLEDGE_LOCALE=en-US` in `.env` so `/chat` searches these files
for users whose profile names no country (users who chose the United
States always get them).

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
| `SOURCE_UPDATED` | The page's date is later than `metadata.source_page_date` (the version you summarized) | Re-check the summary, then update `source_page_date` |
| `SOURCE_CHANGED` | A PDF's contents differ from `metadata.source_sha256` | Same as above |
| `GONE` / `MOVED` / `UNREACHABLE` | The page returns 404, redirects, or does not load | Find the new page or a replacement source |
| `BLOCKED` | The site refused the automatic check (401/403/429) | Check the page by hand in a browser |
| `NO_SOURCE_DATE` | The page states no date and has no stored fingerprint | Check by hand. For PDFs, copy the printed `source_sha256` into `metadata` when approving |
| `REVIEW_OVERDUE` / `REVIEW_INCOMPLETE` | An approved resource is past `review_due_at`, or lacks reviewer details | Review it again |
| `PUBLISHER_NOT_LISTED` / `PUBLISHER_UNCHECKED` | The website is not in `resources/publishers.json`, or nobody has checked it yet | See below |

Only dates a page shows readers count (for example CDC's `cdc:last_updated`,
"Last updated on …", "Last Reviewed …"). A hidden `dateModified` that is later
than the shown date is reported as `PAGE_RESAVED`, a note rather than a
warning, because sites often re-save pages without changing them.

**Publishers.** A site's mission, funding and medical review board are on
separate "About" pages written as free text, so they cannot be checked
reliably by a script. `resources/publishers.json` lists each allowed
publisher's website with links to those pages (each link was confirmed to load
on 2026-10-19; `null` means none was found). A person reads them once and fills
in `checked_by`, `checked_at` and `check_due_at`. The checker then only
reminds you when a check is missing or due. The ingestion command skips
`publishers.json`. It lists the seven publishers the U.S. resources use
(CDC, NHLBI, NIDDK, the National Academies, the Dietary Guidelines, NIA and
ACL); none has been checked yet, so the source checker reports
`PUBLISHER_UNCHECKED` for all of them.

Some sites block or rate-limit scripts (nih.gov, hhs.gov and usda.gov returned
403, and nationalacademies.org 429). The checker names itself honestly in its
`User-Agent`, waits one second between requests (`--delay`), and reports a
block as "check by hand".

## Model routing

All model-backed tasks use a shared Gemini router. By default, each task
continues to use `GEMINI_MODEL`; no unverified fallback model is assumed.
Configure an ordered, comma-separated model pool per task to enable failover:

```env
LLM_CHAT_RESPONSE_MODELS=gemini-2.5-flash,another-enabled-model
LLM_SAFETY_CLASSIFICATION_MODELS=gemini-2.5-flash,another-enabled-model
```

The task names are `SAFETY_CLASSIFICATION`, `GMMAR_ANALYSIS`,
`CHAT_RESPONSE`, `MEMORY_EXTRACTION`, `SUMMARIZATION`, `ACTIVITY_SELECTION`,
and `AUDIO_TRANSCRIPTION`. These uppercase names are used in
`LLM_<TASK>_MODELS`; `LLM_ROUTES_JSON` uses the lowercase task values shown in
the JSON example. Models in an audio pool must support audio input.
For route-specific capabilities, timeouts, retries, or concurrency, set
`LLM_ROUTES_JSON` to a JSON object mapping task names to ordered route objects.
Only the Gemini provider is currently registered. A route object uses
`provider`, `model`, `priority`, `timeout_seconds`, `maximum_attempts`,
`maximum_concurrency`, `enabled`, and `capabilities` fields. Audio route
capabilities must include both `text` and `audio`. Retryable capacity/network
errors use the next enabled compatible route; invalid requests, authorization
errors, and invalid structured output do not trigger model cycling. Routing
configuration is read once when the backend starts.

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
configured model IDs must be available to the account behind `GEMINI_API_KEY`.
