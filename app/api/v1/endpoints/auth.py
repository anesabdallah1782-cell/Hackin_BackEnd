from typing import Annotated

from fastapi import APIRouter, Depends, status
from fastapi.security import OAuth2PasswordRequestForm

from app.api.deps import DbSession
from app.schemas.auth import LoginRequest, RefreshRequest, RegisterRequest, TokenPair
from app.schemas.user import UserRead
from app.services import auth_service
from app.services.user_service import to_user_read

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=UserRead, status_code=status.HTTP_201_CREATED)
async def register(data: RegisterRequest, session: DbSession) -> UserRead:
    """Create a citizen account. Admin accounts are provisioned via `scripts/create_admin.py`."""
    user = await auth_service.register_citizen(session, data)
    return to_user_read(user)


@router.post("/login", response_model=TokenPair)
async def login(data: LoginRequest, session: DbSession) -> TokenPair:
    user = await auth_service.authenticate(session, data.email, data.password)
    return auth_service.issue_tokens(user)


@router.post("/token", response_model=TokenPair, include_in_schema=True, summary="OAuth2 password flow (Swagger UI)")
async def token(form: Annotated[OAuth2PasswordRequestForm, Depends()], session: DbSession) -> TokenPair:
    user = await auth_service.authenticate(session, form.username, form.password)
    return auth_service.issue_tokens(user)


@router.post("/refresh", response_model=TokenPair)
async def refresh(data: RefreshRequest, session: DbSession) -> TokenPair:
    return await auth_service.refresh_tokens(session, data.refresh_token)
