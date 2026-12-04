"""Bill upload/OCR (strict size & magic-byte validation), consent-gated storage, and forecast."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from sqlalchemy.orm import Session

from backend.auth import get_owned_shop_or_404, require_user
from backend.config import MAX_UPLOAD_BYTES
from backend.db import get_db, utcnow
from backend.models import Bill, User
from backend.schemas import BillCreate
from backend.security import get_client_ip, validate_bill_image_upload, write_audit_log
from backend.services import run_bill_ocr_bytes
from calc.tariffs import calculate_lt3a_bill, summarize_bill_history

router = APIRouter(prefix="/api", tags=["bills"])


def _serialize_bill(b: Bill) -> dict[str, Any]:
    return {
        "id": b.id,
        "shop_id": b.shop_id,
        "billing_month": b.billing_month,
        "units_kwh": b.units_kwh,
        "total_bill_inr": b.total_bill_inr,
        "energy_charge_inr": b.energy_charge_inr,
        "fixed_charge_inr": b.fixed_charge_inr,
        "fppca_inr": b.fppca_inr,
        "pg_surcharge_inr": b.pg_surcharge_inr,
        "tax_inr": b.tax_inr,
        "other_adjustments_inr": b.other_adjustments_inr,
        "source": b.source,
        "ocr_confirmed": b.ocr_confirmed,
        "consent_recorded_at": b.consent_recorded_at.isoformat() if b.consent_recorded_at else None,
        "created_at": b.created_at.isoformat() if b.created_at else None,
    }


@router.post("/bills/ocr")
async def ocr_bill_upload(file: UploadFile = File(...)) -> dict[str, Any]:
    raw = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="Uploaded bill photo exceeds the 5 MB limit.",
        )
    ok, err_msg = validate_bill_image_upload(raw, file.filename)
    if not ok:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=err_msg)
    res = run_bill_ocr_bytes(raw, MAX_UPLOAD_BYTES)
    return {
        "units_kwh": res.get("units_kwh"),
        "amount_inr": res.get("amount_inr"),
        "billing_month": res.get("billing_month"),
        "sanctioned_load_kw": res.get("sanctioned_load_kw"),
        "confidence": res.get("confidence", "none"),
        "warnings": res.get("warnings", []),
        "error": res.get("error"),
        "requires_confirmation": True,
    }


@router.get("/shops/{shop_id}/bills")
def list_shop_bills(shop_id: int, user: User = Depends(require_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = get_owned_shop_or_404(db, shop_id, user)
    bills = db.query(Bill).filter(Bill.shop_id == shop.id).order_by(Bill.billing_month.desc(), Bill.id.desc()).all()
    return {"bills": [_serialize_bill(b) for b in bills]}


@router.post("/shops/{shop_id}/bills", status_code=status.HTTP_201_CREATED)
def create_shop_bill(
    shop_id: int,
    payload: BillCreate,
    request: Request,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if not payload.consent:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Explicit user consent is required before saving bill records.",
        )
    if payload.source == "ocr" and not payload.ocr_confirmed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please confirm extracted OCR bill fields before saving.",
        )
    shop = get_owned_shop_or_404(db, shop_id, user)
    ka = calculate_lt3a_bill(
        shop.escom,
        sanctioned_load_kw=shop.sanctioned_load_kw,
        units_kwh=payload.units_kwh,
        billing_month=payload.billing_month,
        fppca_rs_per_kwh=payload.fppca_rs_per_kwh,
        other_adjustments_rs=payload.other_adjustments_rs,
    )
    bill = Bill(
        shop_id=shop.id,
        billing_month=payload.billing_month,
        units_kwh=payload.units_kwh,
        total_bill_inr=payload.total_bill_inr,
        energy_charge_inr=float(ka["energy_charge_rs"]),
        fixed_charge_inr=float(ka["fixed_charge_rs"]),
        fppca_inr=float(ka["fppca_charge_rs"]),
        pg_surcharge_inr=float(ka["pg_surcharge_rs"]),
        tax_inr=float(ka["electricity_tax_rs"]),
        other_adjustments_inr=float(ka["other_adjustments_rs"]),
        source=payload.source,
        ocr_confirmed=payload.ocr_confirmed,
        consent_recorded_at=utcnow(),
    )
    db.add(bill)
    db.flush()
    write_audit_log(
        db,
        action="bill.create",
        actor_user_id=user.id,
        target_type="bills",
        target_id=str(bill.id),
        ip_address=get_client_ip(request),
        details={"shop_id": shop.id, "billing_month": payload.billing_month, "source": payload.source},
    )
    db.commit()
    db.refresh(bill)
    return {"bill": _serialize_bill(bill), "calculated_reference": ka}


@router.delete("/shops/{shop_id}/bills/{bill_id}")
def delete_shop_bill(
    shop_id: int,
    bill_id: int,
    request: Request,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    shop = get_owned_shop_or_404(db, shop_id, user)
    bill = db.query(Bill).filter(Bill.id == bill_id, Bill.shop_id == shop.id).first()
    if bill is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Bill not found.")
    write_audit_log(
        db,
        action="bill.delete",
        actor_user_id=user.id,
        target_type="bills",
        target_id=str(bill_id),
        ip_address=get_client_ip(request),
    )
    db.delete(bill)
    db.commit()
    return {"deleted": True, "bill_id": bill_id}


@router.get("/shops/{shop_id}/forecast")
def get_shop_forecast(shop_id: int, user: User = Depends(require_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = get_owned_shop_or_404(db, shop_id, user)
    bills = db.query(Bill).filter(Bill.shop_id == shop.id).all()
    payload = [
        {
            "billing_month": b.billing_month,
            "units_kwh": b.units_kwh,
            "total_bill_inr": b.total_bill_inr,
        }
        for b in bills
    ]
    return summarize_bill_history(payload)
