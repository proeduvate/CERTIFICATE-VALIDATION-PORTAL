from datetime import date, datetime
from typing import Optional
from pydantic import BaseModel, Field, EmailStr


class OnboardingSubmitRequest(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: EmailStr = Field(max_length=100)
    mobile: str = Field(min_length=5, max_length=50)
    dob: Optional[date] = None
    college: str = Field(min_length=2, max_length=200)
    department: str = Field(min_length=2, max_length=100)
    year: str = Field(min_length=1, max_length=20)  # e.g. "2" for 2nd year
    location: Optional[str] = Field(default=None, max_length=100)
    linkedin: Optional[str] = Field(default=None, max_length=255)
    github: Optional[str] = Field(default=None, max_length=255)


class OnboardingSubmissionResponse(BaseModel):
    id: int
    name: str
    email: str
    mobile: str
    dob: Optional[date] = None
    college: str
    department: str
    year: str
    location: Optional[str] = None
    linkedin: Optional[str] = None
    github: Optional[str] = None
    status: str
    notes: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    onboarded_at: Optional[datetime] = None
    onboarded_intern_id: Optional[int] = None

    model_config = {"from_attributes": True}


class OnboardingCompleteRequest(BaseModel):
    # Candidate details (pre-filled, admin can review / adjust)
    name: Optional[str] = Field(default=None, min_length=2, max_length=100)
    email: Optional[EmailStr] = Field(default=None, max_length=100)
    mobile: Optional[str] = Field(default=None, max_length=50)
    dob: Optional[date] = None
    college: Optional[str] = Field(default=None, max_length=200)
    department: Optional[str] = Field(default=None, max_length=100)
    year: Optional[str] = Field(default=None, max_length=20)
    location: Optional[str] = Field(default=None, max_length=100)
    linkedin: Optional[str] = Field(default=None, max_length=255)
    github: Optional[str] = Field(default=None, max_length=255)

    # Organizational fields filled by admin
    intern_id: str = Field(min_length=2, max_length=100)
    referral_person: Optional[str] = Field(default=None, max_length=100)
    organization: str = Field(default="ProEduvate", max_length=100)
    internship_role: str = Field(min_length=2, max_length=100)
    domain: str = Field(min_length=2, max_length=100)
    mentor: Optional[str] = Field(default=None, max_length=500)
    mode: str = Field(default="Online", max_length=100)
    status: str = Field(default="Active", max_length=100)
    start_date: date
    end_date: date
    duration: str = Field(min_length=1, max_length=100)
    responsibilities: Optional[str] = Field(default=None, max_length=500)
    work_information: Optional[str] = Field(default=None, max_length=1000)


class OnboardingStatsResponse(BaseModel):
    pending: int = 0
    onboarded: int = 0
    rejected: int = 0
    total: int = 0
