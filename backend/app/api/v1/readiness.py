"""Study permit readiness check for the signed-in user (app/services/readiness.py). Replaces /visa-risk/{id}."""

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.profile import Profile
from app.models.user import User
from app.services import readiness

router = APIRouter(prefix="/readiness", tags=["Readiness"])


@router.get("")
async def get_readiness(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Each requirement as met / to_do / to_check, from the verified rules and the user's own profile only."""
    profile = (await db.execute(select(Profile).where(Profile.user_id == current_user.id))).scalar_one_or_none()
    result = readiness.check(profile or Profile(user_id=current_user.id))
    result["has_details"] = readiness.has_details(profile)
    return result
