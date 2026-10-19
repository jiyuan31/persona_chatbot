import base64
import hashlib
import hmac
import os
import secrets

from cryptography.fernet import Fernet


class AuthenticationConfigurationError(RuntimeError):
    """Raised when required authentication secrets are not configured."""


def _pepper() -> bytes:
    value = os.getenv("SESSION_TOKEN_PEPPER", "")
    pepper = value.encode("utf-8")
    if len(pepper) < 32:
        raise AuthenticationConfigurationError(
            "SESSION_TOKEN_PEPPER must contain at least 32 bytes."
        )
    return pepper


def create_raw_session_token() -> str:
    return secrets.token_urlsafe(48)


def hash_session_token(raw_token: str) -> str:
    return hmac.new(
        _pepper(),
        raw_token.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def create_flow_secret() -> str:
    return secrets.token_urlsafe(32)


def hash_flow_secret(raw_secret: str) -> str:
    return hmac.new(
        _pepper(),
        raw_secret.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def encrypt_flow_secret(value: str) -> str:
    key = base64.urlsafe_b64encode(
        hashlib.sha256(_pepper() + b"oidc-pkce").digest()
    )
    return Fernet(key).encrypt(value.encode("utf-8")).decode("ascii")


def decrypt_flow_secret(value: str) -> str:
    key = base64.urlsafe_b64encode(
        hashlib.sha256(_pepper() + b"oidc-pkce").digest()
    )
    return Fernet(key).decrypt(value.encode("ascii")).decode("utf-8")
