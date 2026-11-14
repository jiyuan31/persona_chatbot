# HTTPS for the app on mercy.cse.lehigh.edu

The app runs on mercy as two user services under `jiwa25` (no root):

- the website (Next.js), on **127.0.0.1:3002**;
- the API (FastAPI), on 127.0.0.1:18010. The website forwards to it.

Both listen on 127.0.0.1 only, so neither can be reached from outside mercy. CSE IT runs an
HTTPS proxy on port **8010** that forwards to 127.0.0.1:3002. The public address is:

    https://personabot.cse.lehigh.edu:8010

Use that name, not mercy.cse.lehigh.edu:8010. The old name still reaches the app, but its
certificate doesn't match, so browsers show a warning. The certificate is Let's Encrypt and is
renewed by CSE IT; the first one runs until 10 February 2027.

The proxy is set up for streaming on `/api/chat/stream`, and its 120-second timeout applies to
the whole site. It passes the client's IP through. A client can't fake that IP: a forged
`X-Forwarded-For` is ignored.

HTTPS is what makes Google sign-in, the microphone and push reminders work: browsers allow
those only on secure pages.

The port is set in two places:
- `~/.config/systemd/user/persona-frontend.service` (`-p 3002 -H 127.0.0.1`);
- `FRONTEND_CHECK` in `deploy/remote_update.sh`, which checks that the site answers after an
  update.

---

## Part 1: what the proxy needs (for CSE IT)

The proxy forwards to `http://127.0.0.1:3002/`. If it runs on a machine other than mercy, the
website has to listen on mercy's address instead; change `-H 127.0.0.1` in the service file.

If the proxy is Apache, this is the part of its config that matters:

```apache
<VirtualHost *:8010>
    ServerName personabot.cse.lehigh.edu
    SSLEngine on
    # SSLCertificateFile / SSLCertificateKeyFile: the personabot certificate

    ProxyRequests     Off
    ProxyPreserveHost On
    RequestHeader set X-Forwarded-Proto "https"

    # Chat replies are streamed word by word (Server-Sent Events). Pass each piece
    # on as it arrives instead of buffering or compressing the response.
    ProxyPass        /api/chat/stream http://127.0.0.1:3002/api/chat/stream flushpackets=on timeout=180
    ProxyPassReverse /api/chat/stream http://127.0.0.1:3002/api/chat/stream
    SetEnvIf Request_URI "^/api/chat/stream" no-gzip dont-vary

    # Everything else. A reply that isn't streamed can take up to about 90 seconds.
    ProxyPass        / http://127.0.0.1:3002/ timeout=180
    ProxyPassReverse / http://127.0.0.1:3002/
</VirtualHost>
```

What the app needs from the proxy:

- **Streaming.** No buffering or compression on `/api/chat/stream`. Otherwise a reply appears
  all at once at the end instead of word by word. The `/api/chat/stream` lines have to come
  before the `/` lines, because Apache uses the first `ProxyPass` that matches.
- **Timeouts.** At least 120 seconds.
- **Uploads.** Up to 10 MB, for voice clips.
- **Client IP.** An `X-Forwarded-For` header with the client's address. `mod_proxy_http` adds
  it on its own. The app limits requests per client.
- **No WebSockets.** The app doesn't use them.

### Checking it

```bash
curl -sI https://personabot.cse.lehigh.edu:8010/ | head -1
```

That should print a `200` or a `307` redirect. In the browser, a reply should appear word by
word.

---

## Part 2: once the proxy is up (for us)

Already done when the app moved to port 3002:

- The website listens on 127.0.0.1 only.
- `SESSION_COOKIE_SECURE=true` is set in `frontend-next/.env.local`.

Still to do. The settings files are in the live app folder; `deploy/update.sh` copies them into
every new release.

1. **Google sign-in.**
   - In Google Cloud Console, under APIs & Services → Credentials, add
     `https://personabot.cse.lehigh.edu:8010/auth/oidc/callback` as an authorized redirect URI on
     the OAuth client.
   - In `~/persona_chatbot/app/.env`, add:

     ```
     OIDC_ISSUER=https://accounts.google.com
     OIDC_CLIENT_ID=...
     OIDC_CLIENT_SECRET=...
     OIDC_REDIRECT_URI=https://personabot.cse.lehigh.edu:8010/auth/oidc/callback
     ```

   - While the consent screen is in "Testing", only the Google accounts listed as test users
     can sign in.
2. **Push reminders.** Run this from `~/persona_chatbot/app`:

   ```bash
   ~/persona_chatbot/venv/bin/python -m scripts.generate_vapid_keys
   ```

   Then add the lines it prints to `.env`, together with
   `VAPID_SUBJECT=https://personabot.cse.lehigh.edu`. Keep the private key secret, and don't
   change the keys later: changing them turns off every device's notifications.

   Leave the port number out of `VAPID_SUBJECT`. The push library (py_vapid) accepts only a
   `mailto:` address or an `https://` address without a port, and raises an error on anything
   else. Until that error is handled, it stops the reminder loop: no reminders fire for anyone
   until the backend restarts. On 12–14 Nov 2026 this happened with
   `https://personabot.cse.lehigh.edu:8010`.
3. **Restart both services:**

   ```bash
   systemctl --user restart persona-backend persona-frontend
   ```

4. **Check.** Open the https address and confirm that:
   - the padlock shows;
   - "Sign in with Google" works;
   - the microphone button asks for permission;
   - turning notifications on works.

The microphone needs no settings: browsers allow it on an HTTPS page.
