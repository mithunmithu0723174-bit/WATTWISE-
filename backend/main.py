"""FastAPI application entrypoint for WattWise (Phase 3 hardened)."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.config import get_settings
from backend.db import init_db
from backend.routers import admin_routes, ai_routes, auth_routes, bills_routes, calc_routes, reference, shops_routes
from backend.security import RateLimitMiddleware, SecurityHeadersMiddleware


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    application = FastAPI(
        title="WattWise API",
        version="0.3.0",
        description="Deterministic Karnataka shop electricity audit API wrapping calc/ and ai/.",
        lifespan=lifespan,
    )
    application.add_middleware(SecurityHeadersMiddleware)
    application.add_middleware(RateLimitMiddleware)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", "X-CSRF-Token"],
    )
    application.include_router(reference.router)
    application.include_router(calc_routes.router)
    application.include_router(auth_routes.router)
    application.include_router(shops_routes.router)
    application.include_router(bills_routes.router)
    application.include_router(ai_routes.router)
    application.include_router(admin_routes.router)
    return application


app = create_app()
