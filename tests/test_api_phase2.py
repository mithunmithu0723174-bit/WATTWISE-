"""Phase 2 FastAPI backend, SQLite/PostgreSQL persistence, and calc/ parity tests."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend import db as backend_db
from backend.config import normalize_database_url
from backend.deps import hash_password
from backend.main import create_app
from backend.models import User


@pytest.fixture()
def api_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    db_path = tmp_path / "phase2_test.db"
    test_url = f"sqlite:///{db_path.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", test_url)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    eng = backend_db.configure_database(test_url)
    backend_db.init_db(eng)
    app = create_app()
    with TestClient(app) as client:
        yield client


def test_database_url_normalization_supports_sqlite_and_postgres(monkeypatch: pytest.MonkeyPatch) -> None:
    from api.index import app as vercel_app
    from backend.config import parse_allowed_origins

    assert vercel_app.title == "WattWise API"
    assert normalize_database_url("postgres://user:pass@db.example.com:5432/wattwise").startswith("postgresql+psycopg://")
    assert normalize_database_url("postgresql://user:pass@localhost/wattwise").startswith("postgresql+psycopg://")
    assert normalize_database_url("sqlite:///./dev.db") == "sqlite:///./dev.db"

    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("POSTGRES_URL", "postgres://neon:pw@ep-1.aws.neon.tech/wattwise?sslmode=require")
    assert normalize_database_url().startswith("postgresql+psycopg://neon:pw@")

    import tempfile

    monkeypatch.delenv("POSTGRES_URL", raising=False)
    monkeypatch.setenv("VERCEL", "1")
    expected_tmp = f"sqlite:///{(Path(tempfile.gettempdir()) / 'wattwise_api.db').as_posix()}"
    assert normalize_database_url() == expected_tmp

    monkeypatch.setenv("VERCEL_URL", "wattwise-preview.vercel.app")
    assert "https://wattwise-preview.vercel.app" in parse_allowed_origins()


def test_reference_endpoints_presets_districts_and_tariffs(api_client: TestClient) -> None:
    h = api_client.get("/api/health")
    assert h.status_code == 200
    assert h.json()["database"] == "sqlite"

    presets = api_client.get("/api/presets").json()["presets"]
    assert len(presets) == 3
    assert presets[0]["district"] == "Bengaluru Urban"
    assert presets[0]["escom"] == "BESCOM"

    districts = api_client.get("/api/tariffs/districts").json()["districts"]
    assert len(districts) == 31
    assert any(d["district"] == "Dharwad" and d["escom"] == "HESCOM" for d in districts)

    ka = api_client.get("/api/tariffs/karnataka").json()
    assert len(ka["db_schedules"]) >= 10
    assert ka["catalog"]["electricity_tax"]["rate_pct"] == pytest.approx(9.0)


def test_audit_parity_numeric_after_hours_and_no_tod_waste(api_client: TestClient) -> None:
    payload = {
        "shop_name": "Signage Check Shop",
        "business_type": "Kirana / Grocery",
        "district": "Bengaluru Urban",
        "sanctioned_load_kw": 5.0,
        "billing_month": "2026-11",
        "actual_kwh": 300.0,
        "actual_bill_rs": 3500.0,
        "operating_days": 30,
        "open_hours": 15.0,
        "roof_area_sqft": 320.0,
        "appliances": [
            {
                "name": "Neon Sign Board",
                "watts": 180.0,
                "qty": 1,
                "hours_per_day": 12.0,
                "peak_hours": 4.0,
                "after_hours": 6.0,
                "category": "Signage",
            }
        ],
    }
    resp = api_client.post("/api/calc/audit", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["tariff_spec"]["type"] == "flat"
    waste = data["waste"]["items"]
    after_items = [w for w in waste if w["issue"] == "After-hours usage"]
    assert len(after_items) == 1
    # 180 W * 12 h * 30 / 1000 = 64.8 kWh uncalibrated, scaled to actual 300 -> 300 * 0.5 = 150? Wait:
    # Verify exact uncalibrated proportional sign check directly with 64.8 kWh billed
    payload["actual_kwh"] = 64.8
    resp2 = api_client.post("/api/calc/audit", json=payload)
    after2 = [w for w in resp2.json()["waste"]["items"] if w["issue"] == "After-hours usage"][0]
    assert after2["kwh_wasted"] == pytest.approx(32.4, rel=1e-3)
    assert not any("peak" in w["issue"].lower() for w in resp2.json()["waste"]["items"])

    # Explain works without Gemini API key
    exp = api_client.post("/api/ai/explain", json={"audit_result": data["audit_result"]})
    assert exp.status_code == 200
    assert exp.json()["source"] == "template"
    assert "Signage Check Shop" in exp.json()["text"]


def test_schedule_compare_and_solar_endpoints(api_client: TestClient) -> None:
    before = [
        {"name": "Shop Signage", "watts": 200, "qty": 1, "hours_per_day": 14, "peak_hours": 4, "after_hours": 4, "category": "Signage"}
    ]
    after = [
        {"name": "Shop Signage", "watts": 200, "qty": 1, "hours_per_day": 10, "peak_hours": 3, "after_hours": 0, "category": "Signage"}
    ]
    sched = api_client.post(
        "/api/calc/schedule-compare",
        json={"before_appliances": before, "after_appliances": after, "district": "Mysuru", "sanctioned_load_kw": 3.0, "billing_month": "2026-11", "operating_days": 30},
    )
    assert sched.status_code == 200
    assert sched.json()["escom"] == "CESC"
    assert sched.json()["kwh_saved"] == pytest.approx(24.0, rel=1e-3)
    assert sched.json()["rupees_saved"] > 0

    sol = api_client.post(
        "/api/calc/solar-evaluate",
        json={"district": "Dakshina Kannada", "monthly_kwh": 1200, "roof_area_sqft": 1200, "sanctioned_load_kw": 4.0, "billing_month": "2026-11"},
    )
    assert sol.status_code == 200
    sol_data = sol.json()
    assert sol_data["escom"] == "MESCOM"
    assert sol_data["sizing"]["recommended_kwp"] <= 4.0
    solar_case = sol_data["evaluation"]["cases"]["solar_only"]
    assert solar_case["subsidy_inr"] == pytest.approx(0.0)
    assert solar_case["annual_savings_inr"] > 10_000.0
    assert solar_case["payback_years"] is not None and solar_case["payback_years"] < 10.0


def test_auth_shops_consent_bills_forecast_ocr_and_admin(api_client: TestClient) -> None:
    # Owner A signs up
    reg_a = api_client.post(
        "/api/auth/register",
        json={"email": "owner_a@example.com", "password": "StrongPassword!123", "preferred_lang": "kn", "shop_name": "Asha Mart", "district": "Bengaluru Urban"},
    )
    assert reg_a.status_code == 201
    tok_a = reg_a.json()["access_token"]
    shop_a_id = reg_a.json()["default_shop_id"]
    hdr_a = {"Authorization": f"Bearer {tok_a}"}

    # Owner B signs up
    reg_b = api_client.post(
        "/api/auth/register",
        json={"email": "owner_b@example.com", "password": "StrongPassword!123", "preferred_lang": "en", "shop_name": "Bala Bakery", "district": "Dharwad"},
    )
    assert reg_b.status_code == 201
    hdr_b = {"Authorization": f"Bearer {reg_b.json()['access_token']}"}

    # Owner B cannot access Owner A's shop
    assert api_client.get(f"/api/shops/{shop_a_id}", headers=hdr_b).status_code == 403

    # Consent required before saving bills
    no_consent = api_client.post(
        f"/api/shops/{shop_a_id}/bills",
        headers=hdr_a,
        json={"billing_month": "2026-09", "units_kwh": 1000, "total_bill_inr": 8800, "consent": False},
    )
    assert no_consent.status_code == 400

    # Forecast requires >= 3 bills
    for m, u, amt in [("2026-09", 1000, 8800), ("2026-10", 1040, 9100)]:
        r = api_client.post(
            f"/api/shops/{shop_a_id}/bills",
            headers=hdr_a,
            json={"billing_month": m, "units_kwh": u, "total_bill_inr": amt, "consent": True},
        )
        assert r.status_code == 201

    fc_low = api_client.get(f"/api/shops/{shop_a_id}/forecast", headers=hdr_a)
    assert fc_low.status_code == 200
    assert fc_low.json()["status"] == "insufficient_data"

    # Add 3rd bill with spike -> anomaly detected
    r3 = api_client.post(
        f"/api/shops/{shop_a_id}/bills",
        headers=hdr_a,
        json={"billing_month": "2026-11", "units_kwh": 1600, "total_bill_inr": 13500, "consent": True},
    )
    assert r3.status_code == 201
    fc_ok = api_client.get(f"/api/shops/{shop_a_id}/forecast", headers=hdr_a).json()
    assert fc_ok["status"] == "ready"
    assert fc_ok["anomaly_detected"] is True

    # OCR upload validates magic bytes and non-image rejection
    bad_upload = api_client.post(
        "/api/bills/ocr",
        files={"file": ("evil.png", b"not-a-real-image", "image/png")},
    )
    assert bad_upload.status_code == 400

    img = Image.new("RGB", (120, 60), color=(255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    ok_upload = api_client.post(
        "/api/bills/ocr",
        files={"file": ("bill.png", buf.getvalue(), "image/png")},
    )
    assert ok_upload.status_code == 200
    assert ok_upload.json()["requires_confirmation"] is True

    # Non-admin blocked from /api/admin/*
    assert api_client.get("/api/admin/overview", headers=hdr_a).status_code == 403

    # Create admin directly in test DB and update monthly FPPCA
    sess = backend_db.SessionLocal()
    try:
        sess.add(User(email="admin@example.com", password_hash=hash_password("AdminPass!999"), role="admin"))
        sess.commit()
    finally:
        sess.close()

    adm_login = api_client.post("/api/auth/login", json={"email": "admin@example.com", "password": "AdminPass!999"})
    assert adm_login.status_code == 200
    adm_hdr = {"Authorization": f"Bearer {adm_login.json()['access_token']}"}
    ov = api_client.get("/api/admin/overview", headers=adm_hdr)
    assert ov.status_code == 200
    assert len(ov.json()["tariffs"]) >= 10

    up_fppca = api_client.put(
        "/api/admin/fppca",
        headers=adm_hdr,
        json={
            "escom": "BESCOM",
            "billing_month": "2026-11",
            "fppca_inr_per_kwh": 0.20,
            "source_url": "https://bescom.karnataka.gov.in/",
            "effective_date": "2026-11-01",
            "last_checked_date": "2026-12-05",
            "verification_status": "verified",
        },
    )
    assert up_fppca.status_code == 200
    assert up_fppca.json()["fppca"]["rate"] == pytest.approx(0.20)
