"""A new, empty database is created from the current table definitions and
marked as up to date (backend/database/bootstrap.py); replaying every
migration from the first fails on an empty database."""

import os
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run_bootstrap(database: Path) -> str:
    env = {**os.environ, "DATABASE_URL": f"sqlite+aiosqlite:///{database.as_posix()}"}
    done = subprocess.run(
        [sys.executable, "-m", "backend.database.bootstrap"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert done.returncode == 0, done.stderr[-2000:]
    return done.stdout


def head_revision() -> str:
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    return ScriptDirectory.from_config(config).get_current_head()


def test_a_new_database_is_created_and_marked_up_to_date(tmp_path):
    database = tmp_path / "fresh.db"
    assert "New database" in run_bootstrap(database)
    with sqlite3.connect(database) as connection:
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        version = connection.execute("SELECT version_num FROM alembic_version").fetchone()[0]
    assert {"users", "conversations", "messages", "safety_events", "game_sessions", "reminders", "user_photos"} <= tables
    assert version == head_revision()

    # Run again (every deploy does): an existing database is only upgraded.
    assert "Existing database" in run_bootstrap(database)
