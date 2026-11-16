#!/usr/bin/env bash
# Runs on the server; deploy/update.sh calls it. Do not run it on your own PC.
#
#   remote_update.sh install <release> <commit>   finish an unpacked release and switch to it
#   remote_update.sh rollback                     switch back to the previous release
#   remote_update.sh list                         show the releases kept on the server
#
# Layout under ~/persona_chatbot:
#   releases/<date>-<commit>/   one folder per deployed commit, built in place
#   app -> releases/...         link to the live release (the services run from here)
#   venv/ data/ logs/ backups/  shared by every release
#
# A Next.js build records its own folder path, so a release is built where it
# stays and the "app" link is switched to it. The previous release is kept
# built, which makes a rollback a link switch and a restart.
set -Eeuo pipefail
umask 077

ROOT="$HOME/persona_chatbot"
RELEASES="$ROOT/releases"
APP="$ROOT/app"
VENV="$ROOT/venv"
KEEP=3
BACKEND_CHECK="http://127.0.0.1:18010/health/database"
FRONTEND_CHECK="http://127.0.0.1:3002/"
export PATH="$HOME/.local/bin:/usr/bin:/bin:$PATH"

exec 9>"$ROOT/.update.lock"
flock -n 9 || { echo "Another update is already running." >&2; exit 1; }

say() { printf '\n== %s\n' "$*"; }

wait_for() { # url, seconds
  local i
  for ((i = 0; i < $2; i++)); do
    curl -fsS -o /dev/null --max-time 5 "$1" 2>/dev/null && return 0
    sleep 1
  done
  return 1
}

restart_and_check() {
  systemctl --user restart persona-backend persona-frontend
  wait_for "$BACKEND_CHECK" 60 && wait_for "$FRONTEND_CHECK" 90
}

point_app_at() { # switches the link in one step
  ln -sfn "$1" "$APP.tmp"
  mv -Tf "$APP.tmp" "$APP"
}

live_release() { [ -L "$APP" ] && readlink -f "$APP" || true; }

database_file() { # the SQLite file named in .env, or nothing for another database
  sed -n 's#^DATABASE_URL=sqlite+aiosqlite:///##p' "$1/.env" | tr -d '\r' | tail -n 1
}

backup_database() { # release folder, backup name
  local db
  db="$(database_file "$1")"
  if [ -z "$db" ] || [ ! -f "$db" ]; then
    echo "No SQLite file found in .env; skipping the backup."
    return 0
  fi
  "$VENV/bin/python" -c "import sqlite3,sys; s=sqlite3.connect(sys.argv[1]); d=sqlite3.connect(sys.argv[2]); s.backup(d); d.close()" \
    "$db" "$ROOT/backups/$2.db"
  echo "Database copied to backups/$2.db"
  # Keep the five newest pre-update copies (backup.sh keeps the daily ones).
  ls -1t "$ROOT"/backups/pre-update-*.db 2>/dev/null | tail -n +6 | xargs -r rm -f
}

prune_releases() {
  local live
  live="$(live_release)"
  ls -1d "$RELEASES"/*/ 2>/dev/null | sed 's#/$##' | sort -r | tail -n +$((KEEP + 1)) |
    while read -r old; do
      [ "$old" = "$live" ] || { rm -rf "$old"; echo "Removed old release $(basename "$old")"; }
    done
  # The folder the app ran from before releases existed; not needed once two releases are kept.
  if [ -d "$ROOT/app.original" ] && [ "$(ls -1d "$RELEASES"/*/ 2>/dev/null | wc -l)" -ge 2 ]; then
    rm -rf "$ROOT/app.original"
    echo "Removed app.original"
  fi
}

install() {
  local name=$1 commit=$2
  local rel="$RELEASES/$name"
  [ -d "$rel" ] || { echo "Release $name was not unpacked." >&2; exit 1; }
  [ -e "$APP/.env" ] || { echo "No $APP/.env to copy settings from." >&2; exit 1; }

  say "Settings"
  cp -p "$APP/.env" "$rel/.env"
  cp -p "$APP/frontend-next/.env.local" "$rel/frontend-next/.env.local"
  echo "$commit" > "$rel/DEPLOYED_COMMIT"
  echo "Copied .env and frontend-next/.env.local from the live app."

  # Anything that fails before the switch leaves the live app untouched.
  trap 'echo; echo "Update failed before the switch; the live app was not changed." >&2; rm -rf "$rel"' ERR

  say "Python packages"
  uv pip install --quiet --python "$VENV/bin/python" -r "$rel/requirements.txt"
  echo "Up to date."

  say "Frontend build (the live app keeps running)"
  (cd "$rel/frontend-next" && npm ci --no-audit --no-fund --loglevel=error && npm run build) > "$ROOT/logs/last-build.log" 2>&1 ||
    { tail -n 40 "$ROOT/logs/last-build.log" >&2; false; }
  echo "Built. Full output: logs/last-build.log"

  say "Database backup"
  backup_database "$rel" "pre-update-$name"

  say "Migrations"
  local current head migrated=no
  current="$(cd "$rel" && "$VENV/bin/alembic" current 2>/dev/null | awk 'NR==1{print $1}')"
  head="$(cd "$rel" && "$VENV/bin/alembic" heads 2>/dev/null | awk 'NR==1{print $1}')"
  trap - ERR
  if [ "$current" = "$head" ]; then
    echo "Database already at $head; nothing to run."
  else
    echo "Database at ${current:-unknown}; upgrading to $head (backend stopped meanwhile)."
    systemctl --user stop persona-backend
    if ! (cd "$rel" && "$VENV/bin/alembic" upgrade head); then
      echo "Migration failed. Starting the previous app again." >&2
      systemctl --user start persona-backend
      echo "If the database is damaged, restore it from backups/pre-update-$name.db" >&2
      rm -rf "$rel"
      exit 1
    fi
    migrated=yes
  fi

  # Approved health sources and the Support page's groups are read from the
  # database, not the files: without this, a new or edited file went live
  # only when someone remembered to load it by hand (on 15 Nov 2026 the server
  # lacked two approved nutrition sources and showed a group in the wrong
  # section). Re-running updates both by external_id; it works offline. A
  # failure only leaves the previous details in place, so it warns instead of
  # stopping the update.
  say "Health sources"
  if (cd "$rel" && "$VENV/bin/python" -m backend.knowledge.ingestion resources); then
    echo "Loaded."
  else
    echo "Warning: the health source files were not loaded; answers keep the previous sources." >&2
    echo "Load them by hand: cd ~/persona_chatbot/app && ~/persona_chatbot/venv/bin/python -m backend.knowledge.ingestion resources" >&2
  fi
  say "Support groups"
  if ! (cd "$rel" && "$VENV/bin/python" -m backend.community.ingestion resources/groups); then
    echo "Warning: the group files were not loaded; the Support page keeps the previous details." >&2
    echo "Load them by hand: cd ~/persona_chatbot/app && ~/persona_chatbot/venv/bin/python -m backend.community.ingestion resources/groups" >&2
  fi

  say "Switch and restart"
  local previous first=no
  previous="$(live_release)"
  if [ -z "$previous" ]; then
    # First update: "app" is still a plain folder. It cannot be moved and kept
    # working (its build records its path), so it is kept only to move back.
    first=yes
    mv "$APP" "$ROOT/app.original"
  fi
  point_app_at "$rel"
  if restart_and_check; then
    echo "Live: $commit ($name)"
    prune_releases
    return 0
  fi

  echo "The new release did not come up. Going back." >&2
  journalctl --user -u persona-backend -u persona-frontend -n 30 --no-pager >&2 || true
  if [ "$first" = yes ]; then
    rm -f "$APP"
    mv "$ROOT/app.original" "$APP"
  else
    point_app_at "$previous"
  fi
  restart_and_check && echo "The previous release is running again." >&2 ||
    echo "The previous release did not come up either; check journalctl --user -u persona-backend." >&2
  # Removed so that a later rollback can't land on it.
  rm -rf "$rel"
  echo "Removed the failed release $name." >&2
  if [ "$migrated" = yes ]; then
    echo "The database was migrated for the new release. If the old app misbehaves, stop the backend and restore backups/pre-update-$name.db." >&2
  fi
  exit 1
}

rollback() {
  local live previous
  live="$(live_release)"
  [ -n "$live" ] || { echo "No release to roll back from yet." >&2; exit 1; }
  previous="$(ls -1d "$RELEASES"/*/ | sed 's#/$##' | sort | awk -v live="$live" '$0 == live {print prev; exit} {prev = $0}')"
  [ -n "$previous" ] || { echo "No older release is kept on the server." >&2; exit 1; }
  say "Rolling back to $(basename "$previous")"
  point_app_at "$previous"
  if restart_and_check; then
    echo "Live: $(cat "$previous/DEPLOYED_COMMIT") ($(basename "$previous"))"
    echo "The database was not changed. If the newer release ran migrations, the older code may not expect them."
  else
    echo "The rolled-back release did not come up; check journalctl --user -u persona-backend." >&2
    exit 1
  fi
}

list() {
  local live rel
  live="$(live_release)"
  for rel in $(ls -1d "$RELEASES"/*/ 2>/dev/null | sed 's#/$##' | sort); do
    printf '%s %s  %s\n' "$([ "$rel" = "$live" ] && echo '*' || echo ' ')" "$(basename "$rel")" "$(cat "$rel/DEPLOYED_COMMIT" 2>/dev/null)"
  done
  [ -n "$live" ] || echo "No releases yet; the app runs from the plain app/ folder."
}

case "${1:-}" in
  install) install "${2:?release name}" "${3:?commit}" ;;
  rollback) rollback ;;
  list) list ;;
  *) echo "Usage: $0 install <release> <commit> | rollback | list" >&2; exit 2 ;;
esac
