from typing import Optional, Dict, Any, TYPE_CHECKING
from sqlmodel import SQLModel, Field, Relationship, JSON, Column

if TYPE_CHECKING:
    from app.models.user import User


class Profile(SQLModel, table=True):
    """User profile with educational background and preferences."""
    
    __tablename__ = "profiles"
    
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", unique=True, index=True)
    
    # Personal info
    first_name: Optional[str] = Field(default=None, max_length=100)
    last_name: Optional[str] = Field(default=None, max_length=100)
    
    # Education
    education_level: Optional[str] = Field(default=None, max_length=50)  # bachelor, master, phd
    field_of_study: Optional[str] = Field(default=None, max_length=200)
    gpa: Optional[float] = Field(default=None)
    
    # Test scores (JSON: {gre: {verbal: 160, quant: 170}, toefl: 110})
    test_scores: Optional[Dict[str, Any]] = Field(default=None, sa_column=Column(JSON))
    
    # Work experience (years)
    work_experience: Optional[int] = Field(default=None)
    
    # Target countries and universities (JSON arrays)
    target_countries: Optional[Dict[str, Any]] = Field(default=None, sa_column=Column(JSON))
    target_universities: Optional[Dict[str, Any]] = Field(default=None, sa_column=Column(JSON))
    
    # Preference fields
    preferred_fields: Optional[list] = Field(default=None, sa_column=Column(JSON))
    intake_periods: Optional[list] = Field(default=None, sa_column=Column(JSON))
    tuition_fee_range: Optional[Dict[str, Any]] = Field(default=None, sa_column=Column(JSON))

    # Study permit readiness check (migration 017; app/services/readiness.py)
    family_members: Optional[int] = Field(default=None)            # coming to Canada, the student included
    first_year_tuition_cad: Optional[float] = Field(default=None)
    transport_cad: Optional[float] = Field(default=None)
    funds_available_cad: Optional[float] = Field(default=None)
    study_province: Optional[str] = Field(default=None, max_length=2)
    school_type: Optional[str] = Field(default=None, max_length=10)  # public | private
    has_pal: Optional[bool] = Field(default=None)
    has_loa: Optional[bool] = Field(default=None)                  # migration 019
    pal_exemption: Optional[str] = Field(default=None, max_length=80)
    birth_year: Optional[int] = Field(default=None)

    # Notification preferences (JSON)
    notification_preferences: Optional[Dict[str, Any]] = Field(
        default={"push": True, "email": True, "sms": False},
        sa_column=Column(JSON)
    )
    
    # Relationships
    user: "User" = Relationship(back_populates="profile")
