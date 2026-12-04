"""Database engine, session management, and reference tariff seeding (SQLite / PostgreSQL)."""

from __future__ import annotations

from collections.abc import Generator
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from backend.config import normalize_database_url
from calc.tariffs import ESCOM_CODES, load_karnataka_tariff_data


class Base(DeclarativeBase):
    """Base declarative class for all WattWise ORM models."""


def _set_sqlite_pragma(dbapi_conn: Any, _connection_record: Any) -> None:
    cursor = dbapi_conn.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def create_db_engine(database_url: str | None = None) -> Engine:
    url = normalize_database_url(database_url)
    kwargs: dict[str, Any] = {"future": True, "pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    eng = create_engine(url, **kwargs)
    if url.startswith("sqlite"):
        event.listen(eng, "connect", _set_sqlite_pragma)
    return eng


engine: Engine = create_db_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def configure_database(database_url: str) -> Engine:
    """Rebind module engine/sessionmaker (useful in isolated tests or custom DB configs)."""
    global engine, SessionLocal
    engine = create_db_engine(database_url)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    return engine


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped SQLAlchemy Session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def seed_reference_tariffs(db: Session) -> None:
    """Idempotently populate tariff_schedules and monthly_fppca_rates from data/tariffs.json."""
    from backend.models import MonthlyFppcaRate, TariffSchedule

    ka = load_karnataka_tariff_data()
    lt3_fy = ka.get("lt3a_by_fy", {})
    escoms = ka.get("escoms", {})
    tax_pct = float(ka.get("electricity_tax", {}).get("rate_pct", 9.0))
    checked = str(ka.get("last_checked_date", "2026-12-04"))
    tod_allowed = bool(ka.get("tod_applicable", False))

    existing_schedules = {
        (row.escom, row.category, row.effective_date): row
        for row in db.query(TariffSchedule).all()
    }
    for fy_key, fy_cfg in lt3_fy.items():
        eff = str(fy_cfg.get("effective_date") or fy_cfg.get("effective_from") or "2026-04-01")
        src = str(fy_cfg.get("source_url", "https://kerc.karnataka.gov.in/"))
        for escom in ESCOM_CODES:
            sched_key = (escom, "LT-3(a)", eff)
            if sched_key in existing_schedules:
                continue
            row = TariffSchedule(
                escom=escom,
                category="LT-3(a)",
                effective_date=eff,
                last_checked_date=checked,
                source_url=src,
                verification_status=str(fy_cfg.get("verification_status", "verified")),
                energy_rate_inr=float(fy_cfg["energy_charge_inr_per_kwh"]),
                fixed_charge_per_kw_inr=float(fy_cfg["fixed_charge_inr_per_kw"]),
                electricity_tax_pct=tax_pct,
                pg_surcharge_inr=float(fy_cfg["pg_surcharge_inr_per_kwh"]),
                tod_allowed=tod_allowed,
                notes=f"{fy_key}: {fy_cfg.get('notes', 'KERC Order')}",
            )
            db.add(row)
            existing_schedules[sched_key] = row

    existing_fppca = {
        (row.escom, row.billing_month): row
        for row in db.query(MonthlyFppcaRate).all()
    }
    for escom in ESCOM_CODES:
        es_cfg = escoms.get(escom, {})
        monthly_map = es_cfg.get("fppca_monthly_inr_per_kwh", {}) or {}
        for bmonth, meta in monthly_map.items():
            if (escom, bmonth) in existing_fppca:
                continue
            db.add(
                MonthlyFppcaRate(
                    escom=escom,
                    billing_month=bmonth,
                    fppca_inr_per_kwh=float(meta["rate_inr_per_kwh"]),
                    source_url=str(meta.get("source_url", es_cfg.get("website", ""))),
                    effective_date=str(meta.get("effective_date", f"{bmonth}-01")),
                    last_checked_date=str(meta.get("last_checked_date", checked)),
                    verification_status=str(meta.get("verification_status", "verified")),
                )
            )

    db.commit()


def init_db(target_engine: Engine | None = None) -> None:
    """Create all Phase 2 tables and seed Karnataka KERC tariff schedules."""
    import backend.models  # noqa: F401 - ensures metadata registration

    eng = target_engine or engine
    Base.metadata.create_all(bind=eng)
    sess = sessionmaker(bind=eng, autoflush=False, autocommit=False, expire_on_commit=False)()
    try:
        seed_reference_tariffs(sess)
    finally:
        sess.close()
