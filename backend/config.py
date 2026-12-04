"""Configuration for the WattWise FastAPI backend (SQLite dev / PostgreSQL prod + security)."""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(REPO_ROOT / ".env")

DEFAULT_SQLITE_PATH = REPO_ROOT / "wattwise_api.db"
MAX_UPLOAD_BYTES = 5 * 1024 * 1024


def normalize_database_url(raw_url: str | None = None) -> str:
    """Return SQLAlchemy-compatible database URL (SQLite for dev, PostgreSQL for prod)."""
    if raw_url is not None:
        url = raw_url.strip()
    else:
        url = (
            os.getenv("DATABASE_URL")
            or os.getenv("POSTGRES_URL")
            or os.getenv("POSTGRES_PRISMA_URL")
            or os.getenv("NEON_DATABASE_URL")
            or ""
        ).strip()
    if not url:
        if os.getenv("VERCEL"):
            tmp_db = (Path(tempfile.gettempdir()) / "wattwise_api.db").as_posix()
            return f"sqlite:///{tmp_db}"
        return f"sqlite:///{DEFAULT_SQLITE_PATH.as_posix()}"
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://") :]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


def parse_allowed_origins(raw: str | None = None) -> list[str]:
    text = raw if raw is not None else os.getenv(
        "ALLOWED_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173,http://127.0.0.1:4173",
    )
    origins = [item.strip() for item in text.split(",") if item.strip()]
    for host_env in ("VERCEL_URL", "VERCEL_BRANCH_URL", "VERCEL_PROJECT_PRODUCTION_URL"):
        host = (os.getenv(host_env) or "").strip()
        if host:
            origin = host if host.startswith("http") else f"https://{host}"
            if origin not in origins:
                origins.append(origin)
    return origins or ["http://localhost:5173"]


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int, min_val: int = 1) -> int:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        return max(min_val, int(raw))
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    database_url: str
    allowed_origins: list[str]
    gemini_model: str
    cookie_secure: bool
    login_max_attempts: int
    login_lockout_minutes: int
    rate_limit_per_min: int
    auth_rate_limit_per_min: int
    ai_daily_limit: int
    ai_daily_token_limit: int
    max_upload_bytes: int = MAX_UPLOAD_BYTES


def get_settings() -> Settings:
    is_prod_or_vercel = (
        os.getenv("APP_ENV", "").lower() == "production"
        or os.getenv("VERCEL_ENV", "").lower() in {"production", "preview"}
    )
    cookie_sec = _env_bool("COOKIE_SECURE", is_prod_or_vercel)
    return Settings(
        database_url=normalize_database_url(),
        allowed_origins=parse_allowed_origins(),
        gemini_model=(os.getenv("GEMINI_MODEL") or "gemini-4-hydrogen").strip(),
        cookie_secure=cookie_sec,
        login_max_attempts=_env_int("LOGIN_MAX_ATTEMPTS", 5),
        login_lockout_minutes=_env_int("LOGIN_LOCKOUT_MINUTES", 15),
        rate_limit_per_min=_env_int("RATE_LIMIT_PER_MIN", 120),
        auth_rate_limit_per_min=_env_int("AUTH_RATE_LIMIT_PER_MIN", 20),
        ai_daily_limit=_env_int("AI_DAILY_LIMIT", 30),
        ai_daily_token_limit=_env_int("AI_DAILY_TOKEN_LIMIT", 100_000),
    )
