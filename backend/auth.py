"""Argon2id password hashing, HttpOnly cookie sessions, CSRF verification, lockout, and RBAC."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import Cookie, Depends, Header, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from backend.config import get_settings
from backend.db import get_db, utcnow
from backend.models import SessionRecord, Shop, User
from backend.security import get_client_ip, write_audit_log

SESSION_COOKIE_NAME = "ww_session"
CSRF_COOKIE_NAME = "ww_csrf"
SESSION_TTL_HOURS = 24 * 7

_ARGON2_HASHER = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2, hash_len=32, salt_len=16)


def hash_password(password: str) -> str:
    """Hash a password with Argon2id ($argon2id$)."""
    return _ARGON2_HASHER.hash(password)


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify plaintext password against Argon2id hash (constant-time)."""
    if not stored_hash:
        return False
    if stored_hash.startswith("$argon2"):
        try:
            return bool(_ARGON2_HASHER.verify(stored_hash, password))
        except (VerifyMismatchError, InvalidHashError, Exception):
            return False
    return False


def validate_strong_password(password: str) -> tuple[bool, str | None]:
    if len(password) < 8:
        return False, "Password must be at least 8 characters long."
    if len(password.encode("utf-8")) > 128:
        return False, "Password is too long."
    return True, None


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def create_user_session(db: Session, user: User) -> tuple[str, str]:
    raw_session = secrets.token_urlsafe(32)
    raw_csrf = secrets.token_urlsafe(24)
    now = utcnow()
    rec = SessionRecord(
        user_id=user.id,
        session_token_hash=hash_token(raw_session),
        csrf_token_hash=hash_token(raw_csrf),
        expires_at=now + timedelta(hours=SESSION_TTL_HOURS),
    )
    db.add(rec)
    db.commit()
    return raw_session, raw_csrf


def set_session_cookies(response: Response, raw_session: str, raw_csrf: str) -> None:
    secure = get_settings().cookie_secure
    max_age = SESSION_TTL_HOURS * 3600
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=raw_session,
        httponly=True,
        samesite="lax",
        secure=secure,
        max_age=max_age,
        path="/",
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=raw_csrf,
        httponly=False,  # Double-submit token read by SPA to mirror in X-CSRF-Token header
        samesite="lax",
        secure=secure,
        max_age=max_age,
        path="/",
    )


def clear_session_cookies(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE_NAME, path="/")
    response.delete_cookie(CSRF_COOKIE_NAME, path="/")


def check_login_lockout(user: User | None) -> None:
    if user is None or user.locked_until is None:
        return
    locked_until = _ensure_utc(user.locked_until)
    if locked_until > utcnow():
        raise HTTPException(
            status_code=status.HTTP_423_LOCKED,
            detail="Account temporarily locked after repeated failed login attempts. Try again later.",
        )


def record_failed_login(db: Session, user: User | None, email: str, ip_address: str) -> None:
    settings = get_settings()
    if user is not None:
        now = utcnow()
        # Reset stale counter if previous lockout expired
        if user.locked_until is not None and _ensure_utc(user.locked_until) <= now:
            user.failed_attempts = 0
            user.locked_until = None
        user.failed_attempts = int(user.failed_attempts or 0) + 1
        if user.failed_attempts >= settings.login_max_attempts:
            user.locked_until = now + timedelta(minutes=settings.login_lockout_minutes)
            write_audit_log(
                db,
                action="auth.lockout",
                actor_user_id=user.id,
                target_type="users",
                target_id=str(user.id),
                ip_address=ip_address,
                details={"email": email, "failed_attempts": user.failed_attempts},
            )
        else:
            write_audit_log(
                db,
                action="auth.login_failed",
                actor_user_id=user.id,
                target_type="users",
                target_id=str(user.id),
                ip_address=ip_address,
                details={"email": email, "failed_attempts": user.failed_attempts},
            )
    else:
        write_audit_log(
            db,
            action="auth.login_failed",
            actor_user_id=None,
            target_type="users",
            target_id=email[:48],
            ip_address=ip_address,
            details={"email": email},
        )
    db.commit()


def clear_login_failures(db: Session, user: User) -> None:
    if user.failed_attempts or user.locked_until is not None:
        user.failed_attempts = 0
        user.locked_until = None
        db.commit()


def _resolve_session(
    authorization: str | None,
    ww_session: str | None,
    db: Session,
) -> tuple[User | None, SessionRecord | None, bool]:
    """Resolve authenticated user and session; bool marks cookie-based authentication."""
    if authorization and authorization.lower().startswith("bearer "):
        raw = authorization.split(" ", 1)[1].strip()
        used_cookie = False
    elif ww_session:
        raw = ww_session.strip()
        used_cookie = True
    else:
        return None, None, False

    if not raw:
        return None, None, used_cookie

    sess = (
        db.query(SessionRecord)
        .filter(SessionRecord.session_token_hash == hash_token(raw), SessionRecord.revoked_at.is_(None))
        .first()
    )
    if sess is None or _ensure_utc(sess.expires_at) < utcnow():
        return None, None, used_cookie
    user = db.query(User).filter(User.id == sess.user_id, User.is_active.is_(True)).first()
    if user is None:
        return None, None, used_cookie
    return user, sess, used_cookie


def verify_csrf_for_cookie_request(
    request: Request,
    sess: SessionRecord | None,
    used_cookie: bool,
    x_csrf_token: str | None,
    ww_csrf: str | None,
) -> None:
    """Enforce CSRF token matching session hash & double-submit cookie on state-changing requests."""
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        return
    if not used_cookie or sess is None:
        return
    if not x_csrf_token or not ww_csrf:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="CSRF token missing.")
    if not hmac.compare_digest(x_csrf_token.strip(), ww_csrf.strip()):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="CSRF token mismatch.")
    if not hmac.compare_digest(hash_token(x_csrf_token.strip()), sess.csrf_token_hash):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid session CSRF token.")


def get_optional_user(
    authorization: str | None = Header(default=None),
    ww_session: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> User | None:
    user, _sess, _used_cookie = _resolve_session(authorization, ww_session, db)
    return user


def require_user(
    request: Request,
    authorization: str | None = Header(default=None),
    ww_session: str | None = Cookie(default=None),
    x_csrf_token: str | None = Header(default=None),
    ww_csrf: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> User:
    user, sess, used_cookie = _resolve_session(authorization, ww_session, db)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please sign in or create an account.",
        )
    verify_csrf_for_cookie_request(request, sess, used_cookie, x_csrf_token, ww_csrf)
    return user


def require_admin(user: User = Depends(require_user)) -> User:
    if user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required.",
        )
    return user


def get_owned_shop_or_404(db: Session, shop_id: int, user: User) -> Shop:
    shop = db.query(Shop).filter(Shop.id == shop_id).first()
    if shop is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shop not found.")
    if shop.owner_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You do not own this shop.")
    return shop
