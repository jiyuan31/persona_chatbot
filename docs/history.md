# History and design notes

How parts of the app used to work, why they changed, and measurements
behind some decisions. The [README](../README.md) describes the app as it
is now; this file is for anyone who meets an old migration, old data or an
old API path and wants to know why.

## Conversations

**Titles.** Titles used to be the first message, cut to 60 characters.
Migration `20261027_15` clears those automatic titles (a title that still
matches the conversation's first message) and keeps titles the user typed.
After that, untitled conversations were labelled with what the user chose
to do and the day, such as "Talk freely · 30 October", but several of these
were hard to tell apart, so conversations are now titled with a short topic
from the turn analysis.

**Archiving.** The interface no longer offers archiving: for older users
and caregivers a conversation that left the list looked lost, and
"Archive" beside "Delete" was one more choice to understand. Migration
`20261029_19` makes conversations archived before active again; the API
still accepts `status: "archived"`, so it can come back without a schema
change.

**Deleting.** Deletion used to only mark a saved conversation as
`deleted`. Migration `20261027_16` removes the conversations that were
marked that way, using the same rules as deleting now.

**Saved summaries.** The page was first called Journal. Because it now holds
more than reflections, the interface calls it *Saved summaries*, and the
old API paths `/users/me/journal` and `/journal-summary` are gone (now
`/users/me/summaries` and `/conversations/{id}/summary`). The code and the
`journal_entries` table keep the name "journal".

## Memory

**What is worth remembering.** When the extractor prompt was changed to
propose only facts that would change a reply in a future, different
conversation, it was tested on 16 messages with the live model: the old
prompt matched the expected result 12 times and the new one 16 times (three
runs).

## Caregiver mode

The question "Who are you looking for support for?" used to offer "Myself",
"Someone I care for" and "Both". The last two behaved alike everywhere, and
caregivers get support for themselves too, so they were merged into "Me and
someone I care for" (`caregiver`). Migration `20261117_29` turned saved
`both` answers into `caregiver`, and an old `both` still reads as
`caregiver` (`RETIRED_CHOICES` in `backend/user_profile/definition.py`).

## Reply feedback

`answered_by`, `prompt_version` and `reply_settings` have been recorded on
each reply a model wrote since 2026-11-04. Ratings from before then show
these as `unrecorded` in the feedback report.

## Sign-in

Sign-in used to open the provider in a second tab, with a link if pop-ups
were blocked. It now uses the same tab and returns through `/signin` to the
page the sign-in started from.
