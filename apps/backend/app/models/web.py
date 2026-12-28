from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, Float, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin


class WebResource(TimestampMixin, Base):
    __tablename__ = "web_resources"

    id: Mapped[int] = mapped_column(primary_key=True)
    url: Mapped[str] = mapped_column(Text, unique=True)
    title: Mapped[str] = mapped_column(String(400))
    excerpt: Mapped[str] = mapped_column(Text, default="")
    source_name: Mapped[str] = mapped_column(String(120), default="网页来源")
    source_domain: Mapped[str] = mapped_column(String(180), index=True)
    source_type: Mapped[str] = mapped_column(String(60), index=True)
    official: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    safety_status: Mapped[str] = mapped_column(String(40), default="pending", index=True)
    verification_status: Mapped[str] = mapped_column(String(50), default="discovery_only", index=True)
    credibility_score: Mapped[float] = mapped_column(Float, default=0.0)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    content_hash: Mapped[str] = mapped_column(String(128))
    search_query: Mapped[str] = mapped_column(String(300), default="")
    intent: Mapped[str] = mapped_column(String(40), default="general")
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
