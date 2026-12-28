from typing import Any

from sqlalchemy import Boolean, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin


class User(TimestampMixin, Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    nickname: Mapped[str] = mapped_column(String(80), nullable=False)
    demo_mode: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    goal: Mapped["UserGoal | None"] = relationship(back_populates="user", uselist=False)


class UserGoal(TimestampMixin, Base):
    __tablename__ = "user_goals"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), unique=True)
    exam_year: Mapped[int] = mapped_column(Integer, default=2027)
    target_major: Mapped[str] = mapped_column(String(120), default="计算机技术")
    target_regions_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    risk_preference: Mapped[str] = mapped_column(String(30), default="均衡")
    daily_study_hours: Mapped[float] = mapped_column(Float, default=5.0)
    expected_score: Mapped[int] = mapped_column(Integer, default=330)
    target_school_program_id: Mapped[int | None] = mapped_column(nullable=True)
    user: Mapped[User] = relationship(back_populates="goal")


class AppSetting(TimestampMixin, Base):
    __tablename__ = "app_settings"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    value_json: Mapped[Any] = mapped_column(JSON, nullable=False)
    encrypted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class Notification(TimestampMixin, Base):
    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    type: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(160))
    content: Mapped[str] = mapped_column(Text)
    target_route: Mapped[str] = mapped_column(String(240), default="/dashboard")
    read: Mapped[bool] = mapped_column(Boolean, default=False)

