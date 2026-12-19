from sqlalchemy import Column, Integer, String, Date, Float, LargeBinary, Boolean, Index
from sqlalchemy.orm import relationship
from app.db.base_class import Base


class Intern(Base):
    __tablename__ = "interns"

    __table_args__ = (
        Index("ix_interns_status", "status"),
        Index("ix_interns_verification_status", "verification_status"),
        Index("ix_interns_submission_status", "submission_status"),
        Index("ix_interns_department", "department"),
        Index("ix_interns_mentor", "mentor"),
    )

    id = Column(Integer, primary_key=True, index=True)

    # Existing fields
    name = Column(String(100), nullable=False)
    email = Column(String(100), unique=True, nullable=False)
    department = Column(String(100), nullable=False)
    college = Column(String(100), nullable=False)

    # Identity tab
    intern_id = Column(String(100), unique=True)
    internship_role = Column(String(100))
    referral_person = Column(String(100))
    dob = Column(Date)
    linkedin = Column(String(255))
    github = Column(String(255))
    year = Column(String(100))
    whatsapp_group = Column(String(100))
    location = Column(String(100))
    mobile = Column(String(50), nullable=True)

    # Internship tab

    mode = Column(String(100))
    domain = Column(String(100))
    mentor = Column(String(500))
    organization = Column(String(100))
    start_date = Column(Date)
    end_date = Column(Date)
    duration = Column(String(100))
    status = Column(String(100))

    # Extension tracking
    is_extended = Column(Boolean, default=False, nullable=False)
    original_end_date = Column(Date, nullable=True)
    extension_reason = Column(String(500), nullable=True)
    extension_date = Column(Date, nullable=True)
    extension_duration = Column(String(100), nullable=True)

    # work tab
    work_year = Column(String(100))
    work_domain = Column(String(100))
    responsibilities = Column(String(500))
    work_information = Column(String(1000))

    # attendance tab

    present_days = Column(Integer)
    absent_days = Column(Integer)
    leave_days = Column(Integer)
    working_days = Column(Integer)
    holidays = Column(Integer)
    attendance_percentage = Column(Float)

    # document tab
    # The first four are what public verification exposes: offer letter (OL),
    # acknowledgement letter (AL), terms and conditions (TC), and the letter of
    # recommendation (LOR), which is optional.
    offer_letter = Column(String(255))
    offer_letter_data = Column(LargeBinary, nullable=True)
    offer_letter_mime = Column(String(100), nullable=True)

    acknowledgement_letter = Column(String(255))
    acknowledgement_letter_data = Column(LargeBinary, nullable=True)
    acknowledgement_letter_mime = Column(String(100), nullable=True)

    terms_conditions = Column(String(255))
    terms_conditions_data = Column(LargeBinary, nullable=True)
    terms_conditions_mime = Column(String(100), nullable=True)

    lor = Column(String(255))
    lor_data = Column(LargeBinary, nullable=True)
    lor_mime = Column(String(100), nullable=True)

    completion_letter = Column(String(255))
    completion_letter_data = Column(LargeBinary, nullable=True)
    completion_letter_mime = Column(String(100), nullable=True)

    certificate = Column(String(255))
    certificate_data = Column(LargeBinary, nullable=True)
    certificate_mime = Column(String(100), nullable=True)

    resume = Column(String(255))
    resume_data = Column(LargeBinary, nullable=True)
    resume_mime = Column(String(100), nullable=True)

    # Document collection & feedback
    intern_photo = Column(String(255), nullable=True)
    intern_photo_data = Column(LargeBinary, nullable=True)
    intern_photo_mime = Column(String(100), nullable=True)

    internship_document = Column(String(255), nullable=True)
    internship_document_data = Column(LargeBinary, nullable=True)
    internship_document_mime = Column(String(100), nullable=True)

    mentor_feedback = Column(String(1000), nullable=True)
    training_feedback = Column(String(1000), nullable=True)
    experience_feedback = Column(String(1000), nullable=True)
    rating = Column(Integer, nullable=True)

    submission_status = Column(String(100), default="Pending to receive")


    # verification tab
    verification_status = Column(String(100))
    verified_by = Column(String(100))
    verification_date = Column(Date)
    remarks = Column(String(500))

    # Credential issuance preferences
    lor_skipped = Column(Boolean, default=False, nullable=False, server_default="false")

    # Relationships
    certificates = relationship(
        "Certificate",
        back_populates="intern",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    documents = relationship(
        "Document",
        back_populates="intern",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    lors = relationship(
        "LOR",
        back_populates="intern",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    @property
    def has_certificate(self) -> bool:
        return bool(self.certificates) or bool(self.certificate)

    @property
    def certificate_id(self) -> int | None:
        if self.certificates:
            return self.certificates[0].id
        return None

    @property
    def certificate_number(self) -> str | None:
        if self.certificates:
            return self.certificates[0].certificate_number
        return self.certificate

    @property
    def is_certificate_frozen(self) -> bool:
        if self.certificates:
            return bool(self.certificates[0].is_frozen)
        return False

    @property
    def has_lor(self) -> bool:
        return bool(self.lors) or bool(self.lor)

    @property
    def lor_id(self) -> int | None:
        if self.lors:
            return self.lors[0].id
        return None

    @property
    def lor_reference(self) -> str | None:
        if self.lors:
            return self.lors[0].reference_number
        return self.lor

    @property
    def is_lor_frozen(self) -> bool:
        if self.lors:
            return bool(self.lors[0].is_frozen)
        return False

