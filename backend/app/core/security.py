from fastapi import HTTPException, status, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
import jwt
from jwt import PyJWTError as JWTError
from passlib.context import CryptContext
import math
import time
import uuid
from datetime import datetime, timedelta
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.core.config import settings
from app.models.user import User
from app.core.database import get_db

import bcrypt

# Password hashing
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# HTTP Bearer token
security = HTTPBearer()


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a password against a hash."""
    try:
        return bcrypt.checkpw(
            plain_password.encode("utf-8")[:72],
            hashed_password.encode("utf-8"),
        )
    except Exception:
        return False


def get_password_hash(password: str) -> str:
    """Hash a password."""
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password.encode("utf-8")[:72], salt).decode("utf-8")


def session_still_valid(user: User, payload: dict) -> bool:
    """False for a token issued before the user's sessions were ended (password change, "sign out everywhere").
    Tokens carry "issued" (epoch seconds, fractional) for this; one without it predates the field and counts as old,
    but only once the user has ended their sessions at least once."""
    if user.sessions_valid_after is None:
        return True
    issued = payload.get("issued")
    if not isinstance(issued, (int, float)):
        return False
    # Strictly after: Windows clocks tick coarsely, so a token issued in the same tick as the sign-out has the same
    # time and must count as old. A new sign-in can't land in that tick (checking the password alone takes ~200 ms).
    # Compared in whole microseconds: "issued" (time.time()) carries sub-microsecond digits that the datetime drops, so
    # in floats a same-tick token looked a fraction of a microsecond newer and was let through.
    issued_us = math.floor(issued * 1_000_000)
    ended_us = (user.sessions_valid_after - datetime(1970, 1, 1)) // timedelta(microseconds=1)
    return issued_us > ended_us


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    """Create a JWT access token."""
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    
    to_encode.update({"exp": expire, "type": "access", "issued": time.time()})
    encoded_jwt = jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    return encoded_jwt


def create_refresh_token(data: dict) -> str:
    """Create a JWT refresh token."""
    to_encode = data.copy()
    expire = datetime.utcnow() + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    # Unique ID so a refresh token can be revoked/rotated individually (A3)
    to_encode.update({"exp": expire, "type": "refresh", "jti": uuid.uuid4().hex, "issued": time.time()})
    encoded_jwt = jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    return encoded_jwt


def verify_token(token: str, token_type: str = "access") -> dict:
    """Verify and decode a JWT token."""
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        if payload.get("type") != token_type:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid token type",
            )
        return payload
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
        )


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Get the current authenticated user."""
    token = credentials.credentials
    payload = verify_token(token, token_type="access")
    
    user_id_str = payload.get("sub")
    if user_id_str is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
        )
    
    try:
        user_id = int(user_id_str)
    except (ValueError, TypeError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token subject",
        )
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )
    
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Inactive user account",
        )

    if not session_still_valid(user, payload):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="This session was signed out. Sign in again.",
        )

    return user


async def get_current_admin_user(
    current_user: User = Depends(get_current_user),
) -> User:
    """Get current user and verify admin privileges."""
    if not current_user.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin privileges required",
        )
    return current_user


async def get_demo_user(db: AsyncSession = Depends(get_db)) -> User:
    """Get or create a demo user for testing without auth."""
    result = await db.execute(select(User).where(User.email == "demo@pendu.app"))
    user = result.scalar_one_or_none()
    
    if not user:
        user = User(
            email="demo@pendu.app",
            full_name="Demo User",
            hashed_password="demo_password_not_secure",
            is_active=True
        )
        db.add(user)
        await db.commit()
        await db.refresh(user)
    return user
