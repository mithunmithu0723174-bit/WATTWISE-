"""Phase 4 Grounded EN/KN Shop Chat routes with per-user daily quotas & tenant scoping."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from ai.chatbot import run_shop_chat
from ai.explain import _resolve_api_key
from backend.auth import get_owned_shop_or_404, require_user
from backend.config import get_settings
from backend.db import get_db, utcnow
from backend.models import AiUsageQuota, Bill, ChatMessage, Shop, User
from backend.schemas import ShopChatRequest
from backend.security import get_client_ip, write_audit_log

router = APIRouter(prefix="/api", tags=["ai-chat"])


def _today_utc_str() -> str:
    return utcnow().strftime("%Y-%m-%d")


def _get_or_init_quota(db: Session, user_id: int, usage_date: str) -> AiUsageQuota:
    q = (
        db.query(AiUsageQuota)
        .filter(AiUsageQuota.user_id == user_id, AiUsageQuota.usage_date == usage_date)
        .first()
    )
    if q is None:
        q = AiUsageQuota(user_id=user_id, usage_date=usage_date, request_count=0, tokens_used=0)
        db.add(q)
        db.commit()
        db.refresh(q)
    return q


def _serialize_quota(q: AiUsageQuota) -> dict[str, Any]:
    settings = get_settings()
    return {
        "usage_date": q.usage_date,
        "used": q.request_count,
        "limit": settings.ai_daily_limit,
        "remaining": max(0, settings.ai_daily_limit - q.request_count),
        "tokens_used": q.tokens_used,
        "token_limit": settings.ai_daily_token_limit,
    }


def _build_shop_context(shop: Shop, db: Session, untrusted_bill_text: str | None = None) -> dict[str, Any]:
    bills = db.query(Bill).filter(Bill.shop_id == shop.id).order_by(Bill.billing_month.asc()).all()
    return {
        "shop_id": shop.id,
        "owner_id": shop.owner_id,
        "shop_name": shop.name,
        "business_type": shop.business_type,
        "district": shop.district,
        "escom": shop.escom,
        "sanctioned_load_kw": shop.sanctioned_load_kw,
        "open_hours_per_day": shop.open_hours_per_day,
        "operating_days": shop.operating_days,
        "roof_area_m2": shop.roof_area_m2,
        "appliances": [
            {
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
        "bills": [
            {
                "billing_month": b.billing_month,
                "units_kwh": b.units_kwh,
                "total_bill_inr": b.total_bill_inr,
            }
            for b in bills
        ],
        "untrusted_bill_text": untrusted_bill_text,
    }


@router.get("/shops/{shop_id}/chat")
def get_shop_chat(shop_id: int, user: User = Depends(require_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = get_owned_shop_or_404(db, shop_id, user)
    rows = (
        db.query(ChatMessage)
        .filter(ChatMessage.shop_id == shop.id, ChatMessage.user_id == user.id)
        .order_by(ChatMessage.id.asc())
        .limit(100)
        .all()
    )
    quota = _get_or_init_quota(db, user.id, _today_utc_str())
    return {
        "shop_id": shop.id,
        "ai_key_configured": _resolve_api_key() is not None,
        "quota": _serialize_quota(quota),
        "messages": [
            {
                "id": m.id,
                "role": m.role,
                "lang": m.lang,
                "content": m.content,
                "tool_calls": json.loads(m.tool_calls_json or "[]"),
                "created_at": m.created_at.isoformat() if m.created_at else None,
            }
            for m in rows
        ],
    }


@router.post("/shops/{shop_id}/chat")
def post_shop_chat(
    shop_id: int,
    payload: ShopChatRequest,
    request: Request,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    shop = get_owned_shop_or_404(db, shop_id, user)
    settings = get_settings()
    quota = _get_or_init_quota(db, user.id, _today_utc_str())

    if quota.request_count >= settings.ai_daily_limit or quota.tokens_used >= settings.ai_daily_token_limit:
        write_audit_log(
            db,
            action="chat.quota_exceeded",
            actor_user_id=user.id,
            target_type="shops",
            target_id=str(shop.id),
            ip_address=get_client_ip(request),
            commit=True,
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Daily AI chat limit reached ({quota.request_count}/{settings.ai_daily_limit} requests today). Non-chat audits remain unlimited.",
        )

    prior_rows = (
        db.query(ChatMessage)
        .filter(ChatMessage.shop_id == shop.id, ChatMessage.user_id == user.id)
        .order_by(ChatMessage.id.desc())
        .limit(6)
        .all()
    )
    history = [{"role": m.role, "content": m.content} for m in reversed(prior_rows)]
    shop_ctx = _build_shop_context(shop, db, untrusted_bill_text=payload.untrusted_bill_text)

    res = run_shop_chat(
        message=payload.message,
        shop_context=shop_ctx,
        lang=payload.lang,
        history=history,
    )

    if res["status"] == "ok":
        quota.request_count = int(quota.request_count) + 1
        quota.tokens_used = int(quota.tokens_used) + int(res.get("tokens_used", 0) or 0)
        db.add(
            ChatMessage(
                shop_id=shop.id,
                user_id=user.id,
                role="user",
                lang=payload.lang,
                content=payload.message,
                tool_calls_json="[]",
            )
        )
        db.add(
            ChatMessage(
                shop_id=shop.id,
                user_id=user.id,
                role="assistant",
                lang=payload.lang,
                content=res["reply"],
                tool_calls_json=json.dumps(
                    [
                        {"tool": tc["tool"], "formula": tc.get("formula", "")}
                        for tc in res.get("tool_calls", [])
                    ],
                    ensure_ascii=False,
                ),
            )
        )
        write_audit_log(
            db,
            action="chat.message",
            actor_user_id=user.id,
            target_type="shops",
            target_id=str(shop.id),
            ip_address=get_client_ip(request),
            details={"lang": payload.lang, "tools": [tc["tool"] for tc in res.get("tool_calls", [])]},
        )
        db.commit()
        db.refresh(quota)

    return {
        "reply": res["reply"],
        "lang": res["lang"],
        "status": res["status"],
        "model": res.get("model"),
        "tool_calls": [
            {"tool": tc["tool"], "formula": tc.get("formula", "")}
            for tc in res.get("tool_calls", [])
        ],
        "formulas": res.get("formulas", []),
        "quota": _serialize_quota(quota),
    }


@router.delete("/shops/{shop_id}/chat")
def clear_shop_chat(shop_id: int, user: User = Depends(require_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = get_owned_shop_or_404(db, shop_id, user)
    db.query(ChatMessage).filter(ChatMessage.shop_id == shop.id, ChatMessage.user_id == user.id).delete()
    db.commit()
    return {"cleared": True, "shop_id": shop.id}
