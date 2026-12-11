# frontend-next: the interface

The Next.js (App Router) interface for the FastAPI backend: the way people
use the app. (An older Chainlit interface has been removed.) The live site is
https://personabot-yl0r.onrender.com, deployed on Render (see
[Deploying](../README.md#deploying)).

To run it, see [Getting started](../README.md#getting-started) in the main
README: start the backend first, then here:

```powershell
copy .env.local.example .env.local   # macOS/Linux: cp
npm install
npm run dev        # http://localhost:3000
npm test           # unit tests (Vitest)
```

What each feature does on the backend side is in the [main
README](../README.md); this file says where it lives in the interface.

## Where things are

| Folder | What it holds |
|---|---|
| `app/` | Pages (one folder per route, below) and the server routes in `app/api/`. |
| `components/` | Pieces of pages: the chat panel, cards under replies, the sidebar, forms. |
| `hooks/` | Shared behaviour: sending messages, recording voice, speech, push, sign-in. |
| `lib/` | Plain logic with no UI (most of it unit-tested): API calls, dates, groups, moods, safety notes. `lib/server/` runs only on the Next.js server. |
| `styles/` | `tokens.css` (colours, sizes, both themes) and `layout.css`. |
| `tests/unit/` | Vitest unit tests, one file per `lib/` module mostly. |

## Pages

| Page | Route | Main files | More in the main README |
|---|---|---|---|
| Setup and Welcome | `/setup` | `app/setup/page.tsx` | [Accounts and sign-in](../README.md#accounts-and-sign-in) |
| Mood check-in | `/chat/check-in` | `app/chat/check-in/page.tsx`, `components/WellbeingTabs.tsx` | [Daily mood check-in](../README.md#daily-mood-check-in) |
| Your mood | `/chat/mood` | `app/chat/mood/page.tsx`, `lib/mood.ts` | [Memory and mood](../README.md#memory-and-mood) |
| Questionnaires | `/chat/wellbeing` | `app/chat/wellbeing/page.tsx`, `lib/wellbeing.ts` | [Wellbeing check-ins](../README.md#wellbeing-check-ins-questionnaires) |
| Chat | `/chat`, `/chat/new`, `/chat/<id>` | `components/ChatPanel.tsx`, `components/SessionStart.tsx`, `lib/topics.ts`, `components/ChatTopBar.tsx` | [Conversations](../README.md#conversations) |
| History | `/chat/history` | `app/chat/(talk)/history/page.tsx`, `components/ConversationList.tsx`, `components/HistoryTabs.tsx` | [Conversations](../README.md#conversations) |
| Memories | `/chat/memories` | `app/chat/(talk)/memories/page.tsx`, `components/MemoryOffers.tsx` | [Memory and mood](../README.md#memory-and-mood) |
| Photo album | `/chat/photos` | `app/chat/photos/page.tsx`, `components/PhotoStoryAddition.tsx` | |
| Reminders | `/chat/reminders` | `app/chat/reminders/page.tsx`, `components/ReminderForm.tsx` | [Reminders](../README.md#reminders) |
| Games | `/chat/games`, `/chat/games/album` (stickers) | `components/GamePanel.tsx`, `components/StickerAlbums.tsx` | [Games](../README.md#games) |
| Support | `/chat/groups` | `app/chat/groups/page.tsx`, `lib/groups.ts` | [Support and resources](../README.md#support-and-resources-find-a-group) |
| Saved summaries | `/chat/summaries` (`/chat/journal` redirects) | `app/chat/(talk)/summaries/page.tsx`, `components/JournalSummaryCard.tsx` | [Session types](../README.md#session-types-and-reflective-journaling) |
| Settings | `/chat/all-settings` | `lib/settingsHub.ts` | (below) |
| Text and voice | `/chat/accessibility` | `hooks/useAccessibility.ts`, `lib/speech.ts` | [Text and voice](../README.md#text-and-voice-accessibility) |
| Your assistant | `/chat/settings` | `components/PersonaFields.tsx` | [Follow-up questions](../README.md#follow-up-questions-conversational-initiative) |
| About you | `/chat/profile` | `components/ProfileFields.tsx` | [Caregiver mode](../README.md#caregiver-mode) |
| Account | `/chat/account` | `hooks/useSignInFlow.ts`, `lib/signOut.ts` | [Accounts and sign-in](../README.md#accounts-and-sign-in) |
| Send feedback | `/chat/feedback` | `app/chat/feedback/page.tsx`, `lib/images.ts` | [Feedback](../README.md#feedback) |
| Sign-in return | `/signin` | `app/signin/page.tsx` | [Accounts and sign-in](../README.md#accounts-and-sign-in) |

**Side menu.** One plain list, always on screen (`components/AppNav.tsx`,
`lib/appNav.ts`): a column on the left, or a bar along the bottom of a
phone with short labels. *Check-in* (the first page after logging in, with
tabs *Mood check-in*, *Your mood* and *Questionnaires*, and an "N ready"
count of suggested questionnaires), *Chat* (the conversation, with tabs
*Current*, *History* and *Memories*; *History* has the saved summaries too),
*Photo album*, *Reminders*, *Games*, *Support* and **Settings**. Settings
(`app/chat/all-settings`, its own path because `/chat/settings` is Your
assistant) has *Text size* at the top (`components/TextSizeQuick.tsx`,
changes straight away), then *Text and voice*, *Your assistant*, *About
you*, *Account*, *Mood tracking*, *Memories* and *Send feedback*
(`lib/settingsHub.ts`). While one of them is open, Settings stays
highlighted (`aria-current="true"`) and their *Back* returns to Settings.
At the foot of the menu (not on a phone), the account corner
(`components/AccountCorner.tsx`) shows *Guest* with *Sign in*, or the
signed-in name with *Switch* and *Sign out*, which ask first. Tests:
`tests/unit/settingsHub.test.ts`, `tests/unit/accountCorner.test.ts`.

## How the interface works

**Talking to the backend.** The browser never calls the backend directly:
`app/api/[...path]/route.ts` passes each request on (`lib/server/backend.ts`)
and keeps the backend session in an HttpOnly cookie (`lib/server/session.ts`,
`app/api/session/route.ts`), so the token never reaches page scripts.
`lib/api.ts` is the client side. For `/users/me/feedback` only, the proxy
also forwards the browser's User-Agent.

**The chat.** Routes, race-safe sending, unsent drafts, a live region that
announces replies to screen readers, and *load earlier*. While a reply is on
its way, an assistant bubble shows pulsing dots and "Thinking…", with calmer
words after 10 and 40 seconds (`components/ThinkingBubble.tsx`). The
streamed reply is shown word by word at a steady pace rather than in the
bursts it arrives in, carrying on into the saved reply until caught up
(`hooks/useSmoothText.ts`); where the device asks for reduced motion, the
thinking bubble stays until the reply is complete. Rename and Delete are in
each conversation's menu (`components/ConversationMenu.tsx`). Tests:
`tests/unit/thinking.test.ts`, `tests/unit/smoothText.test.ts`.

**Starting a conversation.** The assistant's picture and name over "What
would you like to do, *name*?", then *Talk freely* and *Reflect on my day*,
then *Or talk freely about…* with seven topic buttons, a caregiver's own
topic first (`components/SessionStart.tsx`, `lib/topics.ts`; see
[New conversation screen](../README.md#new-conversation-screen)). A topic
starts *Talk freely* with a greeting that asks about it, titled with the
topic, and the daily check-in card waits until the user has answered
(`topicStart` in `lib/moodGreeting.ts`). Coming back to it (a reload, the `/chat`
redirect, signing in), it is split in two: *Pick up where you left off*, with
*Continue "…"* for the most recently active saved conversation if it was
active in the last 7 days (`lib/continueConversation.ts`), then *Or start
something new* above the usual choices. The heading is *Welcome back* there,
*New conversation* only on the start screen a *New conversation* click opens,
and the chosen kind (*Talk freely*; `lib/panelTitle.ts`) or topic (*Looking
back*; `topicLabel` in `components/ChatPanel.tsx`) until the first message. A *New conversation* click already asked for
something new, so that start screen skips it (`lib/newConversation.ts`), as
does starting from a saved summary. There is no separate saved / private
step: a conversation starts saved (*Reflect on my day* starts private;
`lib/privacy.ts`), and the mode banner just above the message box says which,
with *Make private* / *Save it instead* until the first message is sent
(`components/PrivacyMode.tsx`). The banner is always visible and lists exactly
what is kept; journaling sessions show "A space to reflect, not therapy" there.
Leaving or ending a private session deletes it
(`hooks/usePrivateSession.ts`). Every session offers *Save summary*
(`components/JournalSummaryCard.tsx`): an editable private summary with
*Save summary*, *Save whole entry* or *Don't save*. Users who are not set up
as caregivers see a plain line, *Caring for someone? Turn on caregiver
support*, which opens About you at that question.

**Identifying-information check.** Before a message is sent,
`lib/disclosure.ts` looks for full names, phone numbers, emails, street
addresses, government or insurance IDs, medical record numbers and detailed
health information about another person. If it finds any,
`components/DisclosureCheck.tsx` offers *Review and edit* (a suggested
redacted version the user can edit), *Send as written* or *Cancel*. It runs
in the browser, so removed details never reach the server; typed and voice
messages are both checked. It is rule-based and deliberately conservative:
"my mother" or "my husband has diabetes" never trigger it, and it will miss
some identifiers (for example a full name whose first name is not in
`lib/commonFirstNames.ts` and has no context such as "named …"). Tests:
`tests/unit/disclosure.test.ts`.

**Cards under a reply.**

- *Remember this?* and *Saved to your memories* (with *Edit* and *Undo*):
  `components/MemoryOffers.tsx`.
- *Set this reminder?* with *Set reminder*, *Edit* (the Reminders page's own
  form, `components/ReminderForm.tsx`, to fix a misread time or date first)
  and *Not now*: `components/ReminderProposalCard.tsx`. Due reminders show
  as a large card (`components/DueReminders.tsx`).
- *Find a group*, when the user sounds lonely or asks about groups: opens
  Support; *Not now* hides it on this device (`components/GroupOffer.tsx`,
  `lib/groups.ts`).
- Mood buttons (*Doing okay*, *Tired*, *Struggling*) under a caregiver
  check-in, and the daily mood check-in on the user's first message of the
  day in any saved conversation: under a new "Talk freely" or Journal
  greeting, or on a check-in card (*Welcome back* in an older conversation),
  each with a quiet grey *Skip today* pill (`components/ReplyControls.tsx`,
  `lib/moodGreeting.ts`, `checkInCard`).
- *Keep talking*, *Give advice*, *Pause here* (`components/ReplyControls.tsx`),
  then a grey *Save summary* at the end of the row; after *Pause here* it is
  offered up front instead (`components/JournalSummaryCard.tsx`).
- 👍 / 👎 with optional reasons (`components/FeedbackControls.tsx`,
  `lib/feedback.ts`).

Tests: `tests/unit/mood.test.ts`, `tests/unit/moodGreeting.test.ts`,
`tests/unit/groups.test.ts`, `tests/unit/feedback.test.ts`.

**Games.** `components/GamePanel.tsx` draws every view type the backend
sends, with pause, resume and end, and offers a game's difficulty `levels`
as one button each. In Word Unscramble each letter typed fades its tile;
colour, shape and arrow patterns in What Comes Next? are shown as pictures
with their words. An unfinished game can be resumed after a reload
(`lib/activeGame.ts`). Tests: `tests/unit/letterTiles.test.ts`,
`tests/unit/boardColumns.test.ts`.

**Voice.** A push-to-talk microphone in the message box
(`components/VoiceInput.tsx`, `hooks/useVoiceRecorder.ts`) sends the
recording to `/speech/transcribe`; the transcript is always shown, and
confirmed first when the backend's `requires_confirmation` says so.
Recordings under 1 second, or with no sound at speaking level
(`lib/voiceLevel.ts`), are not sent, nor is a transcript with no words, so
silence never becomes a made-up message. The microphone is hidden when voice
input is off in *Text and voice*, and needs HTTPS or localhost. Spoken
replies (`lib/speech.ts`, `hooks/useSpeech.ts`) read each new reply aloud
with the browser's voices and add *Listen* / *Stop* to every reply. Tests:
`tests/unit/voiceLevel.test.ts`, `tests/unit/voiceRecorder.test.ts`,
`tests/unit/speech.test.ts`.

**Setup and settings.** `/setup` collects the picture, the persona answers
and the profile questions (`/avatars/catalog`, `/persona/schema`,
`/user-profile/schema`). Afterwards they are changed on *About you* (the
profile, saved to the backend's `user_profiles` table) and *Your assistant*
(the persona). Text size, contrast, voice messages and spoken replies are on
*Text and voice*, applied by `hooks/useAccessibility.ts`.

**Welcome and sign-in.** `/setup` opens for a guest with a Welcome screen:
sign in with a username and password (`components/PasswordAuth.tsx`,
always offered), *Create an account*, or *Start without an account*, asked
once per browser; a returning user gets their data back. *Sign in with
Google* is added when the backend has `OIDC_ISSUER`, `OIDC_CLIENT_ID`,
`OIDC_CLIENT_SECRET` and `OIDC_REDIRECT_URI` set (`canSignIn` in
`lib/signIn.ts`). Sign-in is also on Account. Guests see what moves to the
account before starting. The provider opens in the same
tab; its callback (`app/auth/oidc/callback/route.ts`) returns to `/signin`,
which sends the tab back to where the sign-in started, and that page polls
`app/api/auth/login/poll/[flowId]`, which merges the guest data and swaps the
HttpOnly cookie, so the account token never reaches the browser. The flow
(start, poll, resume after a reload) is shared by Welcome and Account
(`lib/signIn.ts`, `hooks/useSignInFlow.ts`, which waits for setup's data
before polling). Signing out starts a new guest session and clears what the
browser kept for that person (drafts, unfinished games, last-opened
conversation, today's mood greeting, the Welcome choice; `lib/signOut.ts`);
*Switch account* returns to Welcome and opens the provider's account picker.
Going back from Google's page with the browser's Back button ends the
sign-in as cancelled, so the button is ready again
(`hooks/usePageRestore.ts` for a page shown from the back/forward cache,
and a check for a Back navigation in `useSignInFlow`).
Tests: `tests/unit/signIn.test.ts`, `tests/unit/signOut.test.ts`.

**Reminders on the phone.** *Notifications on this device* on the Reminders
page uses Web Push (`hooks/useReminderPush.ts`, `lib/push.ts`,
`public/sw.js`). Tests: `tests/unit/push.test.ts`.

**Problem reports.** *Send feedback* sends a problem or suggestion with up to
3 pictures (picked or pasted, redrawn without metadata by `lib/images.ts`)
and lists what the user has sent (`lib/feedback.ts`). *Report a problem*
(`components/ReportProblem.tsx`) sits beside the errors people cannot fix
themselves (a page that would not load, a change that was not saved): it
opens the form at *Something went wrong* with that part of the app chosen
(`?kind=problem&area=…`, `reportProblemHref` / `feedbackChoicesFrom`). Tests:
`tests/unit/feedback.test.ts`, `tests/unit/images.test.ts`.

## Not built yet

- **Activity cards** and the **typed memory commands** ("What do you
  remember about me?", which the removed Chainlit interface had): the
  backend already returns what activity cards need (`metadata.activity`).
- **End-to-end tests (Playwright + axe).** `package.json` already has
  `npm run e2e` and the dependencies, but there is no Playwright config or
  test folder yet, so it does not run.

The original build plan (`Interface Reconstruction v2.md`) is in `../plans/`,
outside this repository.
