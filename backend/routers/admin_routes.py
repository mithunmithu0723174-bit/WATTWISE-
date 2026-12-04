"""Admin endpoints for tariff/FPPCA governance and user management."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.db import get_db
from backend.deps import require_admin
from backend.models import AuditLog, MonthlyFppcaRate, TariffSchedule, User
from backend.schemas import FppcaUpdateIn, TariffUpdateIn

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/overview")
def admin_overview(admin: User = Depends(require_admin), db: Session = Depends(get_db)) -> dict[str, Any]:
    users = db.query(User).order_by(User.id.asc()).all()
    tariffs = db.query(TariffSchedule).order_by(TariffSchedule.escom.asc(), TariffSchedule.effective_date.desc()).all()
    fppca = db.query(MonthlyFppcaRate).order_by(MonthlyFppcaRate.billing_month.desc(), MonthlyFppcaRate.escom.asc()).all()
    logs = db.query(AuditLog).order_by(AuditLog.id.desc()).limit(50).all()
    return {
        "users": [
            {
                "id": u.id,
                "email": u.email,
                "role": u.role,
                "preferred_lang": u.preferred_lang,
                "is_active": u.is_active,
            }
            for u in users
        ],
        "tariffs": [
            {
                "id": t.id,
                "escom": t.escom,
                "category": t.category,
                "effective_date": t.effective_date,
                "last_checked_date": t.last_checked_date,
                "source_url": t.source_url,
                "verification_status": t.verification_status,
                "energy_rate_inr": t.energy_rate_inr,
                "fixed_charge_per_kw_inr": t.fixed_charge_per_kw_inr,
                "electricity_tax_pct": t.electricity_tax_pct,
                "pg_surcharge_inr": t.pg_surcharge_inr,
                "tod_allowed": t.tod_allowed,
                "notes": t.notes,
            }
            for t in tariffs
        ],
        "fppca": [
            {
                "id": f.id,
                "escom": f.escom,
                "billing_month": f.billing_month,
                "fppca_inr_per_kwh": f.fppca_inr_per_kwh,
                "source_url": f.source_url,
                "effective_date": f.effective_date,
                "last_checked_date": f.last_checked_date,
                "verification_status": f.verification_status,
            }
            for f in fppca
        ],
        "audit_logs": [
            {
                "id": l.id,
                "actor_user_id": l.actor_user_id,
                "action": l.action,
                "target_type": l.target_type,
                "target_id": l.target_id,
                "created_at": l.created_at.isoformat() if l.created_at else None,
            }
            for l in logs
        ],
    }


@router.put("/fppca")
def upsert_fppca(
    payload: FppcaUpdateIn,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    row = (
        db.query(MonthlyFppcaRate)
        .filter(MonthlyFppcaRate.escom == payload.escom, MonthlyFppcaRate.billing_month == payload.billing_month)
        .first()
    )
    if row is None:
        row = MonthlyFppcaRate(escom=payload.escom, billing_month=payload.billing_month)
        db.add(row)
    row.fppca_inr_per_kwh = payload.fppca_inr_per_kwh
    row.source_url = payload.source_url
    row.effective_date = payload.effective_date
    row.last_checked_date = payload.last_checked_date
    row.verification_status = payload.verification_status
    db.add(
        AuditLog(
            actor_user_id=admin.id,
            action="admin.upsert_fppca",
            target_type="monthly_fppca_rates",
            target_id=f"{payload.escom}:{payload.billing_month}",
            details_json=json.dumps(payload.model_dump()),
        )
    )
    db.commit()
    db.refresh(row)
    return {"fppca": {"escom": row.escom, "billing_month": row.billing_month, "rate": row.fppca_inr_per_kwh, "verification_status": row.verification_status}}


@router.put("/tariffs")
def upsert_tariff(
    payload: TariffUpdateIn,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    row = (
        db.query(TariffSchedule)
        .filter(
            TariffSchedule.escom == payload.escom,
            TariffSchedule.category == payload.category,
            TariffSchedule.effective_date == payload.effective_date,
        )
        .first()
    )
    if row is None:
        row = TariffSchedule(escom=payload.escom, category=payload.category, effective_date=payload.effective_date)
        db.add(row)
    row.last_checked_date = payload.last_checked_date
    row.source_url = payload.source_url
    row.verification_status = payload.verification_status
    row.energy_rate_inr = payload.energy_rate_inr
    row.fixed_charge_per_kw_inr = payload.fixed_charge_per_kw_inr
    row.electricity_tax_pct = payload.electricity_tax_pct
    row.pg_surcharge_inr = payload.pg_surcharge_inr
    row.tod_allowed = payload.tod_allowed
    row.notes = payload.notes
    db.add(
        AuditLog(
            actor_user_id=admin.id,
            action="admin.upsert_tariff",
            target_type="tariff_schedules",
            target_id=f"{payload.escom}:{payload.effective_date}",
            details_json=json.dumps(payload.model_dump()),
        )
    )
    db.commit()
    return {"updated": True, "escom": payload.escom, "effective_date": payload.effective_date}


@router.patch("/users/{user_id}")
def toggle_user_status(
    user_id: int,
    is_active: bool,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    target = db.query(User).filter(User.id == user_id).first()
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    if target.id == admin.id and not is_active:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot deactivate your own admin account.")
    target.is_active = is_active
    db.add(
        AuditLog(
            actor_user_id=admin.id,
            action="admin.toggle_user",
            target_type="users",
            target_id=str(user_id),
            details_json=json.dumps({"is_active": is_active}),
        )
    )
    db.commit()
    return {"user_id": target.id, "is_active": target.is_active}
