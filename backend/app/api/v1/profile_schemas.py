from datetime import date
from typing import Any, Dict, Literal, Optional

from pydantic import BaseModel, Field, field_validator

# Provinces and territories (two-letter codes); QC uses Quebec's own proof-of-funds amounts
PROVINCES = ("AB", "BC", "MB", "NB", "NL", "NS", "NT", "NU", "ON", "PE", "QC", "SK", "YT")


class ProfileResponse(BaseModel):
    """User profile response."""
    id: Optional[int] = None
    user_id: Optional[int] = None
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    education_level: Optional[str] = None
    field_of_study: Optional[str] = None
    gpa: Optional[float] = None
    test_scores: Optional[Dict[str, Any]] = None
    work_experience: Optional[int] = None
    target_countries: Optional[Dict[str, Any]] = None
    target_universities: Optional[Dict[str, Any]] = None
    notification_preferences: Optional[Dict[str, Any]] = None
    preferred_fields: Optional[list[str]] = None
    intake_periods: Optional[list[str]] = None
    tuition_fee_range: Optional[Dict[str, Any]] = None
    # Study permit readiness check (app/services/readiness.py)
    family_members: Optional[int] = None
    first_year_tuition_cad: Optional[float] = None
    transport_cad: Optional[float] = None
    funds_available_cad: Optional[float] = None
    study_province: Optional[str] = None
    school_type: Optional[str] = None
    has_pal: Optional[bool] = None
    has_loa: Optional[bool] = None
    pal_exemption: Optional[str] = None
    birth_year: Optional[int] = None

    class Config:
        from_attributes = True


class ProfileUpdateRequest(BaseModel):
    """Profile update request."""
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    education_level: Optional[str] = None  # bachelor, master, phd
    field_of_study: Optional[str] = None
    gpa: Optional[float] = None
    test_scores: Optional[Dict[str, Any]] = None  # {gre: {verbal: 160, quant: 170}, toefl: 110}
    work_experience: Optional[int] = None
    target_countries: Optional[Dict[str, Any]] = None
    target_universities: Optional[Dict[str, Any]] = None
    preferred_fields: Optional[list[str]] = None
    intake_periods: Optional[list[str]] = None
    tuition_fee_range: Optional[Dict[str, Any]] = None
    # Study permit readiness check: the student's own figures, compared with ircc_rules.yaml
    family_members: Optional[int] = Field(default=None, ge=1, le=20)
    first_year_tuition_cad: Optional[float] = Field(default=None, ge=0, le=1_000_000)
    transport_cad: Optional[float] = Field(default=None, ge=0, le=100_000)
    funds_available_cad: Optional[float] = Field(default=None, ge=0, le=100_000_000)
    study_province: Optional[str] = None
    school_type: Optional[Literal["public", "private"]] = None
    has_pal: Optional[bool] = None
    has_loa: Optional[bool] = None
    pal_exemption: Optional[str] = None
    birth_year: Optional[int] = None

    @field_validator("study_province")
    @classmethod
    def _province(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        code = value.strip().upper()
        if code not in PROVINCES:
            raise ValueError(f"study_province must be one of {', '.join(PROVINCES)}")
        return code

    @field_validator("pal_exemption")
    @classmethod
    def _exemption(cls, value: Optional[str]) -> Optional[str]:
        """Only an exemption the verified rules list (provincial_attestation_letter.exemptions)."""
        if value is None:
            return None
        from app.services.readiness import pal_exemptions

        if value not in pal_exemptions():
            raise ValueError("pal_exemption must be one of the exemptions in ircc_rules.yaml")
        return value

    @field_validator("birth_year")
    @classmethod
    def _birth_year(cls, value: Optional[int]) -> Optional[int]:
        if value is not None and not (date.today().year - 120 <= value <= date.today().year):
            raise ValueError("birth_year is not a plausible year")
        return value


class NotificationPreferencesRequest(BaseModel):
    """Notification preferences update."""
    push: bool = True
    email: bool = True
    sms: bool = False
