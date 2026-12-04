"""Security middleware, sliding-window rate limiting, upload validation, and audit logging."""

from __future__ import annotations

import io
import json
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any

from fastapi import Request, status
from fastapi.responses import JSONResponse
from PIL import Image
from sqlalchemy.orm import Session
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.types import ASGIApp

from backend.config import MAX_UPLOAD_BYTES, get_settings
from backend.models import AuditLog

_ALLOWED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
_ALLOWED_IMAGE_PREFIXES = (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"RIFF")
_MAX_IMAGE_PIXELS = 25_000_000


class SlidingWindowRateLimiter:
    """Thread-safe in-memory per-IP sliding-window rate limiter."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = {}

    def clear(self) -> None:
        with self._lock:
            self._buckets.clear()

    def allow(self, key: str, limit: int, window_seconds: float = 60.0) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            dq = self._buckets.setdefault(key, deque())
            while dq and dq[0] < cutoff:
                dq.popleft()
            if len(dq) >= limit:
                retry_after = max(1, int(dq[0] + window_seconds - now) + 1)
                return False, retry_after
            dq.append(now)
            return True, 0


rate_limiter = SlidingWindowRateLimiter()


def reset_rate_limiter() -> None:
    rate_limiter.clear()


def get_client_ip(request: Request) -> str:
    # Only trust direct client host unless proxy headers are terminated by trusted WAF
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Attach defensive security headers to every API response."""

    def __init__(self, app: ASGIApp) -> None:
        super().__init__(app)

    async def dispatch(self, request: Request, call_next: Any):
        response = await call_next(request)
        settings = get_settings()
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
            "script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
        )
        if request.url.path.startswith(("/api/auth", "/api/admin")):
            response.headers["Cache-Control"] = "no-store"
        if settings.cookie_secure:
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Enforce per-IP rate limits on API and sensitive authentication/OCR routes."""

    def __init__(self, app: ASGIApp) -> None:
        super().__init__(app)

    async def dispatch(self, request: Request, call_next: Any):
        path = request.url.path
        if not path.startswith("/api") or request.method == "OPTIONS":
            return await call_next(request)

        settings = get_settings()
        ip = get_client_ip(request)
        if path in {"/api/auth/login", "/api/auth/register"}:
            bucket = f"auth:{ip}"
            limit = settings.auth_rate_limit_per_min
        elif path == "/api/bills/ocr":
            bucket = f"ocr:{ip}"
            limit = max(10, min(settings.auth_rate_limit_per_min + 10, settings.rate_limit_per_min))
        else:
            bucket = f"api:{ip}"
            limit = settings.rate_limit_per_min

        allowed, retry_after = rate_limiter.allow(bucket, limit=limit, window_seconds=60.0)
        if not allowed:
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={"detail": "Too many requests. Please slow down and try again shortly."},
                headers={"Retry-After": str(retry_after)},
            )
        return await call_next(request)


def write_audit_log(
    db: Session,
    *,
    action: str,
    actor_user_id: int | None = None,
    target_type: str = "",
    target_id: str = "",
    ip_address: str = "",
    details: dict[str, Any] | None = None,
    commit: bool = False,
) -> None:
    """Append a structured audit trail entry to audit_logs."""
    db.add(
        AuditLog(
            actor_user_id=actor_user_id,
            action=action[:80],
            target_type=target_type[:48],
            target_id=target_id[:48],
            ip_address=ip_address[:64],
            details_json=json.dumps(details or {}, ensure_ascii=False, default=str),
        )
    )
    if commit:
        db.commit()


def validate_bill_image_upload(raw_bytes: bytes, filename: str | None = None) -> tuple[bool, str | None]:
    """Validate uploaded bill image extension, size cap (5 MB), magic bytes, and pixel dimensions."""
    if filename:
        ext = Path(filename).suffix.lower()
        if ext and ext not in _ALLOWED_EXTENSIONS:
            return False, "Unsupported image file extension. Use PNG, JPEG, or WEBP."
    if len(raw_bytes) == 0:
        return False, "Empty file uploaded."
    if len(raw_bytes) > MAX_UPLOAD_BYTES:
        return False, "Uploaded bill photo exceeds the 5 MB limit."
    if len(raw_bytes) < 12 or not raw_bytes.startswith(_ALLOWED_IMAGE_PREFIXES):
        return False, "Only valid PNG, JPEG, or WEBP bill photos are accepted."
    if raw_bytes.startswith(b"RIFF") and raw_bytes[8:12] != b"WEBP":
        return False, "Invalid WEBP image header."
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            fmt = img.format
            w, h = img.size
            img.verify()
        if fmt not in {"PNG", "JPEG", "WEBP"}:
            return False, "Only PNG, JPEG, or WEBP formats are allowed."
        if w <= 0 or h <= 0 or (w * h) > _MAX_IMAGE_PIXELS:
            return False, "Image dimensions exceed safe processing limits."
    except Exception:
        return False, "Corrupted or invalid image file."
    return True, None
