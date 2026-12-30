from datetime import datetime, timezone

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, String, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def now():
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    type_annotation_map = {datetime: DateTime(timezone=True)}


class Verification(Base):
    __tablename__ = "verifications"

    id: Mapped[int] = mapped_column(primary_key=True)
    guild_id: Mapped[int] = mapped_column(BigInteger)
    user_id: Mapped[int] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(10), default="pending")  # pending, approved, denied
    requested_at: Mapped[datetime] = mapped_column(default=now)
    decided_at: Mapped[datetime | None]
    decided_by: Mapped[int | None] = mapped_column(BigInteger)

    __table_args__ = (
        Index("uq_verification_member", "guild_id", "user_id", unique=True),
    )


class Farm(Base):
    __tablename__ = "farms"

    id: Mapped[int] = mapped_column(primary_key=True)
    guild_id: Mapped[int] = mapped_column(BigInteger)
    name: Mapped[str] = mapped_column(String(50))
    created_at: Mapped[datetime] = mapped_column(default=now)
    created_by: Mapped[int] = mapped_column(BigInteger)
    closed_at: Mapped[datetime | None]
    closed_by: Mapped[int | None] = mapped_column(BigInteger)

    __table_args__ = (
        Index("uq_active_farm_name", "guild_id", text("lower(name)"), unique=True,
              postgresql_where=text("closed_at IS NULL")),
    )


class Employment(Base):
    """One stint at a farm. Rows are ended, never deleted, so history is kept."""

    __tablename__ = "employments"

    id: Mapped[int] = mapped_column(primary_key=True)
    farm_id: Mapped[int] = mapped_column(ForeignKey("farms.id"), index=True)
    guild_id: Mapped[int] = mapped_column(BigInteger)
    user_id: Mapped[int] = mapped_column(BigInteger)
    position: Mapped[str] = mapped_column(String(20))  # manager, worker, senior, contractor
    division: Mapped[str | None] = mapped_column(String(20))
    started_at: Mapped[datetime] = mapped_column(default=now)
    started_by: Mapped[int] = mapped_column(BigInteger)
    ended_at: Mapped[datetime | None]
    ended_by: Mapped[int | None] = mapped_column(BigInteger)

    __table_args__ = (
        # One current farm per member, and one current manager per farm.
        Index("uq_current_employment", "guild_id", "user_id", unique=True,
              postgresql_where=text("ended_at IS NULL")),
        Index("uq_current_manager", "farm_id", unique=True,
              postgresql_where=text("ended_at IS NULL AND position = 'manager'")),
    )


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    guild_id: Mapped[int] = mapped_column(BigInteger, index=True)
    at: Mapped[datetime] = mapped_column(default=now)
    actor_id: Mapped[int] = mapped_column(BigInteger)
    action: Mapped[str] = mapped_column(String(40))
    target_id: Mapped[int | None] = mapped_column(BigInteger)
    farm_id: Mapped[int | None] = mapped_column(ForeignKey("farms.id"))
    detail: Mapped[str | None] = mapped_column(String(200))
