import asyncio
import base64
import hashlib
import os
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import httpx
import jwt
from jwt import PyJWK


class OIDCConfigurationError(RuntimeError):
    """Raised when optional OIDC login is unavailable or misconfigured."""


@dataclass(frozen=True)
class OIDCSettings:
    issuer: str
    client_id: str
    client_secret: str
    redirect_uri: str
    scopes: str
    # "select_account" lists the provider's accounts every time, so a shared
    # device or a second account is not signed in silently. Blank: no prompt.
    prompt: str = "select_account"

    @classmethod
    def from_environment(cls) -> "OIDCSettings | None":
        names = (
            "OIDC_ISSUER",
            "OIDC_CLIENT_ID",
            "OIDC_CLIENT_SECRET",
            "OIDC_REDIRECT_URI",
        )
        values = {name: os.getenv(name, "").strip() for name in names}
        if not any(values.values()):
            return None
        if not all(values.values()):
            raise OIDCConfigurationError(
                "OIDC_ISSUER, OIDC_CLIENT_ID, OIDC_CLIENT_SECRET, and "
                "OIDC_REDIRECT_URI must all be configured."
            )
        settings = cls(
            issuer=values["OIDC_ISSUER"],
            client_id=values["OIDC_CLIENT_ID"],
            client_secret=values["OIDC_CLIENT_SECRET"],
            redirect_uri=values["OIDC_REDIRECT_URI"],
            scopes=os.getenv("OIDC_SCOPES", "openid profile email"),
            prompt=os.getenv("OIDC_PROMPT", "select_account").strip(),
        )
        issuer = httpx.URL(settings.issuer)
        redirect = httpx.URL(settings.redirect_uri)
        _validate_endpoint(settings.issuer)
        _validate_endpoint(settings.redirect_uri)
        if (
            issuer.query
            or issuer.fragment
            or issuer.username
            or issuer.password
            or "openid" not in settings.scopes.split()
            or redirect.path != "/auth/oidc/callback"
            or redirect.query
            or redirect.fragment
            or redirect.username
            or redirect.password
        ):
            raise OIDCConfigurationError(
                "OIDC_REDIRECT_URI must be the fixed /auth/oidc/callback URL."
            )
        return settings


_discovery_cache: tuple[str, float, dict[str, Any]] | None = None

# Google's ID tokens may name their issuer without the scheme.
GOOGLE_ISSUER = "https://accounts.google.com"


def provider_label(issuer: str) -> str | None:
    """The provider's name for the sign-in button, when it is known."""
    return "Google" if issuer == GOOGLE_ISSUER else None


def _accepted_issuers(issuer: str) -> list[str]:
    if issuer == GOOGLE_ISSUER:
        return [GOOGLE_ISSUER, "accounts.google.com"]
    return [issuer]


def _validate_endpoint(url: str) -> None:
    parsed = httpx.URL(url)
    if parsed.scheme == "https":
        return
    if parsed.scheme == "http" and parsed.host in {
        "localhost",
        "127.0.0.1",
        "::1",
    }:
        return
    raise OIDCConfigurationError(
        "OIDC endpoints must use HTTPS (HTTP is permitted only for loopback tests)."
    )


async def get_oidc_configuration(
    settings: OIDCSettings,
) -> dict[str, Any]:
    global _discovery_cache
    now = time.monotonic()
    if (
        _discovery_cache is not None
        and _discovery_cache[0] == settings.issuer
        and _discovery_cache[1] > now
    ):
        return _discovery_cache[2]

    discovery_url = (
        f"{settings.issuer.rstrip('/')}/.well-known/openid-configuration"
    )
    _validate_endpoint(discovery_url)
    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.get(discovery_url)
        response.raise_for_status()
    document = response.json()
    if document.get("issuer") != settings.issuer:
        raise OIDCConfigurationError(
            "The OIDC discovery issuer does not match OIDC_ISSUER."
        )
    required = (
        "authorization_endpoint",
        "token_endpoint",
        "jwks_uri",
    )
    if any(not isinstance(document.get(key), str) for key in required):
        raise OIDCConfigurationError(
            "The OIDC discovery document is missing required endpoints."
        )
    for key in required:
        _validate_endpoint(document[key])
    _discovery_cache = (settings.issuer, now + 300, document)
    return document


def create_authorization_url(
    *,
    settings: OIDCSettings,
    configuration: dict[str, Any],
    redirect_uri: str,
    state: str,
    nonce: str,
    code_verifier: str,
) -> str:
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(code_verifier.encode("ascii")).digest()
    ).rstrip(b"=").decode("ascii")
    parameters = {
        "client_id": settings.client_id,
        "response_type": "code",
        "redirect_uri": redirect_uri,
        "scope": settings.scopes,
        "state": state,
        "nonce": nonce,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    if settings.prompt:
        parameters["prompt"] = settings.prompt
    query = urlencode(parameters)
    separator = "&" if "?" in configuration["authorization_endpoint"] else "?"
    return f'{configuration["authorization_endpoint"]}{separator}{query}'


async def exchange_code(
    *,
    settings: OIDCSettings,
    configuration: dict[str, Any],
    code: str,
    redirect_uri: str,
    code_verifier: str,
) -> str:
    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.post(
            configuration["token_endpoint"],
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": redirect_uri,
                "code_verifier": code_verifier,
            },
            auth=(settings.client_id, settings.client_secret),
            headers={"Accept": "application/json"},
        )
        response.raise_for_status()
    token_response = response.json()
    id_token = token_response.get("id_token")
    if not isinstance(id_token, str) or not id_token:
        raise OIDCConfigurationError(
            "The OIDC token response did not include an ID token."
        )
    return id_token


async def validate_id_token(
    *,
    settings: OIDCSettings,
    configuration: dict[str, Any],
    id_token: str,
) -> dict[str, Any]:
    try:
        header = jwt.get_unverified_header(id_token)
    except jwt.PyJWTError as exc:
        raise OIDCConfigurationError("The provider ID token is malformed.") from exc

    algorithm = header.get("alg")
    key_id = header.get("kid")
    if algorithm not in {"RS256", "ES256"} or not isinstance(key_id, str):
        raise OIDCConfigurationError(
            "The provider ID token uses an unsupported signing key."
        )

    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.get(configuration["jwks_uri"])
        response.raise_for_status()
    keys = response.json().get("keys", [])
    jwk_data = next(
        (
            key
            for key in keys
            if key.get("kid") == key_id
            and key.get("use", "sig") == "sig"
            and key.get("alg", algorithm) == algorithm
        ),
        None,
    )
    if jwk_data is None:
        raise OIDCConfigurationError(
            "The provider ID token signing key was not found."
        )

    try:
        signing_key = await asyncio.to_thread(
            PyJWK.from_dict,
            jwk_data,
            algorithm,
        )
        claims = jwt.decode(
            id_token,
            signing_key.key,
            algorithms=[algorithm],
            issuer=_accepted_issuers(settings.issuer),
            audience=settings.client_id,
            leeway=60,
            options={
                "require": ["iss", "sub", "aud", "exp", "iat", "nonce"],
            },
        )
    except jwt.PyJWTError as exc:
        raise OIDCConfigurationError(
            "The provider ID token failed signature or claim validation."
        ) from exc

    audiences = claims.get("aud")
    if isinstance(audiences, list) and len(audiences) > 1:
        if claims.get("azp") != settings.client_id:
            raise OIDCConfigurationError(
                "The provider ID token has an invalid authorized party."
            )
    elif claims.get("azp") not in (None, settings.client_id):
        raise OIDCConfigurationError(
            "The provider ID token has an invalid authorized party."
        )
    if not isinstance(claims.get("sub"), str) or not claims["sub"]:
        raise OIDCConfigurationError(
            "The provider ID token has no stable subject."
        )
    return claims
