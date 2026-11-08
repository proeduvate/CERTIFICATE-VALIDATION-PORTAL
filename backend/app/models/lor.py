from sqlalchemy import Column, Integer, String, Date, ForeignKey, LargeBinary, Boolean, Text
from sqlalchemy.orm import relationship

from app.db.base_class import Base


class LOR(Base):
    __tablename__ = "lors"

    id = Column(Integer, primary_key=True, index=True)

    intern_id = Column(
        Integer,
        ForeignKey("interns.id", ondelete="CASCADE"),
        nullable=False,
    )

    issue_date = Column(Date)
    issued_by = Column(String(100))
    status = Column(String(50))
    file_path = Column(String(255))

    reference_number = Column(String(100), nullable=True)
    recipient_name = Column(String(255), nullable=True)
    salutation = Column(String(255), nullable=True)
    paragraph1 = Column(Text, nullable=True)
    paragraph2 = Column(Text, nullable=True)
    paragraph3 = Column(Text, nullable=True)
    paragraph4 = Column(Text, nullable=True)

    image_data = Column(LargeBinary, nullable=True)
    file_data = Column(LargeBinary, nullable=True)
    file_mime_type = Column(String(100), nullable=True)
    file_name = Column(String(255), nullable=True)

    is_frozen = Column(Boolean, default=False, nullable=False)

    intern = relationship("Intern", back_populates="lors")