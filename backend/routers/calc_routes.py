"""Deterministic calc/ & grounded ai/ calculation API endpoints."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from backend.auth import _resolve_session, verify_csrf_for_cookie_request
from backend.db import get_db
from backend.models import AuditRun, Shop
from backend.schemas import AuditRequest, ExplainRequest, KarnatakaBillIn, ScheduleCompareRequest, SolarEvalRequest
from backend.services import (
    compute_full_audit_response,
    compute_karnataka_bill_response,
    compute_schedule_compare_response,
    compute_solar_eval_response,
    explain_audit_payload,
)

router = APIRouter(prefix="/api", tags=["calculations"])


@router.post("/calc/karnataka-bill")
def calc_karnataka_bill(payload: KarnatakaBillIn, db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return compute_karnataka_bill_response(payload, db=db)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/calc/audit")
def calc_audit(
    payload: AuditRequest,
    request: Request,
    authorization: str | None = Header(default=None),
    ww_session: str | None = Cookie(default=None),
    x_csrf_token: str | None = Header(default=None),
    ww_csrf: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        result = compute_full_audit_response(payload, db=db)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    user, sess, used_cookie = _resolve_session(authorization, ww_session, db)
    if user is not None and payload.shop_id is not None:
        verify_csrf_for_cookie_request(request, sess, used_cookie, x_csrf_token, ww_csrf)
        shop = db.query(Shop).filter(Shop.id == payload.shop_id, Shop.owner_id == user.id).first()
        if shop is not None:
            db.add(AuditRun(shop_id=shop.id, audit_result_json=json.dumps(result["audit_result"], ensure_ascii=False)))
            db.commit()
    return result


@router.post("/calc/schedule-compare")
def calc_schedule_compare(payload: ScheduleCompareRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return compute_schedule_compare_response(payload, db=db)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/calc/solar-evaluate")
def calc_solar_evaluate(payload: SolarEvalRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return compute_solar_eval_response(payload, db=db)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/ai/explain")
def ai_explain(payload: ExplainRequest) -> dict[str, Any]:
    return explain_audit_payload(payload.audit_result)
