"""User account, Argon2id session auth, CSRF token, lockout, and deletion endpoints."""

from __future__ import annotations

import secrets
from typing import Any

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from backend.auth import (
    CSRF_COOKIE_NAME,
    _resolve_session,
    check_login_lockout,
    clear_login_failures,
    clear_session_cookies,
    create_user_session,
    get_optional_user,
    hash_password,
    hash_token,
    record_failed_login,
    require_user,
    set_session_cookies,
    validate_strong_password,
    verify_csrf_for_cookie_request,
    verify_password,
)
from backend.config import get_settings
from backend.db import get_db, utcnow
from backend.models import Appliance, SessionRecord, Shop, User
from backend.schemas import LoginRequest, RegisterRequest
from backend.security import get_client_ip, write_audit_log
from backend.services import load_csv_presets
from calc.tariffs import resolve_escom_for_district

router = APIRouter(prefix="/api", tags=["auth"])


def _serialize_user(user: User) -> dict[str, Any]:
    return {
        "id": user.id,
        "email": user.email,
        "role": user.role,
        "preferred_lang": user.preferred_lang,
        "is_active": user.is_active,
    }


@router.get("/auth/csrf")
def get_csrf_token(
    request: Request,
    response: Response,
    authorization: str | None = Header(default=None),
    ww_session: str | None = Cookie(default=None),
    ww_csrf: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    user, sess, used_cookie = _resolve_session(authorization, ww_session, db)
    if user is not None and sess is not None:
        if ww_csrf and hash_token(ww_csrf) == sess.csrf_token_hash:
            return {"csrf_token": ww_csrf}
        new_csrf = secrets.token_urlsafe(24)
        sess.csrf_token_hash = hash_token(new_csrf)
        db.commit()
        response.set_cookie(
            key=CSRF_COOKIE_NAME,
            value=new_csrf,
            httponly=False,
            samesite="lax",
            secure=get_settings().cookie_secure,
            path="/",
        )
        return {"csrf_token": new_csrf}

    token = ww_csrf or secrets.token_urlsafe(24)
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=token,
        httponly=False,
        samesite="lax",
        secure=get_settings().cookie_secure,
        path="/",
    )
    return {"csrf_token": token}


@router.post("/auth/register", status_code=status.HTTP_201_CREATED)
def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    ok_pw, pw_err = validate_strong_password(payload.password)
    if not ok_pw:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=pw_err)

    existing = db.query(User).filter(User.email == payload.email).first()
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An account with this email already exists.")

    try:
        resolved = resolve_escom_for_district(payload.district)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    ip = get_client_ip(request)
    user = User(
        email=payload.email,
        password_hash=hash_password(payload.password),
        role="shop_owner",
        preferred_lang=payload.preferred_lang,
    )
    db.add(user)
    db.flush()

    presets = load_csv_presets()
    starter = presets[0] if presets else None
    shop = Shop(
        owner_id=user.id,
        name=payload.shop_name,
        business_type=starter["business_type"] if starter else "Kirana / Grocery",
        district=resolved["district"],
        escom=resolved["escom"],
        tariff_category="LT-3(a)",
        sanctioned_load_kw=float(starter["sanctioned_load_kw"]) if starter else 5.0,
        open_hours_per_day=float(starter["open_hours"]) if starter else 14.0,
        operating_days=int(starter["operating_days"]) if starter else 30,
        roof_area_m2=round(float(starter["roof_area_sqft"]) * 0.092903, 2) if starter else 29.73,
    )
    db.add(shop)
    db.flush()

    if starter:
        for idx, item in enumerate(starter["appliances"]):
            db.add(
                Appliance(
                    shop_id=shop.id,
                    name=str(item["name"]),
                    watts=float(item["watts"]),
                    qty=int(item["qty"]),
                    hours_per_day=float(item["hours_per_day"]),
                    peak_hours=float(item.get("peak_hours", 0.0)),
                    after_hours=float(item.get("after_hours", 0.0)),
                    category=str(item.get("category", "Other")),
                    sort_order=idx,
                )
            )
    write_audit_log(
        db,
        action="auth.register",
        actor_user_id=user.id,
        target_type="users",
        target_id=str(user.id),
        ip_address=ip,
        details={"email": user.email, "district": resolved["district"]},
    )
    db.commit()
    db.refresh(user)
    db.refresh(shop)

    raw_session, raw_csrf = create_user_session(db, user)
    set_session_cookies(response, raw_session, raw_csrf)
    return {
        "user": _serialize_user(user),
        "default_shop_id": shop.id,
        "access_token": raw_session,
        "csrf_token": raw_csrf,
    }


@router.post("/auth/login")
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    ip = get_client_ip(request)
    user = db.query(User).filter(User.email == payload.email).first()
    check_login_lockout(user)

    if user is None or not user.is_active or not verify_password(payload.password, user.password_hash):
        record_failed_login(db, user, payload.email, ip)
        check_login_lockout(user)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")

    clear_login_failures(db, user)
    raw_session, raw_csrf = create_user_session(db, user)
    set_session_cookies(response, raw_session, raw_csrf)
    write_audit_log(
        db,
        action="auth.login_success",
        actor_user_id=user.id,
        target_type="users",
        target_id=str(user.id),
        ip_address=ip,
        commit=True,
    )
    first_shop = db.query(Shop).filter(Shop.owner_id == user.id).order_by(Shop.id.asc()).first()
    return {
        "user": _serialize_user(user),
        "default_shop_id": first_shop.id if first_shop else None,
        "access_token": raw_session,
        "csrf_token": raw_csrf,
    }


@router.post("/auth/logout")
def logout(
    request: Request,
    response: Response,
    authorization: str | None = Header(default=None),
    ww_session: str | None = Cookie(default=None),
    x_csrf_token: str | None = Header(default=None),
    ww_csrf: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    user, sess, used_cookie = _resolve_session(authorization, ww_session, db)
    if user is not None and sess is not None:
        verify_csrf_for_cookie_request(request, sess, used_cookie, x_csrf_token, ww_csrf)
        sess.revoked_at = utcnow()
        write_audit_log(
            db,
            action="auth.logout",
            actor_user_id=user.id,
            target_type="sessions",
            target_id=str(sess.id),
            ip_address=get_client_ip(request),
        )
        db.commit()
    clear_session_cookies(response)
    return {"logged_out": True}


@router.get("/auth/me")
def me(user: User | None = Depends(get_optional_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    if user is None:
        return {"authenticated": False, "user": None, "shops": []}
    shops = db.query(Shop).filter(Shop.owner_id == user.id).order_by(Shop.id.asc()).all()
    return {
        "authenticated": True,
        "user": _serialize_user(user),
        "shops": [
            {
                "id": s.id,
                "name": s.name,
                "district": s.district,
                "escom": s.escom,
                "sanctioned_load_kw": s.sanctioned_load_kw,
            }
            for s in shops
        ],
    }


@router.delete("/users/me/data")
def delete_my_data(
    request: Request,
    response: Response,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    uid = user.id
    write_audit_log(
        db,
        action="user.delete_all_data",
        actor_user_id=None,
        target_type="users",
        target_id=str(uid),
        ip_address=get_client_ip(request),
        details={"email": user.email},
    )
    db.delete(user)
    db.commit()
    clear_session_cookies(response)
    return {"deleted": True, "user_id": uid}
