"""
Authentication API routes for PetroNexa.
Enforces server-controlled role initialization, rate-limiting, email normalization, and secure session management.
"""
from datetime import timedelta
import logging
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from database import get_db, UserModel
from auth import UserCreate, UserResponse, Token
from security import (
    get_password_hash,
    verify_password,
    create_access_token,
    check_rate_limit,
    record_failed_login,
    clear_failed_logins,
    ACCESS_TOKEN_EXPIRE_MINUTES,
)

logger = logging.getLogger("petronexa.auth")
router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])
DEFAULT_USER_ROLE = "drilling_engineer"


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def register_user(user_data: UserCreate, db: AsyncSession = Depends(get_db)):
    """Registers a new user account with normalized credentials and default authorization."""
    normalized_email = user_data.email.strip().lower()

    result = await db.execute(select(UserModel).where(UserModel.email == normalized_email))
    if result.scalars().first():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email is already registered.",
        )

    raw_username = user_data.username or normalized_email.split("@")[0]
    username = raw_username.strip()
    result = await db.execute(select(UserModel).where(UserModel.username == username))
    if result.scalars().first():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Username is already registered.",
        )

    new_user = UserModel(
        email=normalized_email,
        username=username,
        hashed_password=get_password_hash(user_data.password),
        role=DEFAULT_USER_ROLE,
        company_name=user_data.company_name.strip() if user_data.company_name else "",
        full_name=(user_data.full_name or "").strip(),
        phone_number=(user_data.phone_number or "").strip(),
        country=(user_data.country or "").strip(),
        account_type=user_data.account_type,
        study_level=(user_data.study_level or "").strip(),
        programme=(user_data.programme or "").strip(),
        job_title=(user_data.job_title or "").strip(),
        sms_opt_in=user_data.sms_opt_in,
    )

    try:
        db.add(new_user)
        await db.commit()
        await db.refresh(new_user)
        return new_user
    except SQLAlchemyError as err:
        await db.rollback()
        logger.error("Database error during user registration: %s", err)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to register user due to a database error.",
        )


@router.post("/login", response_model=Token)
async def login_for_access_token(
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: AsyncSession = Depends(get_db),
):
    """Authenticates user credentials with brute-force rate limiting and returns a Bearer JWT."""
    normalized_login_id = form_data.username.strip().lower()

    allowed, retry_after = check_rate_limit(normalized_login_id)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many failed login attempts. Try again in {retry_after} seconds.",
            headers={"Retry-After": str(retry_after)},
        )

    result = await db.execute(select(UserModel).where(UserModel.email == normalized_login_id))
    user = result.scalars().first()

    if not user or not verify_password(form_data.password, user.hashed_password):
        record_failed_login(normalized_login_id)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    clear_failed_logins(normalized_login_id)
    token_expires = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    token = create_access_token(
        data={"sub": user.email, "role": user.role},
        expires_delta=token_expires,
    )
    return {"access_token": token, "token_type": "bearer"}
