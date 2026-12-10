# PersonaBot on Render (free), with the database on Neon (free)

A public link anyone can open, with no Lehigh VPN: the website and the API run
on Render, and the database on Neon. `render.yaml` (in the repository root)
describes both Render services, so Render sets them up from it.

**Free-plan limits, worth knowing before a demo**

- Both Render services **sleep after 15 minutes** without visitors. The first
  visit after that waits about a minute (website, then API). Open the site
  yourself a few minutes before you send the link or start a demo.
- Reminders and push notifications do not fire while the API sleeps.
- Google sign-in is not set up here. People sign up with a username and
  password, or use **Start without an account**.
- Neon's free plan holds 1 GB per project, plenty for a demo with photos.

## 1. Commit and push

Render deploys what is on GitHub (`jiyuan31/persona_chatbot`, branch `main`),
so commit and push everything first, including `render.yaml`.

## 2. Neon: the database (about 3 minutes)

1. Go to <https://neon.com> and sign up (signing in with GitHub is quickest).
2. Create a project, for example **personabot**. Region: **AWS US East
   (N. Virginia)**, the same area as the Render services, so replies are not
   slowed by a long trip to the database.
3. On the project dashboard, press **Connect**, turn **Connection pooling off**
   and copy the connection string. It looks like
   `postgresql://neondb_owner:...@ep-...us-east-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require`.
   Paste it as it is: the app converts it for its driver.

Render's build sets up the database itself (`python -m backend.database.bootstrap`):
in a new, empty database it creates every table from the app's current
definitions and marks it as up to date, since replaying all the migrations
from the first one fails on an empty database. Later deploys run the
migrations as usual.

For your own PC, `.env` points at a separate **dev** branch of the same Neon
project (`neon checkout dev`), so local testing never touches what the demo
users see. Render gets the **production** branch's connection string: in the
Neon console, **Connect**, branch **production**.

## 3. Render: the website and the API (about 10 minutes, mostly waiting)

1. Go to <https://render.com> and sign up with GitHub. Allow Render to see the
   `persona_chatbot` repository.
2. **New** > **Blueprint**, choose `jiyuan31/persona_chatbot`, branch `main`.
   Render reads `render.yaml` and lists two services: **personabot-api** and
   **personabot**.
3. Fill in the values it asks for:
   - `DATABASE_URL`: the Neon connection string from step 2, for the
     **production** branch (not the dev one in your `.env`).
   - `GEMINI_API_KEY`: the same key as in your `.env`.
   - `GEMINI_API_KEYS`: the extra keys from your `.env`, or leave it empty.
   - `BACKEND_URL`: `https://personabot-api.onrender.com`
4. Press **Apply**. Both services build. The API's build also sets up the
   database and loads the health sources and Support groups.
5. When both say **Live**, open the **personabot-api** page and check its
   address at the top. If it is not exactly `https://personabot-api.onrender.com`
   (Render adds letters when a name is taken), copy it, open **personabot** >
   **Environment**, set `BACKEND_URL` to it, and save (the website restarts).

The link to send is the address at the top of the **personabot** service's
page. Copy it from there: Render addresses are first come, first served, and
`https://personabot.onrender.com` already belongs to someone else's app (a
"Persona Bot" access-code page), so yours has extra letters in it. The API
did get `https://personabot-api.onrender.com`.

## 4. Check it

1. Open the website's address. Wait up to a minute if it is asleep.
2. Create an account (or **Start without an account**), pick an assistant and
   send a message. A reply means the website, the API, the database and
   Gemini all work.
3. On a phone with Wi-Fi off, open the same link: it should work with no VPN.

## Updating

Every push to `main` makes Render rebuild and redeploy both services
(migrations included). In Render you can also press **Manual Deploy**, or go
back with **Rollback** on a service's page.

## If something goes wrong

- **The website shows an error or a 502:** the API may still be waking up;
  wait a minute and reload. Otherwise check `BACKEND_URL` (step 3.5).
- **The API's build fails at `backend.database.bootstrap`:** `DATABASE_URL` is
  wrong or Neon is asleep for a moment; check the address and press **Manual Deploy**.
- **Replies say the assistant is unavailable:** check `GEMINI_API_KEY`.
- Each service's **Logs** tab on Render shows what happened.
