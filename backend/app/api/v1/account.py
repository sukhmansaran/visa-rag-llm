"""
The signed-in user's own account (M6.6, D7): their name, password and sessions, a copy of everything stored about
them, and deletion.

Deletion removes the account and every row it owns (profile, chats, documents, tracker, traces, uploads, paused agent
runs) through app/services/accounts.delete_user, the same code the owner's script uses. It asks for the password
again and the word DELETE, so a stolen session or a stray click can't do it. Administrator accounts are deleted with
scripts/delete_account.py instead, so the last administrator can't remove themselves from the browser.
"""

from datetime import datetime
from pathlib import Path
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.schemas import PASSWORD_MAX_LENGTH, PASSWORD_MIN_LENGTH, UserResponse, check_password_strength
from app.core.config import settings
from app.core.database import get_db
from app.core.security import get_current_user, get_password_hash, verify_password
from app.models.user import User
from app.services import accounts

router = APIRouter(prefix="/account", tags=["Account"])

CONFIRM_WORD = "DELETE"


class DeleteAccountRequest(BaseModel):
    password: str = Field(..., min_length=1, max_length=200)
    confirm: str = Field(..., max_length=20)


def upload_dir() -> Path:
    folder = Path(getattr(settings, "UPLOAD_DIR", "uploads"))
    return folder if folder.is_absolute() else Path(__file__).resolve().parents[3] / folder


class UpdateAccountRequest(BaseModel):
    full_name: str = Field(..., min_length=1, max_length=255)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=200)
    new_password: str = Field(..., min_length=PASSWORD_MIN_LENGTH, max_length=PASSWORD_MAX_LENGTH)

    @field_validator("new_password")
    @classmethod
    def _strength(cls, value: str) -> str:
        return check_password_strength(value)


def _end_all_sessions(user: User) -> None:
    """Every token issued before now is refused from now on (app/core/security.session_still_valid)."""
    now = datetime.utcnow()
    user.sessions_valid_after, user.updated_at = now, now


@router.patch("", response_model=UserResponse)
async def update_my_account(request: UpdateAccountRequest, current_user: User = Depends(get_current_user),
                            db: AsyncSession = Depends(get_db)) -> User:
    """The name shown in Pendu. The email is the sign-in name and isn't changed here."""
    current_user.full_name = " ".join(request.full_name.split())
    current_user.updated_at = datetime.utcnow()
    db.add(current_user)
    await db.commit()
    await db.refresh(current_user)
    return current_user


@router.post("/password")
async def change_my_password(request: ChangePasswordRequest, current_user: User = Depends(get_current_user),
                             db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    """New password after the current one; every session ends, this one included, so a stolen session dies too."""
    # 403, not 401: a 401 would make the app renew the session and send the wrong password again
    if not verify_password(request.current_password, current_user.hashed_password):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Incorrect current password.")
    if verify_password(request.new_password, current_user.hashed_password):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail="The new password is the same as the current one.")
    current_user.hashed_password = get_password_hash(request.new_password)
    _end_all_sessions(current_user)
    db.add(current_user)
    await db.commit()
    return {"changed": True, "signed_out_everywhere": True}


@router.post("/sign-out-everywhere")
async def sign_out_everywhere(current_user: User = Depends(get_current_user),
                              db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    """End every session of this account on every device, this one included."""
    _end_all_sessions(current_user)
    db.add(current_user)
    await db.commit()
    return {"signed_out_everywhere": True}


@router.get("/export")
async def export_my_data(current_user: User = Depends(get_current_user),
                         db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    """Everything stored about the caller: the account (never the password hash) and every row they own."""
    return jsonable_encoder(await accounts.export_user_data(db, current_user))


@router.post("/delete")
async def delete_my_account(request: DeleteAccountRequest, current_user: User = Depends(get_current_user),
                            db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    """Delete the caller's account and everything it owns. Cannot be undone."""
    if request.confirm != CONFIRM_WORD:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Type {CONFIRM_WORD} to confirm.")
    # 403, not 401: a 401 would make the app renew the session and send the wrong password again
    if not verify_password(request.password, current_user.hashed_password):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Incorrect password.")
    if current_user.is_admin:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Administrator accounts are deleted by the owner with scripts/delete_account.py.")
    affected = await accounts.delete_user(db, current_user, upload_dir())
    return {"deleted": True, "rows_removed": sum(affected.values())}
