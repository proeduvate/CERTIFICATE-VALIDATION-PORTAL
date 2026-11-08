from datetime import datetime
from sqlalchemy import Column, Integer, String, Date, DateTime, ForeignKey, Text
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.db.base_class import Base


class OnboardingSubmission(Base):
    __tablename__ = "onboarding_submissions"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    email = Column(String(100), nullable=False, index=True)
    mobile = Column(String(50), nullable=False)
    dob = Column(Date, nullable=True)
    college = Column(String(200), nullable=False)
    department = Column(String(100), nullable=False)
    year = Column(String(20), nullable=False)  # Number, e.g. "1", "2", "3", "4"
    location = Column(String(100), nullable=True)
    linkedin = Column(String(255), nullable=True)
    github = Column(String(255), nullable=True)

    # Status: pending (waiting in admin bin) | onboarded (added to interns) | rejected
    status = Column(String(50), default="pending", nullable=False, index=True)
    notes = Column(Text, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
    onboarded_at = Column(DateTime(timezone=True), nullable=True)
    onboarded_intern_id = Column(Integer, ForeignKey("interns.id", ondelete="SET NULL"), nullable=True)

    onboarded_intern = relationship("Intern", foreign_keys=[onboarded_intern_id])
