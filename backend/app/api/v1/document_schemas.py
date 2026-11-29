from typing import Any, Dict, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field

SopLevel = Literal["Diploma", "Bachelors", "Masters", "PhD"]


class SOPGenerateRequest(BaseModel):
    """What the statement should say. Only university and program are required; every other detail is optional,
    and a missing one becomes a [placeholder] in the draft instead of an invented fact."""
    university: str = Field(min_length=1, max_length=200)
    program: str = Field(min_length=1, max_length=200)
    level: Optional[SopLevel] = None            # default: the profile's level, else Masters
    field: Optional[str] = Field(default=None, max_length=200)
    background: Optional[str] = Field(default=None, max_length=1500)
    experience: Optional[str] = Field(default=None, max_length=2000)
    research: Optional[str] = Field(default=None, max_length=2000)
    achievements: Optional[str] = Field(default=None, max_length=2000)
    goals: Optional[str] = Field(default=None, max_length=1500)
    why_program: Optional[str] = Field(default=None, max_length=1500)
    why_canada: Optional[str] = Field(default=None, max_length=1500)
    home_ties: Optional[str] = Field(default=None, max_length=1500)
    additional_info: Optional[str] = Field(default=None, max_length=2000)


class SOPResponse(BaseModel):
    """SOP document response."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    document_type: str
    title: Optional[str] = None
    details: Optional[Dict[str, Any]] = None
    content: str
    version: int
    is_reviewed: bool
    reviewed_by: Optional[int] = None
    reviewed_at: Optional[str] = None
    created_at: str
    updated_at: str


class SOPUpdateRequest(BaseModel):
    """Request to update SOP content."""
    content: str


class DocumentListResponse(BaseModel):
    """List of user documents."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    document_type: str
    title: Optional[str] = None
    version: int
    is_reviewed: bool
    created_at: str
    updated_at: Optional[str] = None
