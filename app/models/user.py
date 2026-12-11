from datetime import date

from sqlalchemy import Boolean, CheckConstraint, Date, Index, Integer, String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.models.enums import UserRole, pg_enum


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "users"

    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    phone: Mapped[str | None] = mapped_column(String(20), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(
        pg_enum(UserRole, "user_role"), nullable=False, server_default=UserRole.CITIZEN.value
    )
    wilaya: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    commune: Mapped[str | None] = mapped_column(String(100))
    avatar_url: Mapped[str | None] = mapped_column(String(500))

    total_points: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"), index=True)
    monthly_points: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0"), index=True
    )
    # First day (Africa/Algiers) of the month that `monthly_points` belongs to.
    # Monthly points from a previous month are treated as 0 (lazy monthly reset).
    monthly_points_period: Mapped[date | None] = mapped_column(Date)

    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))

    __table_args__ = (
        CheckConstraint("total_points >= 0", name="total_points_non_negative"),
        CheckConstraint("monthly_points >= 0", name="monthly_points_non_negative"),
        Index("ix_users_wilaya_total_points", "wilaya", "total_points"),
        Index("ix_users_period_monthly_points", "monthly_points_period", "monthly_points"),
    )
