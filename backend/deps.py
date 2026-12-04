"""Backward-compatible re-exports from backend.auth."""

from backend.auth import (  # noqa: F401
    CSRF_COOKIE_NAME,
    SESSION_COOKIE_NAME,
    clear_session_cookies,
    create_user_session,
    get_optional_user,
    get_owned_shop_or_404,
    hash_password,
    hash_token,
    require_admin,
    require_user,
    set_session_cookies,
    verify_password,
)
