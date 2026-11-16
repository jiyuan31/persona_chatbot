#!/usr/bin/env bash
# Deploy a commit to the server, from your own PC (Git Bash on Windows).
#
#   deploy/update.sh              deploy the current commit (HEAD)
#   deploy/update.sh <ref>        deploy a branch, tag or commit
#   deploy/update.sh --rollback   go back to the previous release
#   deploy/update.sh --list       show the releases kept on the server
#
# Only committed code is deployed: uncommitted edits are left out. The server
# keeps its own .env files; this never copies settings or the database.
# What runs there is deploy/remote_update.sh: build, back up the database,
# migrate, load the health source and Support group files, switch, check that
# the app answers, and go back if it does not.
# Set DEPLOY_HOST to use another server (default mercy.cse.lehigh.edu).
set -euo pipefail

HOST="${DEPLOY_HOST:-mercy.cse.lehigh.edu}"
REMOTE='$HOME/persona_chatbot'
cd "$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"

case "${1:-}" in
  --rollback) exec ssh "$HOST" "bash $REMOTE/app/deploy/remote_update.sh rollback" ;;
  --list) exec ssh "$HOST" "bash $REMOTE/app/deploy/remote_update.sh list" ;;
  -h | --help) sed -n '2,13p' "$0"; exit 0 ;;
esac

REF="${1:-HEAD}"
COMMIT="$(git rev-parse --short=7 "$REF^{commit}")"
if [ "$REF" = HEAD ] && [ -n "$(git status --porcelain --untracked-files=no)" ]; then
  echo "Note: you have uncommitted changes; they are not part of this deploy."
fi
NAME="$(date +%Y%m%d-%H%M%S)-$COMMIT"

echo "Deploying $COMMIT ($(git log -1 --format=%s "$COMMIT")) to $HOST as release $NAME"

# core.autocrlf=false: otherwise Git for Windows writes CRLF line endings into
# the archive, and the shell scripts in it fail on Linux. The committed .venv
# (a Windows virtualenv) is useless on the server, so it is left out.
git -c core.autocrlf=false archive --format=tar "$COMMIT" -- . ':(exclude).venv' |
  ssh "$HOST" "umask 077; mkdir -p $REMOTE/releases/$NAME && tar -x -C $REMOTE/releases/$NAME"

ssh "$HOST" "bash $REMOTE/releases/$NAME/deploy/remote_update.sh install $NAME $COMMIT"
