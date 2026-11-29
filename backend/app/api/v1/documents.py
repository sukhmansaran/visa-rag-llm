import json
import logging
from datetime import datetime
from typing import Any, AsyncIterator, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.document_schemas import (
    DocumentListResponse,
    SOPGenerateRequest,
    SOPResponse,
    SOPUpdateRequest,
)
from app.core.database import AsyncSessionLocal, get_db
from app.core.exceptions import AIServiceUnavailableError
from app.core.security import get_current_user
from app.models.profile import Profile
from app.models.user import User
from app.models.user_document import UserDocument
from app.services.sop_generator import (
    DETAIL_FIELDS,
    SOPGenerationError,
    draft_title,
    generate_sop,
    level_key,
    stream_sop,
)

router = APIRouter(prefix="/documents", tags=["Documents"])
logger = logging.getLogger(__name__)

PROFILE_MISSING = "Profile not found. Please complete your profile first."
DRAFT_TOO_SHORT = "The SOP draft could not be completed. Please try again."
AI_UNAVAILABLE = "The AI service is busy or unavailable. Please try again shortly."
DRAFT_FAILED = "Failed to generate the SOP."


def _doc_response(document: UserDocument) -> Dict[str, Any]:
    return {
        "id": document.id,
        "document_type": document.document_type,
        "title": document.title,
        "details": document.details,
        "content": document.content,
        "version": document.version,
        "is_reviewed": document.is_reviewed,
        "reviewed_by": document.reviewed_by,
        "reviewed_at": document.reviewed_at.isoformat() if document.reviewed_at else None,
        "created_at": document.created_at.isoformat(),
        "updated_at": document.updated_at.isoformat(),
    }


async def _profile(db: AsyncSession, user: User) -> Profile:
    profile = (await db.execute(select(Profile).where(Profile.user_id == user.id))).scalar_one_or_none()
    if not profile:
        logger.warning("Profile not found for SOP generation", extra={"user_id": user.id})
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=PROFILE_MISSING)
    return profile


def _details(request: SOPGenerateRequest) -> Dict[str, Optional[str]]:
    """The student's own details, trimmed; empty ones left out."""
    values = {name: (getattr(request, name) or "").strip() for name in DETAIL_FIELDS}
    return {name: value for name, value in values.items() if value}


async def _save_draft(db: AsyncSession, user: User, request: SOPGenerateRequest, level: str, content: str) -> UserDocument:
    """A new draft (a user keeps several: one per school or program), named for the list and with its details."""
    details = _details(request)
    document = UserDocument(
        user_id=user.id,
        document_type="sop",
        content=content,
        version=1,
        title=draft_title(level, request.program, request.university),
        details={"university": request.university.strip(), "program": request.program.strip(), "level": level,
                 **details},
    )
    db.add(document)
    await db.commit()
    await db.refresh(document)
    logger.info("SOP document saved", extra={"user_id": user.id, "document_id": document.id})
    return document


def _level(request: SOPGenerateRequest, profile: Profile) -> str:
    return request.level or {"bachelors": "Bachelors", "masters": "Masters", "phd": "PhD", "diploma": "Diploma"}[
        level_key(profile.education_level)]


@router.post("/sop/generate", response_model=SOPResponse, status_code=status.HTTP_201_CREATED)
async def generate_sop_endpoint(
    request: SOPGenerateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Write an SOP draft and save it (the whole draft at once; the SOP page uses /sop/generate/stream)."""
    try:
        logger.info("Starting SOP generation", extra={"user_id": current_user.id})
        profile = await _profile(db, current_user)
        level = _level(request, profile)
        content = await generate_sop(profile=profile, university=request.university, program=request.program,
                                     level=level, details=_details(request))
        logger.info("SOP generated successfully", extra={"user_id": current_user.id, "length": len(content)})
        return _doc_response(await _save_draft(db, current_user, request, level, content))
    except HTTPException:
        raise
    except SOPGenerationError as e:
        logger.warning("SOP draft too short", extra={"user_id": current_user.id, "error": str(e)})
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=DRAFT_TOO_SHORT)
    except AIServiceUnavailableError:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=AI_UNAVAILABLE)
    except Exception as e:
        # Generic message: internal error text is logged, never returned to the client
        logger.error("Error generating SOP", extra={"user_id": current_user.id, "error": str(e)}, exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=DRAFT_FAILED)


def _event(payload: Dict[str, Any]) -> str:
    return f"data: {json.dumps(payload)}\n\n"


@router.post("/sop/generate/stream")
async def generate_sop_stream(
    request: SOPGenerateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Write an SOP draft and show it as it is written (Server-Sent Events, one JSON object per `data:` line):
      {"type": "chunk", "content": "..."}       text as the model writes it
      {"type": "restart"}                        the attempt was too short; the draft starts again
      {"type": "done", "document": {...}}        the cleaned draft, saved (the text shown so far is replaced by it)
      {"type": "error", "message": "..."}        nothing was saved
    A reader that leaves mid-draft stops the model; nothing is saved.
    """
    profile = await _profile(db, current_user)  # before streaming: a missing profile is a plain 400
    level = _level(request, profile)
    logger.info("Starting streamed SOP generation", extra={"user_id": current_user.id})

    async def events() -> AsyncIterator[str]:
        try:
            async for kind, value in stream_sop(profile, request.university, request.program, level, _details(request)):
                if kind == "chunk":
                    yield _event({"type": "chunk", "content": value})
                elif kind == "restart":
                    yield _event({"type": "restart"})
                elif kind == "done":
                    # Its own session: the request's may already be closed while a response streams
                    async with AsyncSessionLocal() as session:
                        document = await _save_draft(session, current_user, request, level, value)
                        saved = _doc_response(document)
                    yield _event({"type": "done", "document": saved})
        except SOPGenerationError as e:
            logger.warning("SOP draft too short", extra={"user_id": current_user.id, "error": str(e)})
            yield _event({"type": "error", "message": DRAFT_TOO_SHORT})
        except AIServiceUnavailableError:
            yield _event({"type": "error", "message": AI_UNAVAILABLE})
        except Exception as e:
            logger.error("Error generating SOP", extra={"user_id": current_user.id, "error": str(e)}, exc_info=True)
            yield _event({"type": "error", "message": DRAFT_FAILED})

    return StreamingResponse(events(), media_type="text/event-stream", headers={
        "Cache-Control": "no-cache, no-transform",  # no-transform: proxies/Next.js must not gzip-buffer the stream
        "X-Accel-Buffering": "no",
    })


async def _own_sop(db: AsyncSession, user: User, document_id: int) -> UserDocument:
    document = (await db.execute(
        select(UserDocument).where(UserDocument.id == document_id, UserDocument.user_id == user.id)
    )).scalar_one_or_none()
    if not document:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    return document


@router.get("/sop/{document_id}", response_model=SOPResponse)
async def get_sop(
    document_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get a specific SOP document."""
    return _doc_response(await _own_sop(db, current_user, document_id))


@router.put("/sop/{document_id}", response_model=SOPResponse)
async def update_sop(
    document_id: int,
    request: SOPUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Update SOP content (save edits)."""
    document = await _own_sop(db, current_user, document_id)
    document.content = request.content
    document.version += 1
    document.updated_at = datetime.utcnow()
    await db.commit()
    await db.refresh(document)
    return _doc_response(document)


@router.get("", response_model=list[DocumentListResponse], include_in_schema=False)  # no redirect behind the frontend proxy
@router.get("/", response_model=list[DocumentListResponse])
async def list_documents(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    document_type: Optional[str] = None,
):
    """List all user documents, newest first."""
    query = select(UserDocument).where(UserDocument.user_id == current_user.id)
    if document_type:
        query = query.where(UserDocument.document_type == document_type)
    documents = (await db.execute(query.order_by(desc(UserDocument.created_at), desc(UserDocument.id)))).scalars().all()
    return [
        {
            "id": doc.id,
            "document_type": doc.document_type,
            "title": doc.title,
            "version": doc.version,
            "is_reviewed": doc.is_reviewed,
            "created_at": doc.created_at.isoformat(),
            "updated_at": doc.updated_at.isoformat(),
        }
        for doc in documents
    ]


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    document_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Delete a document."""
    document = (await db.execute(
        select(UserDocument).where(UserDocument.id == document_id, UserDocument.user_id == current_user.id)
    )).scalar_one_or_none()
    if not document:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    await db.delete(document)
    await db.commit()
    return None
