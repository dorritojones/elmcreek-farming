from datetime import datetime, timezone

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, String, text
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


class FarmAccount(Base):
    __tablename__ = "farm_accounts"

    farm_id: Mapped[int] = mapped_column(ForeignKey("farms.id"), primary_key=True)
    balance: Mapped[int] = mapped_column(BigInteger, default=0)

    __table_args__ = (CheckConstraint("balance >= 0", name="ck_balance_not_negative"),)


class Transaction(Base):
    """Append-only. Money comes from nowhere (deposit), goes nowhere (withdraw)
    or moves between farms (transfer)."""

    __tablename__ = "transactions"

    id: Mapped[int] = mapped_column(primary_key=True)
    guild_id: Mapped[int] = mapped_column(BigInteger)
    kind: Mapped[str] = mapped_column(String(10))
    from_farm_id: Mapped[int | None] = mapped_column(ForeignKey("farms.id"), index=True)
    to_farm_id: Mapped[int | None] = mapped_column(ForeignKey("farms.id"), index=True)
    amount: Mapped[int] = mapped_column(BigInteger)
    reason: Mapped[str] = mapped_column(String(200))
    actor_id: Mapped[int] = mapped_column(BigInteger)
    at: Mapped[datetime] = mapped_column(default=now)
    request_id: Mapped[int] = mapped_column(BigInteger, unique=True)  # one per Discord command

    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_amount_positive"),
        CheckConstraint("from_farm_id IS NOT NULL OR to_farm_id IS NOT NULL",
                        name="ck_has_a_farm"),
    )


class Equipment(Base):
    __tablename__ = "equipment"

    id: Mapped[int] = mapped_column(primary_key=True)
    guild_id: Mapped[int] = mapped_column(BigInteger)
    farm_id: Mapped[int] = mapped_column(ForeignKey("farms.id"), index=True)
    name: Mapped[str] = mapped_column(String(60))
    kind: Mapped[str] = mapped_column(String(30))
    operator_id: Mapped[int | None] = mapped_column(BigInteger)
    purchase_value: Mapped[int] = mapped_column(BigInteger)
    condition: Mapped[str] = mapped_column(String(10))
    registered_at: Mapped[datetime] = mapped_column(default=now)
    registered_by: Mapped[int] = mapped_column(BigInteger)
    retired_at: Mapped[datetime | None]
    retired_by: Mapped[int | None] = mapped_column(BigInteger)

    __table_args__ = (CheckConstraint("purchase_value >= 0", name="ck_value_not_negative"),)


class EquipmentOwnership(Base):
    __tablename__ = "equipment_ownership"

    id: Mapped[int] = mapped_column(primary_key=True)
    equipment_id: Mapped[int] = mapped_column(ForeignKey("equipment.id"), index=True)
    farm_id: Mapped[int] = mapped_column(ForeignKey("farms.id"))
    started_at: Mapped[datetime] = mapped_column(default=now)
    started_by: Mapped[int] = mapped_column(BigInteger)
    ended_at: Mapped[datetime | None]
    ended_by: Mapped[int | None] = mapped_column(BigInteger)

    __table_args__ = (
        Index("uq_current_owner", "equipment_id", unique=True,
              postgresql_where=text("ended_at IS NULL")),
    )


class ProductionReport(Base):
    """Append-only. Positive quantities were produced, negative ones removed
    from stock. A farm's stock is the sum."""

    __tablename__ = "production_reports"

    id: Mapped[int] = mapped_column(primary_key=True)
    guild_id: Mapped[int] = mapped_column(BigInteger)
    farm_id: Mapped[int] = mapped_column(ForeignKey("farms.id"), index=True)
    site: Mapped[str] = mapped_column(String(10))
    material: Mapped[str] = mapped_column(String(40))
    quantity: Mapped[int] = mapped_column(BigInteger)
    note: Mapped[str | None] = mapped_column(String(200))
    actor_id: Mapped[int] = mapped_column(BigInteger)
    at: Mapped[datetime] = mapped_column(default=now)
    request_id: Mapped[int] = mapped_column(BigInteger, unique=True)

    __table_args__ = (CheckConstraint("quantity <> 0", name="ck_quantity_not_zero"),)


class Contract(Base):
    """A job one farm pays another to do: open -> accepted -> completed -> paid,
    or cancelled."""

    __tablename__ = "contracts"

    id: Mapped[int] = mapped_column(primary_key=True)
    guild_id: Mapped[int] = mapped_column(BigInteger)
    client_farm_id: Mapped[int] = mapped_column(ForeignKey("farms.id"), index=True)
    # Set on creation to offer it to one farm, otherwise on acceptance.
    contractor_farm_id: Mapped[int | None] = mapped_column(ForeignKey("farms.id"), index=True)
    title: Mapped[str] = mapped_column(String(80))
    details: Mapped[str | None] = mapped_column(String(500))
    amount: Mapped[int] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(10), default="open")
    created_at: Mapped[datetime] = mapped_column(default=now)
    created_by: Mapped[int] = mapped_column(BigInteger)
    accepted_at: Mapped[datetime | None]
    accepted_by: Mapped[int | None] = mapped_column(BigInteger)
    completed_at: Mapped[datetime | None]
    completed_by: Mapped[int | None] = mapped_column(BigInteger)
    worker_id: Mapped[int | None] = mapped_column(BigInteger, index=True)  # who did the job
    closed_at: Mapped[datetime | None]  # paid or cancelled
    closed_by: Mapped[int | None] = mapped_column(BigInteger)
    transaction_id: Mapped[int | None] = mapped_column(ForeignKey("transactions.id"), unique=True)

    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_contract_amount_positive"),
        CheckConstraint("contractor_farm_id <> client_farm_id", name="ck_two_farms"),
        CheckConstraint("status IN ('open','accepted','completed','paid','cancelled')",
                        name="ck_contract_status"),
    )


class Promotion(Base):
    """A proposed move from Farm Worker to Senior Operator, for the manager to decide."""

    __tablename__ = "promotions"

    id: Mapped[int] = mapped_column(primary_key=True)
    guild_id: Mapped[int] = mapped_column(BigInteger)
    farm_id: Mapped[int] = mapped_column(ForeignKey("farms.id"), index=True)
    user_id: Mapped[int] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(10), default="pending")
    days: Mapped[int]
    jobs: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(default=now)
    decided_at: Mapped[datetime | None]
    decided_by: Mapped[int | None] = mapped_column(BigInteger)

    __table_args__ = (
        Index("uq_pending_promotion", "guild_id", "user_id", unique=True,
              postgresql_where=text("status = 'pending'")),
    )


class Restriction(Base):
    """A disciplinary restriction. It blocks promotion until lifted."""

    __tablename__ = "restrictions"

    id: Mapped[int] = mapped_column(primary_key=True)
    guild_id: Mapped[int] = mapped_column(BigInteger)
    user_id: Mapped[int] = mapped_column(BigInteger)
    reason: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(default=now)
    created_by: Mapped[int] = mapped_column(BigInteger)
    lifted_at: Mapped[datetime | None]
    lifted_by: Mapped[int | None] = mapped_column(BigInteger)

    __table_args__ = (
        Index("uq_active_restriction", "guild_id", "user_id", unique=True,
              postgresql_where=text("lifted_at IS NULL")),
    )


class GuildSettings(Base):
    """Per Discord server configuration."""

    __tablename__ = "guild_settings"

    guild_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    dedicated: Mapped[bool] = mapped_column(default=False)
    # Contains the feed's access code, so never show or log it.
    stats_url: Mapped[str | None] = mapped_column(String(300))
    farm_name: Mapped[str | None] = mapped_column(String(30))
    quarry_name: Mapped[str | None] = mapped_column(String(30))
    updated_at: Mapped[datetime] = mapped_column(default=now)
    updated_by: Mapped[int] = mapped_column(BigInteger)
