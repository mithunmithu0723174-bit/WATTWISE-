"""Owner-scoped Shop and Appliance CRUD endpoints with audit logging."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from backend.auth import get_owned_shop_or_404, require_user
from backend.db import get_db
from backend.models import Appliance, Shop, User
from backend.schemas import ApplianceIn, ShopCreate, ShopUpdate
from backend.security import get_client_ip, write_audit_log
from calc.tariffs import resolve_escom_for_district

router = APIRouter(prefix="/api/shops", tags=["shops"])


def _serialize_shop(shop: Shop) -> dict[str, Any]:
    return {
        "id": shop.id,
        "owner_id": shop.owner_id,
        "name": shop.name,
        "business_type": shop.business_type,
        "district": shop.district,
        "escom": shop.escom,
        "tariff_category": shop.tariff_category,
        "sanctioned_load_kw": shop.sanctioned_load_kw,
        "open_hours_per_day": shop.open_hours_per_day,
        "operating_days": shop.operating_days,
        "roof_area_m2": shop.roof_area_m2,
        "roof_area_sqft": round(shop.roof_area_m2 / 0.092903, 1),
        "appliances": [
            {
                "id": a.id,
                "name": a.name,
                "watts": a.watts,
                "qty": a.qty,
                "hours_per_day": a.hours_per_day,
                "peak_hours": a.peak_hours,
                "after_hours": a.after_hours,
                "category": a.category,
            }
            for a in shop.appliances
        ],
    }


@router.get("")
def list_shops(user: User = Depends(require_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    shops = db.query(Shop).filter(Shop.owner_id == user.id).order_by(Shop.id.asc()).all()
    return {"shops": [_serialize_shop(s) for s in shops]}


@router.post("", status_code=status.HTTP_201_CREATED)
def create_shop(
    payload: ShopCreate,
    request: Request,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    resolved = resolve_escom_for_district(payload.district)
    shop = Shop(
        owner_id=user.id,
        name=payload.name,
        business_type=payload.business_type,
        district=resolved["district"],
        escom=resolved["escom"],
        tariff_category="LT-3(a)",
        sanctioned_load_kw=payload.sanctioned_load_kw,
        open_hours_per_day=payload.open_hours_per_day,
        operating_days=payload.operating_days,
        roof_area_m2=payload.roof_area_m2,
    )
    db.add(shop)
    db.flush()
    write_audit_log(
        db,
        action="shop.create",
        actor_user_id=user.id,
        target_type="shops",
        target_id=str(shop.id),
        ip_address=get_client_ip(request),
        details={"escom": shop.escom, "district": shop.district},
    )
    db.commit()
    db.refresh(shop)
    return {"shop": _serialize_shop(shop)}


@router.get("/{shop_id}")
def get_shop(shop_id: int, user: User = Depends(require_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = get_owned_shop_or_404(db, shop_id, user)
    return {"shop": _serialize_shop(shop)}


@router.patch("/{shop_id}")
def update_shop(
    shop_id: int,
    payload: ShopUpdate,
    request: Request,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    shop = get_owned_shop_or_404(db, shop_id, user)
    if payload.name is not None:
        shop.name = payload.name
    if payload.business_type is not None:
        shop.business_type = payload.business_type
    if payload.district is not None:
        resolved = resolve_escom_for_district(payload.district)
        shop.district = resolved["district"]
        shop.escom = resolved["escom"]
    if payload.sanctioned_load_kw is not None:
        shop.sanctioned_load_kw = payload.sanctioned_load_kw
    if payload.open_hours_per_day is not None:
        shop.open_hours_per_day = payload.open_hours_per_day
    if payload.operating_days is not None:
        shop.operating_days = payload.operating_days
    if payload.roof_area_m2 is not None:
        shop.roof_area_m2 = payload.roof_area_m2
    write_audit_log(
        db,
        action="shop.update",
        actor_user_id=user.id,
        target_type="shops",
        target_id=str(shop.id),
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(shop)
    return {"shop": _serialize_shop(shop)}


@router.delete("/{shop_id}")
def delete_shop(
    shop_id: int,
    request: Request,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    shop = get_owned_shop_or_404(db, shop_id, user)
    write_audit_log(
        db,
        action="shop.delete",
        actor_user_id=user.id,
        target_type="shops",
        target_id=str(shop_id),
        ip_address=get_client_ip(request),
    )
    db.delete(shop)
    db.commit()
    return {"deleted": True, "shop_id": shop_id}


@router.put("/{shop_id}/appliances")
def replace_appliances(
    shop_id: int,
    appliances: list[ApplianceIn],
    request: Request,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    shop = get_owned_shop_or_404(db, shop_id, user)
    db.query(Appliance).filter(Appliance.shop_id == shop.id).delete()
    for idx, item in enumerate(appliances):
        db.add(
            Appliance(
                shop_id=shop.id,
                name=item.name,
                watts=item.watts,
                qty=item.qty,
                hours_per_day=item.hours_per_day,
                peak_hours=item.peak_hours,
                after_hours=item.after_hours,
                category=item.category,
                sort_order=idx,
            )
        )
    write_audit_log(
        db,
        action="shop.appliances_update",
        actor_user_id=user.id,
        target_type="shops",
        target_id=str(shop.id),
        ip_address=get_client_ip(request),
        details={"count": len(appliances)},
    )
    db.commit()
    db.refresh(shop)
    return {"shop": _serialize_shop(shop)}
