from datetime import datetime, timezone
from sqlalchemy import Column, String, DateTime
from app.db.base_class import Base


class CacheVersionToken(Base):
    __tablename__ = "cache_version_tokens"

    key = Column(String(120), primary_key=True, index=True)
    version_token = Column(String(64), nullable=False)
    updated_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
