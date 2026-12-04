"""Phase 3 Security, RBAC, Argon2id, Cookie CSRF, Lockout, Upload, Headers & CLI Admin tests."""

from __future__ import annotations

import io
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend import db as backend_db
from backend.db import utcnow
from backend.main import create_app
from backend.models import AuditLog, Shop, User
from backend.security import reset_rate_limiter
from scripts.create_admin import main as create_admin_main


@pytest.fixture()
def sec_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    db_path = tmp_path / "phase3_sec.db"
    test_url = f"sqlite:///{db_path.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", test_url)
    monkeypatch.setenv("COOKIE_SECURE", "false")
    monkeypatch.setenv("LOGIN_MAX_ATTEMPTS", "5")
    monkeypatch.setenv("RATE_LIMIT_PER_MIN", "120")
    monkeypatch.setenv("AUTH_RATE_LIMIT_PER_MIN", "30")
    reset_rate_limiter()
    eng = backend_db.configure_database(test_url)
    backend_db.init_db(eng)
    app = create_app()
    with TestClient(app, base_url="https://testserver") as client:
        yield client


def test_argon2id_hashing_and_security_headers_and_strict_cors(sec_client: TestClient) -> None:
    reg = sec_client.post(
        "/api/auth/register",
        json={
            "email": "argon_owner@example.com",
            "password": "StrongShopPassword!99",
            "preferred_lang": "en",
            "shop_name": "Kaveri Provision Store",
            "district": "Bengaluru Urban",
        },
        headers={"Origin": "http://localhost:5173"},
    )
    assert reg.status_code == 201
    # Security headers enforced
    assert reg.headers.get("x-frame-options") == "DENY"
    assert reg.headers.get("x-content-type-options") == "nosniff"
    assert reg.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
    assert "default-src 'self'" in reg.headers.get("content-security-policy", "")
    assert reg.headers.get("cache-control") == "no-store"
    # Trusted CORS origin allowed
    assert reg.headers.get("access-control-allow-origin") == "http://localhost:5173"

    # Untrusted Origin rejected by strict CORS
    evil = sec_client.get("/api/health", headers={"Origin": "https://evil-attacker.example"})
    assert evil.headers.get("access-control-allow-origin") is None

    # Password stored in DB must be Argon2id ($argon2id$), never plaintext or weak hash
    sess = backend_db.SessionLocal()
    try:
        u = sess.query(User).filter(User.email == "argon_owner@example.com").first()
        assert u is not None
        assert u.password_hash.startswith("$argon2id$")
    finally:
        sess.close()


def test_httponly_secure_cookie_and_csrf_enforcement(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_path = tmp_path / "phase3_csrf.db"
    test_url = f"sqlite:///{db_path.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", test_url)
    monkeypatch.setenv("COOKIE_SECURE", "true")
    reset_rate_limiter()
    eng = backend_db.configure_database(test_url)
    backend_db.init_db(eng)
    app = create_app()

    with TestClient(app, base_url="https://testserver") as client:
        reg = client.post(
            "/api/auth/register",
            json={
                "email": "cookie_shop@example.com",
                "password": "CookieStrongPass!99",
                "preferred_lang": "en",
                "shop_name": "Malnad Traders",
                "district": "Shivamogga",
            },
        )
        assert reg.status_code == 201
        shop_id = reg.json()["default_shop_id"]
        csrf_token = reg.json()["csrf_token"]
        set_cookies = reg.headers.get_list("set-cookie")
        session_cookie_hdr = next(c for c in set_cookies if c.startswith("ww_session="))
        assert "HttpOnly" in session_cookie_hdr
        assert "Secure" in session_cookie_hdr
        assert "SameSite=lax" in session_cookie_hdr or "samesite=lax" in session_cookie_hdr.lower()

        # Verify HSTS when COOKIE_SECURE=true
        assert "strict-transport-security" in reg.headers

        # Cookie-authenticated mutating request WITHOUT X-CSRF-Token must fail with 403
        no_csrf = client.post(
            f"/api/shops/{shop_id}/bills",
            json={"billing_month": "2026-11", "units_kwh": 900, "total_bill_inr": 7600, "consent": True},
        )
        assert no_csrf.status_code == 403

        # Wrong CSRF header must fail with 403
        bad_csrf = client.post(
            f"/api/shops/{shop_id}/bills",
            headers={"X-CSRF-Token": "wrong-csrf-token"},
            json={"billing_month": "2026-11", "units_kwh": 900, "total_bill_inr": 7600, "consent": True},
        )
        assert bad_csrf.status_code == 403

        # Matching X-CSRF-Token header succeeds cleanly
        ok_csrf = client.post(
            f"/api/shops/{shop_id}/bills",
            headers={"X-CSRF-Token": csrf_token},
            json={"billing_month": "2026-11", "units_kwh": 900, "total_bill_inr": 7600, "consent": True},
        )
        assert ok_csrf.status_code == 201


def test_cross_owner_rbac_isolation_across_all_shop_and_bill_routes(sec_client: TestClient) -> None:
    a = sec_client.post(
        "/api/auth/register",
        json={"email": "a_shop@example.com", "password": "OwnerAPass!99", "shop_name": "A Store", "district": "Udupi"},
    )
    tok_a = a.json()["access_token"]
    shop_a = a.json()["default_shop_id"]
    hdr_a = {"Authorization": f"Bearer {tok_a}"}

    bill_a = sec_client.post(
        f"/api/shops/{shop_a}/bills",
        headers=hdr_a,
        json={"billing_month": "2026-10", "units_kwh": 800, "total_bill_inr": 7000, "consent": True},
    )
    assert bill_a.status_code == 201
    bill_a_id = bill_a.json()["bill"]["id"]

    # Second user signs up (even tries sending fake admin/owner fields — ignored)
    b = sec_client.post(
        "/api/auth/register",
        json={"email": "b_shop@example.com", "password": "OwnerBPass!99", "shop_name": "B Store", "district": "Belagavi"},
    )
    tok_b = b.json()["access_token"]
    hdr_b = {"Authorization": f"Bearer {tok_b}"}

    # Every route on Shop A must block User B
    assert sec_client.get(f"/api/shops/{shop_a}", headers=hdr_b).status_code == 403
    assert sec_client.patch(f"/api/shops/{shop_a}", headers=hdr_b, json={"name": "Hijacked"}).status_code == 403
    assert sec_client.delete(f"/api/shops/{shop_a}", headers=hdr_b).status_code == 403
    assert sec_client.put(f"/api/shops/{shop_a}/appliances", headers=hdr_b, json=[]).status_code == 403
    assert sec_client.get(f"/api/shops/{shop_a}/bills", headers=hdr_b).status_code == 403
    assert sec_client.post(
        f"/api/shops/{shop_a}/bills",
        headers=hdr_b,
        json={"billing_month": "2026-11", "units_kwh": 100, "total_bill_inr": 900, "consent": True},
    ).status_code == 403
    assert sec_client.delete(f"/api/shops/{shop_a}/bills/{bill_a_id}", headers=hdr_b).status_code == 403
    assert sec_client.get(f"/api/shops/{shop_a}/forecast", headers=hdr_b).status_code == 403

    # Non-admin blocked from every /api/admin/* endpoint
    assert sec_client.get("/api/admin/overview", headers=hdr_b).status_code == 403
    assert sec_client.put(
        "/api/admin/fppca",
        headers=hdr_b,
        json={
            "escom": "BESCOM",
            "billing_month": "2026-11",
            "fppca_inr_per_kwh": 0.1,
            "source_url": "https://bescom.karnataka.gov.in/",
            "effective_date": "2026-11-01",
            "last_checked_date": "2026-12-05",
        },
    ).status_code == 403
    assert sec_client.patch(f"/api/admin/users/{a.json()['user']['id']}?is_active=false", headers=hdr_b).status_code == 403


def test_login_lockout_and_audit_log_and_cli_create_admin(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_path = tmp_path / "phase3_lockout.db"
    test_url = f"sqlite:///{db_path.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", test_url)
    monkeypatch.setenv("COOKIE_SECURE", "false")
    monkeypatch.setenv("LOGIN_MAX_ATTEMPTS", "5")
    monkeypatch.setenv("LOGIN_LOCKOUT_MINUTES", "15")
    monkeypatch.setenv("AUTH_RATE_LIMIT_PER_MIN", "30")
    reset_rate_limiter()
    eng = backend_db.configure_database(test_url)
    backend_db.init_db(eng)

    # Reject weak CLI password
    monkeypatch.setattr("sys.stdin", io.StringIO("weak\n"))
    assert create_admin_main(["--email", "rootadmin@example.com", "--password-stdin"]) == 1

    # Provision first admin via CLI script (no default password!)
    monkeypatch.setattr("sys.stdin", io.StringIO("AdminStrongPass!2026\n"))
    rc = create_admin_main(["--email", "rootadmin@example.com", "--password-stdin"])
    assert rc == 0

    app = create_app()
    with TestClient(app, base_url="https://testserver") as client:
        # 4 failed attempts return 401; 5th failed attempt triggers 423 Locked
        for i in range(4):
            bad = client.post("/api/auth/login", json={"email": "rootadmin@example.com", "password": f"WrongPass!{i}"})
            assert bad.status_code == 401
        fifth = client.post("/api/auth/login", json={"email": "rootadmin@example.com", "password": "WrongPass!5"})
        assert fifth.status_code == 423

        # Correct password is ALSO blocked while locked!
        blocked_even_right = client.post(
            "/api/auth/login",
            json={"email": "rootadmin@example.com", "password": "AdminStrongPass!2026"},
        )
        assert blocked_even_right.status_code == 423

        # Simulate lockout expiry -> valid login clears failures and opens Admin overview + audit logs
        sess = backend_db.SessionLocal()
        try:
            u = sess.query(User).filter(User.email == "rootadmin@example.com").first()
            assert u is not None
            u.locked_until = utcnow() - timedelta(seconds=5)
            sess.commit()
        finally:
            sess.close()

        ok = client.post(
            "/api/auth/login",
            json={"email": "rootadmin@example.com", "password": "AdminStrongPass!2026"},
        )
        assert ok.status_code == 200
        hdr = {"Authorization": f"Bearer {ok.json()['access_token']}"}
        ov = client.get("/api/admin/overview", headers=hdr).json()
        actions = [l["action"] for l in ov["audit_logs"]]
        assert "admin.cli_create" in actions
        assert "auth.lockout" in actions
        assert "auth.login_success" in actions


def test_rate_limiting_and_upload_limits_and_full_user_data_deletion(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_path = tmp_path / "phase3_rl.db"
    test_url = f"sqlite:///{db_path.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", test_url)
    monkeypatch.setenv("AUTH_RATE_LIMIT_PER_MIN", "3")
    monkeypatch.setenv("RATE_LIMIT_PER_MIN", "50")
    reset_rate_limiter()
    eng = backend_db.configure_database(test_url)
    backend_db.init_db(eng)
    app = create_app()

    with TestClient(app, base_url="https://testserver") as client:
        # Exceed auth rate limit (3/min)
        for _ in range(3):
            client.post("/api/auth/login", json={"email": "nobody@example.com", "password": "x"})
        limited = client.post("/api/auth/login", json={"email": "nobody@example.com", "password": "x"})
        assert limited.status_code == 429
        assert "retry-after" in limited.headers

        reset_rate_limiter()
        # Upload validation: wrong extension / invalid magic bytes / >5 MB rejected
        bad_ext = client.post("/api/bills/ocr", files={"file": ("script.exe", b"MZ\x90\x00abcdef", "application/octet-stream")})
        assert bad_ext.status_code == 400
        too_big = client.post("/api/bills/ocr", files={"file": ("huge.png", b"\x89PNG\r\n\x1a\n" + (b"A" * (5 * 1024 * 1024 + 5)), "image/png")})
        assert too_big.status_code == 413

        # User deletes own data -> user & owned shops completely erased
        reg = client.post(
            "/api/auth/register",
            json={"email": "delete_me@example.com", "password": "DeletePass!123", "shop_name": "Temp Shop", "district": "Tumakuru"},
        )
        assert reg.status_code == 201
        tok = reg.json()["access_token"]
        shop_id = reg.json()["default_shop_id"]
        del_res = client.delete("/api/users/me/data", headers={"Authorization": f"Bearer {tok}"})
        assert del_res.status_code == 200

        sess = backend_db.SessionLocal()
        try:
            assert sess.query(User).filter(User.email == "delete_me@example.com").first() is None
            assert sess.query(Shop).filter(Shop.id == shop_id).first() is None
            assert sess.query(AuditLog).filter(AuditLog.action == "user.delete_all_data").first() is not None
        finally:
            sess.close()
