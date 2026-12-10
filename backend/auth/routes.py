import hmac
import logging
import os
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth.models import CurrentPrincipal
from ..auth.oidc import (
    OIDCConfigurationError,
    OIDCSettings,
    create_authorization_url,
    exchange_code,
    get_oidc_configuration,
    provider_label,
    validate_id_token,
)
from ..auth.passwords import (
    hash_password,
    normalize_username,
    password_problem,
    username_key,
    username_problem,
    verify_password,
)
from ..auth.repository import AuthRepository, UsernameTakenError
from ..auth.rate_limit import enforce_request_rate_limit
from ..auth.events import record_sign_in_event
from ..auth.schemas import (
    CurrentSessionResponse,
    LoginCompleteRequest,
    LoginStartRequest,
    LoginStartResponse,
    LoginStatusResponse,
    PasswordAuthRequest,
    SessionResponse,
    SessionUserResponse,
    WelcomeEventRequest,
)
from ..auth.tokens import (
    AuthenticationConfigurationError,
    create_flow_secret,
    decrypt_flow_secret,
    encrypt_flow_secret,
    hash_flow_secret,
)
from ..conversation.privacy import private_retention_hours
from ..database.models import AuthSession, LoginFlow, User
from ..database.session import get_db_session
from ..dependencies import get_current_principal


router = APIRouter(prefix="/auth", tags=["authentication"])
auth_repository = AuthRepository()
logger = logging.getLogger(__name__)
optional_bearer = HTTPBearer(auto_error=False)


def _positive_days(variable: str, default: int) -> int:
    try:
        result = int(os.getenv(variable, str(default)))
    except ValueError as exc:
        raise HTTPException(
            status_code=503,
            detail=f"{variable} must be a positive number of days.",
        ) from exc
    if result < 1 or result > 365:
        raise HTTPException(
            status_code=503,
            detail=f"{variable} must be between 1 and 365.",
        )
    return result


def _is_expired(expires_at: datetime, now: datetime) -> bool:
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    return expires_at <= now


def _session_response(
    *,
    user: User,
    auth_session: AuthSession,
    access_token: str,
    username: str | None = None,
) -> SessionResponse:
    expires_at = auth_session.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    expires_in = max(
        0,
        int((expires_at - datetime.now(UTC)).total_seconds()),
    )
    return SessionResponse(
        access_token=access_token,
        expires_in=expires_in,
        user=SessionUserResponse(
            id=user.id,
            account_type=user.account_type,
            display_name=user.display_name,
            username=username,
        ),
    )


async def _mark_login_flow_failed(
    *,
    session: AsyncSession,
    flow_id: UUID,
) -> None:
    async with session.begin():
        flow = await session.get(LoginFlow, flow_id, with_for_update=True)
        if flow is not None and flow.status == "processing":
            flow.status = "failed"


@router.get("/config")
async def get_authentication_config() -> dict[str, object]:
    login_error: str | None = None
    try:
        settings = OIDCSettings.from_environment()
    except OIDCConfigurationError as exc:
        logger.error("Optional OIDC sign-in is misconfigured: %s", exc)
        settings = None
        login_error = str(exc)
    return {
        "account_login_enabled": settings is not None,
        "account_login_provider": (
            provider_label(settings.issuer) if settings is not None else None
        ),
        "account_login_error": login_error,
        # A username and password: always available, no provider needed.
        "password_login_enabled": True,
        "guest_session_days": _positive_days("GUEST_SESSION_DAYS", 7),
        "guest_data_retention_days": _positive_days(
            "GUEST_DATA_RETENTION_DAYS",
            30,
        ),
        "private_session_retention_hours": private_retention_hours(),
    }


@router.post("/guest", response_model=SessionResponse)
async def create_guest_session(
    request: Request,
    session: AsyncSession = Depends(get_db_session),
) -> SessionResponse:
    try:
        await enforce_request_rate_limit(request=request, session=session)
        user_agent = request.headers.get("user-agent", "")
        user_agent_hash = (
            hash_flow_secret(f"user-agent:{user_agent}") if user_agent else None
        )
        async with session.begin():
            user, auth_session, raw_token = (
                await auth_repository.create_guest_session(
                    session=session,
                    duration_days=_positive_days("GUEST_SESSION_DAYS", 7),
                    user_agent_hash=user_agent_hash,
                )
            )
    except AuthenticationConfigurationError as exc:
        raise HTTPException(
            status_code=503,
            detail="Authentication is not configured on this server.",
        ) from exc
    return _session_response(
        user=user,
        auth_session=auth_session,
        access_token=raw_token,
    )


def _field_errors(errors: dict[str, str]) -> HTTPException:
    return HTTPException(
        status_code=422,
        detail={
            "code": "INVALID_FIELDS",
            "message": "Please check the highlighted boxes.",
            "errors": errors,
        },
    )


def _login_failed() -> HTTPException:
    # Not 401: to the app a 401 means "your session ended" and starts a new one.
    return HTTPException(
        status_code=400,
        detail={
            "code": "LOGIN_FAILED",
            "message": "That username and password do not match. Please check them and try again.",
        },
    )


@router.post("/register", response_model=SessionResponse)
async def register_password_account(
    request: PasswordAuthRequest,
    principal: CurrentPrincipal = Depends(get_current_principal),
    session: AsyncSession = Depends(get_db_session),
) -> SessionResponse:
    """Make this guest an account with a username and password, and sign in.

    Everything done as a guest stays: it is the same user."""
    if not principal.is_guest:
        raise HTTPException(
            status_code=409,
            detail="This session is already linked to an account.",
        )
    username = normalize_username(request.username)
    errors = {
        field: problem
        for field, problem in (
            ("username", username_problem(username)),
            ("password", password_problem(request.password)),
        )
        if problem
    }
    if errors:
        raise _field_errors(errors)
    password_hash = await hash_password(request.password)
    try:
        async with session.begin():
            user = await auth_repository.register_password_account(
                session=session,
                guest_user_id=principal.user_id,
                username=username,
                username_key=username_key(username),
                password_hash=password_hash,
            )
            auth_session, raw_token = await auth_repository.create_account_session(
                session=session,
                user=user,
                duration_days=_positive_days("ACCOUNT_SESSION_DAYS", 30),
            )
    except UsernameTakenError as exc:
        raise _field_errors(
            {"username": "That username is taken. Please choose another one."}
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except AuthenticationConfigurationError as exc:
        raise HTTPException(
            status_code=503,
            detail="Authentication is not configured on this server.",
        ) from exc
    return _session_response(
        user=user,
        auth_session=auth_session,
        access_token=raw_token,
        username=username,
    )


@router.post("/password-login", response_model=SessionResponse)
async def password_login(
    request: PasswordAuthRequest,
    http_request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(optional_bearer),
    session: AsyncSession = Depends(get_db_session),
) -> SessionResponse:
    """Log in with a username and password.

    With a guest session (the browser's), what that guest did moves into
    the account, as with Google sign-in. Without one, it just signs in."""
    try:
        await enforce_request_rate_limit(request=http_request, session=session)
    except AuthenticationConfigurationError as exc:
        raise HTTPException(
            status_code=503,
            detail="Authentication is not configured on this server.",
        ) from exc
    key = username_key(request.username)
    errors = {}
    if not key:
        errors["username"] = "Please enter your username."
    if not request.password:
        errors["password"] = "Please enter your password."
    if errors:
        raise _field_errors(errors)

    found = await auth_repository.find_password_account(session=session, username_key=key)
    await session.commit()
    stored_hash = found[0].password_hash if found is not None else None
    if not await verify_password(request.password, stored_hash) or found is None:
        raise _login_failed()
    credential, user = found

    try:
        async with session.begin():
            if credentials is not None and credentials.scheme.lower() == "bearer":
                resolved = await auth_repository.resolve_session(
                    session=session,
                    raw_token=credentials.credentials,
                )
                if resolved is not None:
                    guest, _ = resolved
                    if guest.account_type == "guest" and guest.id != user.id:
                        await auth_repository.merge_guest_into_account(
                            session=session,
                            guest_user_id=guest.id,
                            account_user_id=user.id,
                        )
            user = await session.get(User, user.id)
            auth_session, raw_token = await auth_repository.create_account_session(
                session=session,
                user=user,
                duration_days=_positive_days("ACCOUNT_SESSION_DAYS", 30),
            )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except AuthenticationConfigurationError as exc:
        raise HTTPException(
            status_code=503,
            detail="Authentication is not configured on this server.",
        ) from exc
    return _session_response(
        user=user,
        auth_session=auth_session,
        access_token=raw_token,
        username=credential.username,
    )


@router.get("/me", response_model=CurrentSessionResponse)
async def get_current_session(
    principal: CurrentPrincipal = Depends(get_current_principal),
    session: AsyncSession = Depends(get_db_session),
) -> CurrentSessionResponse:
    user = await session.get(User, principal.user_id)
    if user is None:
        raise HTTPException(status_code=401, detail="Session is invalid.")
    username = await auth_repository.password_username(
        session=session,
        user_id=user.id,
    )
    return CurrentSessionResponse(
        user=SessionUserResponse(
            id=user.id,
            account_type=user.account_type,
            display_name=user.display_name,
            username=username,
        ),
        session_id=principal.session_id,
    )


@router.post("/logout")
async def logout(
    principal: CurrentPrincipal = Depends(get_current_principal),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, bool]:
    async with session.begin():
        await auth_repository.revoke_session(
            session=session,
            session_id=principal.session_id,
            user_id=principal.user_id,
        )
    return {"logged_out": True}


@router.post("/welcome-event")
async def record_welcome_event(
    request: WelcomeEventRequest,
    principal: CurrentPrincipal = Depends(get_current_principal),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, bool]:
    """The Welcome screen before setup was shown, or "Start without signing
    in" was chosen (a sign-in started there is counted by /login/start)."""
    if not principal.is_guest:
        raise HTTPException(status_code=409, detail="The Welcome screen is only for guests.")
    async with session.begin():
        record_sign_in_event(session, event=f"welcome_{request.event}", source="welcome")
    return {"recorded": True}


@router.post("/login/start", response_model=LoginStartResponse)
async def start_login(
    request: LoginStartRequest = LoginStartRequest(),
    principal: CurrentPrincipal = Depends(get_current_principal),
    session: AsyncSession = Depends(get_db_session),
) -> LoginStartResponse:
    if not principal.is_guest:
        raise HTTPException(
            status_code=409,
            detail="This session is already linked to an account.",
        )
    try:
        settings = OIDCSettings.from_environment()
        if settings is None:
            raise HTTPException(
                status_code=503,
                detail="Optional account sign-in is not configured.",
            )
        configuration = await get_oidc_configuration(settings)
        state_secret = create_flow_secret()
        nonce = create_flow_secret()
        code_verifier = create_flow_secret() + create_flow_secret()
        flow_id = uuid4()
        state = f"{flow_id}.{state_secret}"
        redirect_uri = settings.redirect_uri
        async with session.begin():
            flow = LoginFlow(
                id=flow_id,
                guest_user_id=principal.user_id,
                state_hash=hash_flow_secret(state),
                nonce_hash=hash_flow_secret(nonce),
                code_verifier_encrypted=encrypt_flow_secret(code_verifier),
                status="pending",
                expires_at=datetime.now(UTC) + timedelta(minutes=10),
                source=request.source,
            )
            session.add(flow)
            record_sign_in_event(
                session,
                event="sign_in_started",
                source=request.source,
                flow_id=flow_id,
            )
            await session.flush()
    except (OIDCConfigurationError, AuthenticationConfigurationError) as exc:
        raise HTTPException(
            status_code=503,
            detail="Optional account sign-in is unavailable.",
        ) from exc

    authorization_url = create_authorization_url(
        settings=settings,
        configuration=configuration,
        redirect_uri=redirect_uri,
        state=state,
        nonce=nonce,
        code_verifier=code_verifier,
    )
    return LoginStartResponse(
        flow_id=str(flow_id),
        authorization_url=authorization_url,
        expires_in=600,
    )


@router.get("/oidc/callback", response_class=HTMLResponse)
async def oidc_callback(
    request: Request,
    state: str,
    code: str | None = None,
    error: str | None = None,
    session: AsyncSession = Depends(get_db_session),
) -> HTMLResponse:
    try:
        await enforce_request_rate_limit(request=request, session=session)
    except AuthenticationConfigurationError as exc:
        raise HTTPException(
            status_code=503,
            detail="Authentication is not configured on this server.",
        ) from exc
    try:
        flow_id_text, _ = state.rsplit(".", 1)
        flow_id = UUID(flow_id_text)
    except (ValueError, AttributeError) as exc:
        raise HTTPException(status_code=400, detail="Login state is invalid.") from exc

    flow_reserved = False
    try:
        state_hash = hash_flow_secret(state)
        async with session.begin():
            flow = await session.get(LoginFlow, flow_id, with_for_update=True)
            now = datetime.now(UTC)
            if (
                flow is None
                or flow.status != "pending"
                or _is_expired(flow.expires_at, now)
                or not hmac.compare_digest(flow.state_hash, state_hash)
            ):
                raise HTTPException(
                    status_code=400,
                    detail="Login flow is invalid, expired, or already used.",
                )
            flow.status = "processing"
            code_verifier = decrypt_flow_secret(flow.code_verifier_encrypted)
            expected_nonce_hash = flow.nonce_hash
        flow_reserved = True

        if error is not None or not code:
            await _mark_login_flow_failed(session=session, flow_id=flow_id)
            raise HTTPException(status_code=400, detail="Sign-in was not completed.")

        settings = OIDCSettings.from_environment()
        if settings is None:
            raise OIDCConfigurationError("OIDC is not configured.")
        configuration = await get_oidc_configuration(settings)
        id_token = await exchange_code(
            settings=settings,
            configuration=configuration,
            code=code,
            redirect_uri=settings.redirect_uri,
            code_verifier=code_verifier,
        )
        claims = await validate_id_token(
            settings=settings,
            configuration=configuration,
            id_token=id_token,
        )
        nonce_hash = hash_flow_secret(str(claims.get("nonce", "")))
        if not hmac.compare_digest(expected_nonce_hash, nonce_hash):
            raise OIDCConfigurationError("OIDC nonce validation failed.")

        async with session.begin():
            flow = await session.get(LoginFlow, flow_id, with_for_update=True)
            if flow is None or flow.status != "processing":
                raise HTTPException(
                    status_code=400,
                    detail="Login flow is invalid or already used.",
                )
            returning_account = await auth_repository.account_exists(
                session=session,
                issuer=settings.issuer,
                subject=claims["sub"],
            )
            user = await auth_repository.find_or_create_account_user(
                session=session,
                issuer=settings.issuer,
                subject=claims["sub"],
                claims=claims,
            )
            flow.account_user_id = user.id
            flow.status = "completed"
            flow.completed_at = datetime.now(UTC)
            record_sign_in_event(
                session,
                event="sign_in_completed",
                source=flow.source,
                flow_id=flow.id,
                returning_account=returning_account,
            )
    except HTTPException:
        if flow_reserved:
            await _mark_login_flow_failed(session=session, flow_id=flow_id)
        raise
    except (
        OIDCConfigurationError,
        AuthenticationConfigurationError,
        ValueError,
        httpx.HTTPError,
    ) as exc:
        if flow_reserved:
            await _mark_login_flow_failed(session=session, flow_id=flow_id)
        raise HTTPException(
            status_code=502,
            detail="The identity provider could not complete sign-in.",
        ) from exc

    return HTMLResponse(
        "<!doctype html><html><body><h1>Sign-in complete</h1>"
        "<p>Return to the chatbot to continue.</p></body></html>"
    )


@router.get("/login/status/{flow_id}", response_model=LoginStatusResponse)
async def get_login_status(
    flow_id: UUID,
    principal: CurrentPrincipal = Depends(get_current_principal),
    session: AsyncSession = Depends(get_db_session),
) -> LoginStatusResponse:
    async with session.begin():
        flow = await session.get(LoginFlow, flow_id, with_for_update=True)
        if flow is None or flow.guest_user_id != principal.user_id:
            raise HTTPException(status_code=404, detail="Login flow was not found.")
        now = datetime.now(UTC)
        if _is_expired(flow.expires_at, now) and flow.status in {
            "pending",
            "processing",
        }:
            flow.status = "expired"
        if flow.status != "completed":
            await session.flush()
            return LoginStatusResponse(status=flow.status)
        if flow.consumed_at is not None:
            return LoginStatusResponse(status="consumed")
        if not flow.account_user_id:
            raise HTTPException(status_code=409, detail="Login flow is incomplete.")
        user = await session.get(User, flow.account_user_id)
        if user is None or not user.is_active:
            raise HTTPException(status_code=409, detail="Account is unavailable.")
        auth_session, raw_token = await auth_repository.create_account_session(
            session=session,
            user=user,
            duration_days=_positive_days("ACCOUNT_SESSION_DAYS", 30),
        )
        flow.account_session_id = auth_session.id
        flow.consumed_at = now
        response = _session_response(
            user=user,
            auth_session=auth_session,
            access_token=raw_token,
        )
    return LoginStatusResponse(status="completed", session=response)


@router.post("/login/complete")
async def complete_login(
    request: LoginCompleteRequest,
    principal: CurrentPrincipal = Depends(get_current_principal),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, bool]:
    if not principal.is_account:
        raise HTTPException(status_code=403, detail="An account session is required.")
    if not request.merge_guest_data:
        raise HTTPException(
            status_code=400,
            detail="Guest data transfer requires explicit confirmation.",
        )
    try:
        flow_id = UUID(request.flow_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Login flow was not found.") from exc

    async with session.begin():
        flow = await session.get(LoginFlow, flow_id, with_for_update=True)
        if (
            flow is None
            or flow.status != "completed"
            or flow.account_user_id != principal.user_id
            or str(flow.account_session_id) != principal.session_id
            or flow.consumed_at is None
        ):
            raise HTTPException(status_code=404, detail="Login flow was not found.")
        if flow.merged_at is not None:
            return {"logged_in": True, "guest_data_merged": True}
        try:
            await auth_repository.merge_guest_into_account(
                session=session,
                guest_user_id=flow.guest_user_id,
                account_user_id=principal.user_id,
            )
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        flow.merged_at = datetime.now(UTC)

    return {"logged_in": True, "guest_data_merged": True}
