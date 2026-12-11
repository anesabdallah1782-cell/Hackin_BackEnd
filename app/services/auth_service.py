from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import AuthenticationError, ConflictError
from app.core.security import (
    InvalidTokenError,
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    password_needs_rehash,
    verify_password,
)
from app.models import User, UserRole
from app.schemas.auth import RegisterRequest, TokenPair
from app.services.user_service import get_user_by_id

# Used to keep login timing similar whether or not the e-mail exists.
_DUMMY_HASH = hash_password("dummy-password-for-timing-1")


async def register_citizen(session: AsyncSession, data: RegisterRequest) -> User:
    conditions = [User.email == data.email]
    if data.phone:
        conditions.append(User.phone == data.phone)
    existing = (await session.scalars(select(User).where(or_(*conditions)))).first()
    if existing is not None:
        field = "email" if existing.email == data.email else "phone"
        raise ConflictError(f"An account with this {field} already exists", code=f"{field}_taken")

    user = User(
        full_name=data.full_name,
        email=data.email,
        phone=data.phone,
        password_hash=hash_password(data.password),
        role=UserRole.CITIZEN,
        wilaya=data.wilaya,
        commune=data.commune,
    )
    session.add(user)
    try:
        await session.commit()
    except IntegrityError as exc:  # concurrent sign-up with the same email/phone
        await session.rollback()
        raise ConflictError("An account with this email or phone already exists", code="account_exists") from exc
    await session.refresh(user)
    return user


async def authenticate(session: AsyncSession, email: str, password: str) -> User:
    user = await session.scalar(select(User).where(User.email == email.lower()))
    if user is None:
        verify_password(password, _DUMMY_HASH)
        raise AuthenticationError("Incorrect email or password", code="invalid_credentials")
    if not verify_password(password, user.password_hash):
        raise AuthenticationError("Incorrect email or password", code="invalid_credentials")
    if not user.is_active:
        raise AuthenticationError("Account is disabled", code="account_disabled")
    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
        await session.commit()
    return user


def issue_tokens(user: User) -> TokenPair:
    return TokenPair(
        access_token=create_access_token(user.id, user.role.value),
        refresh_token=create_refresh_token(user.id),
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


async def refresh_tokens(session: AsyncSession, refresh_token: str) -> TokenPair:
    try:
        payload = decode_token(refresh_token, "refresh")
        user = await get_user_by_id(session, payload["sub"])
    except (InvalidTokenError, ValueError) as exc:
        raise AuthenticationError("Invalid or expired refresh token", code="invalid_token") from exc
    if user is None or not user.is_active:
        raise AuthenticationError("Invalid or expired refresh token", code="invalid_token")
    return issue_tokens(user)
