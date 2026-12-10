"""Usernames and passwords: the rules, and scrypt hashing (standard library only).

A hash is stored as "scrypt$n$r$p$salt$key" (salt and key base64), so the
cost can be raised later without breaking passwords saved before.
"""

import asyncio
import base64
import hashlib
import hmac
import re
import secrets

USERNAME_MIN = 3
USERNAME_MAX = 30
PASSWORD_MIN = 8
PASSWORD_MAX = 128

# About 16 MiB and a few dozen milliseconds per hash.
_N, _R, _P = 2**14, 8, 1
_KEY_BYTES = 32
_SALT_BYTES = 16

# Letters (any language), digits, spaces, dots, dashes and underscores,
# starting with a letter or digit.
_USERNAME = re.compile(r"^[^\W_][\w .\-]*$")


def normalize_username(raw: str) -> str:
    """As shown: spaces around it removed, runs of spaces made one."""
    return " ".join(raw.split())


def username_key(username: str) -> str:
    """For finding the account: "Mary" and "mary" are the same."""
    return normalize_username(username).casefold()


def username_problem(username: str) -> str | None:
    if len(username) < USERNAME_MIN:
        return f"Please use at least {USERNAME_MIN} letters or numbers."
    if len(username) > USERNAME_MAX:
        return f"Please use at most {USERNAME_MAX} characters."
    if not _USERNAME.match(username):
        return "Please use only letters, numbers, spaces, dots, dashes and underscores, starting with a letter or number."
    return None


def password_problem(password: str) -> str | None:
    if len(password) < PASSWORD_MIN:
        return f"Please use at least {PASSWORD_MIN} characters."
    if len(password) > PASSWORD_MAX:
        return f"Please use at most {PASSWORD_MAX} characters."
    return None


def _derive(password: str, salt: bytes, n: int, r: int, p: int, length: int) -> bytes:
    return hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=n,
        r=r,
        p=p,
        dklen=length,
        maxmem=64 * 1024 * 1024,
    )


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def hash_password_sync(password: str) -> str:
    salt = secrets.token_bytes(_SALT_BYTES)
    key = _derive(password, salt, _N, _R, _P, _KEY_BYTES)
    return f"scrypt${_N}${_R}${_P}${_b64(salt)}${_b64(key)}"


def verify_password_sync(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt, key = stored.split("$")
        if scheme != "scrypt":
            return False
        expected = base64.b64decode(key)
        actual = _derive(password, base64.b64decode(salt), int(n), int(r), int(p), len(expected))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


# Checked when the username is unknown, so a wrong username takes as long
# as a wrong password and does not reveal which usernames exist.
_DUMMY_HASH = hash_password_sync(secrets.token_urlsafe(16))


async def hash_password(password: str) -> str:
    # scrypt blocks: keep it off the event loop.
    return await asyncio.to_thread(hash_password_sync, password)


async def verify_password(password: str, stored: str | None) -> bool:
    if stored is None:
        await asyncio.to_thread(verify_password_sync, password, _DUMMY_HASH)
        return False
    return await asyncio.to_thread(verify_password_sync, password, stored)
