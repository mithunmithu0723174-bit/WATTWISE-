"""SQLAlchemy ORM models matching WattWise database schema (SQLite & PostgreSQL)."""

from __future__ import annotations

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.db import Base, utcnow


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False, default="shop_owner")
    preferred_lang: Mapped[str] = mapped_column(String(8), nullable=False, default="en")
    failed_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    locked_until: Mapped[DateTime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[DateTime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    sessions = relationship("SessionRecord", back_populates="user", cascade="all, delete-orphan")
    shops = relationship("Shop", back_populates="owner", cascade="all, delete-orphan")


class SessionRecord(Base):
    __tablename__ = "sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    session_token_hash: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    csrf_token_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    expires_at: Mapped[DateTime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[DateTime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[DateTime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    user = relationship("User", back_populates="sessions")


class Shop(Base):
    __tablename__ = "shops"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False, default="My Shop")
    business_type: Mapped[str] = mapped_column(String(100), nullable=False, default="Kirana / Grocery")
    district: Mapped[str] = mapped_column(String(80), nullable=False, default="Bengaluru Urban")
    escom: Mapped[str] = mapped_column(String(24), nullable=False, default="BESCOM")
    tariff_category: Mapped[str] = mapped_column(String(24), nullable=False, default="LT-3(a)")
    sanctioned_load_kw: Mapped[float] = mapped_column(Float, nullable=False, default=5.0)
    open_hours_per_day: Mapped[float] = mapped_column(Float, nullable=False, default=14.0)
    operating_days: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    roof_area_m2: Mapped[float] = mapped_column(Float, nullable=False, default=29.73)
    created_at: Mapped[DateTime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    owner = relationship("User", back_populates="shops")
    appliances = relationship("Appliance", back_populates="shop", cascade="all, delete-orphan", order_by="Appliance.sort_order")
    bills = relationship("Bill", back_populates="shop", cascade="all, delete-orphan", order_by="Bill.billing_month.desc()")
    audit_runs = relationship("AuditRun", back_populates="shop", cascade="all, delete-orphan")


class Appliance(Base):
    __tablename__ = "appliances"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    shop_id: Mapped[int] = mapped_column(Integer, ForeignKey("shops.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    watts: Mapped[float] = mapped_column(Float, nullable=False, default=100.0)
    qty: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    hours_per_day: Mapped[float] = mapped_column(Float, nullable=False, default=8.0)
    peak_hours: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    after_hours: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    category: Mapped[str] = mapped_column(String(64), nullable=False, default="Other")
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    shop = relationship("Shop", back_populates="appliances")


class TariffSchedule(Base):
    __tablename__ = "tariff_schedules"
    __table_args__ = (UniqueConstraint("escom", "category", "effective_date", name="uq_tariff_escom_cat_eff"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    escom: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(24), nullable=False, default="LT-3(a)")
    effective_date: Mapped[str] = mapped_column(String(20), nullable=False)
    last_checked_date: Mapped[str] = mapped_column(String(20), nullable=False)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    verification_status: Mapped[str] = mapped_column(String(24), nullable=False, default="verified")
    energy_rate_inr: Mapped[float] = mapped_column(Float, nullable=False)
    fixed_charge_per_kw_inr: Mapped[float] = mapped_column(Float, nullable=False)
    electricity_tax_pct: Mapped[float] = mapped_column(Float, nullable=False, default=9.0)
    pg_surcharge_inr: Mapped[float] = mapped_column(Float, nullable=False, default=0.35)
    tod_allowed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")


class MonthlyFppcaRate(Base):
    __tablename__ = "monthly_fppca_rates"
    __table_args__ = (UniqueConstraint("escom", "billing_month", name="uq_fppca_escom_month"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    escom: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    billing_month: Mapped[str] = mapped_column(String(16), nullable=False)
    fppca_inr_per_kwh: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    source_url: Mapped[str] = mapped_column(Text, nullable=False, default="")
    effective_date: Mapped[str] = mapped_column(String(20), nullable=False, default="")
    last_checked_date: Mapped[str] = mapped_column(String(20), nullable=False, default="")
    verification_status: Mapped[str] = mapped_column(String(24), nullable=False, default="unverified")


class Bill(Base):
    __tablename__ = "bills"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    shop_id: Mapped[int] = mapped_column(Integer, ForeignKey("shops.id", ondelete="CASCADE"), nullable=False, index=True)
    billing_month: Mapped[str] = mapped_column(String(16), nullable=False)
    units_kwh: Mapped[float] = mapped_column(Float, nullable=False)
    total_bill_inr: Mapped[float] = mapped_column(Float, nullable=False)
    energy_charge_inr: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    fixed_charge_inr: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    fppca_inr: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    pg_surcharge_inr: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    tax_inr: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    other_adjustments_inr: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    source: Mapped[str] = mapped_column(String(24), nullable=False, default="manual")
    ocr_confirmed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    consent_recorded_at: Mapped[DateTime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[DateTime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    shop = relationship("Shop", back_populates="bills")


class AuditRun(Base):
    __tablename__ = "audit_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    shop_id: Mapped[int] = mapped_column(Integer, ForeignKey("shops.id", ondelete="CASCADE"), nullable=False, index=True)
    bill_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("bills.id", ondelete="SET NULL"), nullable=True)
    audit_result_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[DateTime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    shop = relationship("Shop", back_populates="audit_runs")


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    shop_id: Mapped[int] = mapped_column(Integer, ForeignKey("shops.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(24), nullable=False)
    lang: Mapped[str] = mapped_column(String(8), nullable=False, default="en")
    content: Mapped[str] = mapped_column(Text, nullable=False)
    tool_calls_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    created_at: Mapped[DateTime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class AiUsageQuota(Base):
    __tablename__ = "ai_usage_quotas"
    __table_args__ = (UniqueConstraint("user_id", "usage_date", name="uq_ai_quota_user_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    usage_date: Mapped[str] = mapped_column(String(16), nullable=False)
    request_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tokens_used: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    actor_user_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    target_type: Mapped[str] = mapped_column(String(48), nullable=False, default="")
    target_id: Mapped[str] = mapped_column(String(48), nullable=False, default="")
    ip_address: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    details_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    created_at: Mapped[DateTime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
