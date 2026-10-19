from typing import Annotated

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from .auth.models import CurrentPrincipal
from .auth.rate_limit import enforce_request_rate_limit
from .auth.repository import AuthRepository
from .auth.tokens import AuthenticationConfigurationError
from .database.session import get_db_session


bearer_scheme = HTTPBearer(auto_error=False)
auth_repository = AuthRepository()


async def get_current_principal(
    request: Request,
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(bearer_scheme),
    ],
    session: AsyncSession = Depends(get_db_session),
) -> CurrentPrincipal:
    try:
        await enforce_request_rate_limit(request=request, session=session)
    except AuthenticationConfigurationError as exc:
        raise HTTPException(
            status_code=503,
            detail="Authentication is not configured on this server.",
        ) from exc
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=401,
            detail={
                "code": "AUTHENTICATION_REQUIRED",
                "message": "A valid guest or account session is required.",
            },
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        resolved = await auth_repository.resolve_session(
            session=session,
            raw_token=credentials.credentials,
        )
    except AuthenticationConfigurationError as exc:
        raise HTTPException(
            status_code=503,
            detail="Authentication is not configured on this server.",
        ) from exc

    if resolved is None:
        raise HTTPException(
            status_code=401,
            detail={
                "code": "SESSION_INVALID",
                "message": "The session has expired or is invalid.",
            },
            headers={"WWW-Authenticate": "Bearer"},
        )

    user, auth_session = resolved
    await session.commit()
    return CurrentPrincipal(
        user_id=user.id,
        session_id=str(auth_session.id),
        account_type=user.account_type,
    )


async def get_current_user_id(
    principal: CurrentPrincipal = Depends(get_current_principal),
) -> str:
    """Return the user ID derived from a validated application session."""
    return principal.user_id


def require_account(
    principal: CurrentPrincipal = Depends(get_current_principal),
) -> CurrentPrincipal:
    """Require account authentication for endpoints that need durable identity."""
    if principal.is_guest:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "ACCOUNT_REQUIRED",
                "message": "Signing in is required for this feature.",
            },
        )
    return principal
