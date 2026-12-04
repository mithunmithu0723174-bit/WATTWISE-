"""Health, preset shops (data/sample_*.csv), and Karnataka tariff reference endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.config import normalize_database_url
from backend.db import get_db
from backend.models import MonthlyFppcaRate, TariffSchedule
from backend.services import load_csv_presets
from calc.tariffs import list_karnataka_districts, load_karnataka_tariff_data, resolve_escom_for_district

router = APIRouter(prefix="/api", tags=["reference"])


@router.get("/health")
def health_check(db: Session = Depends(get_db)) -> dict[str, Any]:
    db.execute(text("SELECT 1"))
    db_url = normalize_database_url()
    dialect = "postgresql" if db_url.startswith("postgresql") else "sqlite"
    return {"status": "ok", "database": dialect, "version": "0.2.0"}


@router.get("/presets")
def get_presets() -> dict[str, Any]:
    return {"presets": load_csv_presets()}


@router.get("/tariffs/districts")
def get_districts() -> dict[str, Any]:
    rows = [resolve_escom_for_district(d) for d in list_karnataka_districts()]
    return {"count": len(rows), "districts": rows}


@router.get("/tariffs/karnataka")
def get_karnataka_tariffs(db: Session = Depends(get_db)) -> dict[str, Any]:
    data = load_karnataka_tariff_data()
    fppca_rows = [
        {
            "escom": r.escom,
            "billing_month": r.billing_month,
            "fppca_inr_per_kwh": r.fppca_inr_per_kwh,
            "source_url": r.source_url,
            "effective_date": r.effective_date,
            "last_checked_date": r.last_checked_date,
            "verification_status": r.verification_status,
        }
        for r in db.query(MonthlyFppcaRate).order_by(MonthlyFppcaRate.billing_month.desc()).all()
    ]
    schedule_rows = [
        {
            "escom": s.escom,
            "category": s.category,
            "effective_date": s.effective_date,
            "last_checked_date": s.last_checked_date,
            "source_url": s.source_url,
            "verification_status": s.verification_status,
            "energy_rate_inr": s.energy_rate_inr,
            "fixed_charge_per_kw_inr": s.fixed_charge_per_kw_inr,
            "electricity_tax_pct": s.electricity_tax_pct,
            "pg_surcharge_inr": s.pg_surcharge_inr,
            "tod_allowed": s.tod_allowed,
            "notes": s.notes,
        }
        for s in db.query(TariffSchedule).all()
    ]
    return {"catalog": data, "db_schedules": schedule_rows, "db_fppca": fppca_rows}
