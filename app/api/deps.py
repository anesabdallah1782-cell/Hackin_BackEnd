from typing import Annotated

from fastapi import Depends
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.exceptions import AuthenticationError, PermissionDeniedError
from app.core.security import InvalidTokenError, decode_token
from app.models import User, UserRole
from app.services.user_service import get_user_by_id

oauth2_scheme = OAuth2PasswordBearer(tokenUrl=f"{settings.API_V1_PREFIX}/auth/token", auto_error=False)

DbSession = Annotated[AsyncSession, Depends(get_db)]


async def _user_from_token(session: AsyncSession, token: str) -> User:
    try:
        payload = decode_token(token, "access")
        user = await get_user_by_id(session, payload["sub"])
    except (InvalidTokenError, ValueError) as exc:
        raise AuthenticationError("Invalid or expired access token", code="invalid_token") from exc
    if user is None:
        raise AuthenticationError("Invalid or expired access token", code="invalid_token")
    if not user.is_active:
        raise PermissionDeniedError("Account is disabled", code="account_disabled")
    return user


async def get_current_user(session: DbSession, token: Annotated[str | None, Depends(oauth2_scheme)]) -> User:
    if not token:
        raise AuthenticationError("Not authenticated")
    return await _user_from_token(session, token)


async def get_current_user_optional(
    session: DbSession, token: Annotated[str | None, Depends(oauth2_scheme)]
) -> User | None:
    """Anonymous access allowed; a *provided* token must still be valid."""
    if not token:
        return None
    return await _user_from_token(session, token)


async def require_admin(user: Annotated[User, Depends(get_current_user)]) -> User:
    if user.role != UserRole.PLATFORM_ADMIN:
        raise PermissionDeniedError("Platform admin role required", code="admin_required")
    return user


async def require_citizen(user: Annotated[User, Depends(get_current_user)]) -> User:
    if user.role != UserRole.CITIZEN:
        raise PermissionDeniedError("Only citizens can perform this action", code="citizen_required")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
OptionalUser = Annotated[User | None, Depends(get_current_user_optional)]
AdminUser = Annotated[User, Depends(require_admin)]
CitizenUser = Annotated[User, Depends(require_citizen)]
