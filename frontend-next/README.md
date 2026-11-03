# frontend-next — two-column interface

Next.js (App Router) front end for the existing FastAPI backend. Chainlit keeps
working side by side until this app reaches parity.

## Run

```powershell
# backend (note the proxy flags: per-user rate limits depend on them)
alembic upgrade head
uvicorn backend.main:app --reload --proxy-headers --forwarded-allow-ips="127.0.0.1"

# this app (first-time setup now runs here at /setup; Chainlit is optional)
cd frontend-next
copy .env.local.example .env.local
npm install
npm run dev        # http://localhost:3000
npm test           # unit tests
```

## Status against `Interface Reconstruction v2.md`

(The plan is in `../plans/`, outside this repository.)

| Phase | State |
|---|---|
| 4 Scaffold, BFF proxy, session | Done (`app/api/*`, `lib/server/*`, `lib/api.ts`) |
| 5 Two-column chat core | Done (routes, race-safe send, drafts, live announcer, load earlier) |
| 6 Rename / delete (archiving removed, see the main README) | Done (`ConversationSidebar`, `ConversationMenu`) |
| Session types and journaling | Done: the new-conversation screen asks *What would you like to do?* (`components/SessionStart.tsx`), then saved or private (private is recommended for *Reflect on my day*). Journaling sessions show "A space to reflect, not therapy" in the mode banner. Every session offers *Save summary* (`components/JournalSummaryCard.tsx`): an editable private summary with *Save summary*, *Save whole entry* or *Don't save*. Saved entries are on `/chat/summaries` (*Saved summaries*; `/chat/journal` redirects there). See "Session types and reflective journaling" in the backend README. |
| Identifying-information check | Done: before a message is sent, `lib/disclosure.ts` looks for full names, phone numbers, emails, street addresses, government/insurance IDs, medical record numbers and detailed health information about another person. If it finds any, `components/DisclosureCheck.tsx` offers *Review and edit* (a suggested redacted version the user can edit), *Send as written* or *Cancel*. It runs in the browser, so removed details never reach the server; typed and voice messages are both checked. Rule-based and deliberately conservative: “my mother” or “my husband has diabetes” never trigger it, and it will miss some identifiers (e.g. a full name whose first name is not in `lib/commonFirstNames.ts` and has no context such as “named …”). Tests: `tests/unit/disclosure.test.ts`. |
| Private sessions | Done: the new-conversation screen asks *Save this conversation* or *Private session* (`components/PrivacyMode.tsx`). The mode banner is always visible and lists exactly what is kept. Leaving or ending a private session deletes it (`hooks/usePrivateSession.ts`). See "Private sessions" in the backend README. |
| 7 Setup wizard and settings | **Done.** `/setup` collects the picture, the persona answers and the user-profile questions (`/avatars/catalog`, `/persona/schema`, `/user-profile/schema`). Afterwards they can be changed on *About you* (`app/chat/profile`, the profile, saved to the backend's `user_profiles` table) and *Assistant settings* (`app/chat/settings`, the persona). Text size, contrast, voice messages and spoken replies are changed on *Text and voice* (`app/chat/accessibility`) and applied by `hooks/useAccessibility.ts`; spoken replies (`lib/speech.ts`, `hooks/useSpeech.ts`) read each new reply aloud with the browser's voices and add a Listen / Stop button to every reply. Tests: `tests/unit/speech.test.ts`. |
| 8 Activity/memory cards, safety banner, games, voice, typed commands, sign-in | **Memory done:** "Remember this?" cards after replies (`components/MemoryOffers.tsx`) and `/chat/memories` (view, change, forget, delete all, on/off). **Games done:** a Games page (`app/chat/games`, sidebar link and start-screen option; these games belong to no conversation) plus "Play a game" under each reply for a break inside a chat (`components/GamePanel.tsx`) renders every backend view type, with pause/resume/end, and offers a game's difficulty `levels` (Picture Matching: Easy/Medium/Hard) as one button each. Games: Friendly Quiz, Picture Matching, Odd One Out (`backend/games/plugins/odd_one_out`), Word Unscramble (`backend/games/plugins/word_unscramble`, typed answers with hints; attempts at the word need only the rule-based safety check), Everyday Maths (`backend/games/plugins/everyday_maths`, Gentle / A bit harder levels), Memory Lane (`backend/games/plugins/memory_lane`, unscored reminiscence prompts; answers get the full safety check and are never stored); and an unfinished game can be resumed after a reload (`lib/activeGame.ts`). Typing "play a game" or "resume game" works too. **Voice done:** push-to-talk mic in the composer (`components/VoiceInput.tsx`, `hooks/useVoiceRecorder.ts`) → `/speech/transcribe` → transcript always shown, confirmed when the backend's `requires_confirmation` says so; hidden when voice input is off in accessibility settings. Needs HTTPS or localhost for microphone access. **Sign-in done:** optional, on `/chat/account` (sidebar → Account). Guests see what moves before starting; the provider opens in a new tab (with a link if pop-ups are blocked) and the page polls `app/api/auth/login/poll/[flowId]`, which merges the guest data and swaps the HttpOnly cookie, so the account token never reaches the browser. A sign-in in progress survives leaving the page. Signed-in users can sign out (a new guest session starts). Hidden unless the backend has `OIDC_ISSUER`, `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET` and `OIDC_REDIRECT_URI` set. Activity cards and the memory typed commands are **not built**; the backend already returns what they need (`metadata.activity`). |
| Find a group | Done: *Find a group* in the sidebar (`app/chat/groups/page.tsx`) lists reviewed real groups for the user's country, each with tags (In person, By phone, Online meetings, For caregivers, and cost; message boards are untagged because their section says so); one *Show* list filters by section (*Groups and phone lines*, *Message boards*) or by tag. Member-run forums are in their own section with one safety note above them, a *Call* link and the group's website, and a "Staying safe" note about money requests. A reply can carry a *Find a group* card (`components/GroupOffer.tsx`) when the user sounds lonely or asks about groups; *Not now* hides it on this device (`lib/groups.ts`). See "Find a group" in the backend README. Tests: `tests/unit/groups.test.ts`. |
| Reminders | Done: *Reminders* in the sidebar (`app/chat/reminders`) lists reminders and the daily check-in; due reminders show as a card (`components/DueReminders.tsx`), a reply can carry *Set this reminder?* (`components/ReminderProposalCard.tsx`), and *Notifications on this device* uses Web Push (`hooks/useReminderPush.ts`, `lib/push.ts`, `public/sw.js`). See "Reminders" in the backend README. Tests: `tests/unit/push.test.ts`. |
| Reply feedback | Done: 👍 / 👎 with optional reasons under each saved reply (`components/FeedbackControls.tsx`, `lib/feedback.ts`). See "Reply feedback" in the backend README. Tests: `tests/unit/feedback.test.ts`. |
| 9 Playwright + axe tests | Not written. Vitest unit tests exist in `tests/unit`. `package.json` already has `npm run e2e` and the Playwright/axe dependencies, but there is no Playwright config or test folder yet, so it does not run. |
| 10 Cutover | Not started. |
