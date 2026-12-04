"""Phase 0 regression tests written TDD-first for all 6 identified issues."""

from __future__ import annotations

import inspect
import os
import sys
import types
from pathlib import Path
from unittest import mock

import pandas as pd
import pytest

from ai import explain as ai_explain
from calc.consumption import calibrate, estimate_consumption, monthly_cost, validate_appliance_df
from calc.schedule import compare_schedule
from calc.solar import evaluate_solar
from calc.waste import detect_waste


def test_after_hours_uses_numeric_hours_exact_32_4_kwh() -> None:
    """180W sign, 12h/day with 6h after closing on 15h open shop -> 32.4 kWh/30d."""
    df = pd.DataFrame(
        [
            {
                "name": "Shop Glow Sign",
                "watts": 180.0,
                "qty": 1,
                "hours_per_day": 12.0,
                "peak_hours": 0.0,
                "after_hours": 6.0,
                "category": "Signage",
            }
        ]
    )
    findings = detect_waste(df, tariff=8.0, days_per_month=30.0, operating_hours=15.0)
    after_items = [item for item in findings if item["issue"] == "After-hours usage"]
    assert len(after_items) == 1
    assert after_items[0]["kwh_wasted"] == pytest.approx(32.4)
    assert after_items[0]["rupees_per_month"] == pytest.approx(32.4 * 8.0)

    # Booleans must be rejected so numeric hours cannot silently collapse to True/False.
    bad_df = df.copy()
    bad_df["after_hours"] = [True]
    with pytest.raises(ValueError, match="after_hours"):
        validate_appliance_df(bad_df)


def test_canonical_audit_schema_works_between_ui_and_explain() -> None:
    """One shared AuditResult schema must feed both UI action plan and ai/explain.py."""
    from calc.schema import build_audit_result

    df = pd.DataFrame(
        [
            {
                "name": "Old 40W Tube Lights",
                "watts": 40.0,
                "qty": 4,
                "hours_per_day": 12.0,
                "peak_hours": 3.0,
                "after_hours": 2.0,
                "category": "Lighting",
            },
            {
                "name": "1.5-Ton Split AC",
                "watts": 1600.0,
                "qty": 1,
                "hours_per_day": 8.0,
                "peak_hours": 3.0,
                "after_hours": 0.0,
                "category": "Cooling",
            },
        ]
    )
    tariff = 8.5
    est = estimate_consumption(df, days_per_month=30)
    cal = calibrate(est, actual_kwh=500.0)
    cost = monthly_cost(cal, tariff=tariff)
    waste = detect_waste(cal, tariff=tariff)
    after_df = df.copy()
    after_df.loc[0, "hours_per_day"] = 10.0
    after_df.loc[0, "after_hours"] = 0.0
    sched = compare_schedule(df, after_df, tariff=tariff)
    solar_eval = evaluate_solar(monthly_kwh=500.0, tariff=tariff, solar_yield=4.6, system_kwp=3.0)

    audit = build_audit_result(
        shop_name="Test Kirana",
        city="Bengaluru",
        tariff_label="Flat ₹8.50/kWh",
        actual_bill_inr=4250.0,
        est_result=est,
        cal_result=cal,
        cost_result=cost,
        waste_items=waste,
        schedule_result=sched,
        solar_eval=solar_eval,
    )

    assert audit["monthly_bill_inr"] == pytest.approx(4250.0)
    assert audit["monthly_kwh"] == pytest.approx(500.0)
    assert len(audit["actions"]) >= 1
    assert all("formula" in act and act["formula"] for act in audit["actions"])

    explanation = ai_explain.template_explain(audit)
    assert "Test Kirana" in explanation
    assert "₹4,250" in explanation
    assert "Priority steps to lower your bill" in explanation
    assert "actual_bill_rs" not in explanation


def test_ui_loads_sample_csvs_tariffs_json_and_ocr() -> None:
    """UI must load presets from data/sample_*.csv, tariffs from data/tariffs.json, and wire OCR."""
    from ui import app as ui_app

    presets = ui_app.load_sample_presets()
    assert len(presets) >= 3
    shop_df = presets["Sample Grocery Shop"]["appliances_df"]
    assert est_kwh_sum(shop_df) == pytest.approx(1559.055, rel=1e-3)

    tariffs = ui_app.load_tariffs_catalog()
    assert "karnataka" in tariffs["states"]
    assert tariffs["is_approximate"] is True

    # OCR helper must exist and handle missing/invalid input without crashing.
    ocr_res = ui_app.run_bill_ocr(b"not-an-image")
    assert set(["units_kwh", "amount_inr", "error"]).issubset(ocr_res.keys())


def est_kwh_sum(df: pd.DataFrame) -> float:
    return float((df["watts"] * df["qty"] * df["hours_per_day"] * 30.0 / 1000.0).sum())


def test_ui_has_no_mock_engine_or_call_compat() -> None:
    """Duplicate mock_* engine and silent _call_compat layer must be removed from ui/app.py."""
    from ui import app as ui_app

    src = inspect.getsource(ui_app)
    forbidden = [
        "def mock_estimate_consumption",
        "def mock_calibrate",
        "def mock_monthly_cost",
        "def mock_detect_waste",
        "def mock_compare_schedule",
        "def mock_get_solar_yield",
        "def mock_evaluate_solar",
        "def mock_payback_curve",
        "def mock_explain",
        "def _call_compat",
        "def _optional_import",
    ]
    for marker in forbidden:
        assert marker not in src, f"Found forbidden duplicate/compat helper: {marker}"


def test_ui_escapes_untrusted_html_in_cards() -> None:
    """Appliance names and strings placed inside HTML cards must be HTML-escaped."""
    from ui import app as ui_app

    payload = '<img src=x onerror="alert(1)">'
    waste_html = ui_app.format_waste_card_html(
        idx=1,
        item={
            "severity": "High",
            "category": "<script>x</script>",
            "title": payload,
            "monthly_savings_rs": 500.0,
            "annual_savings_rs": 6000.0,
            "upfront_cost_rs": 0.0,
            "payback_months": 0.0,
            "fix_action": "Turn off <b>now</b>",
        },
    )
    assert "<img" not in waste_html
    assert "<script>" not in waste_html
    assert "&lt;img" in waste_html
    assert "&lt;script&gt;" in waste_html

    action_html = ui_app.format_action_card_html(
        {
            "rank": 1,
            "category": "<svg onload=alert(1)>",
            "action": payload,
            "monthly_savings_rs": 500.0,
            "annual_savings_rs": 6000.0,
            "upfront_cost_rs": 0.0,
            "payback_months": 0.0,
            "why": "<script>bad()</script>",
        }
    )
    assert "<img" not in action_html
    assert "<svg" not in action_html
    assert "<script>" not in action_html


def test_essential_cctv_and_freezer_exempt_from_after_hours_shutoff_and_equipment_cost_not_zero() -> None:
    """24/7 freezers and CCTV must not trigger turn-off waste, and hardware upgrades should not fake ₹0 cost."""
    from calc.schema import build_audit_result
    from ui import app as ui_app

    df = pd.DataFrame(
        [
            {
                "name": "Deep Freezer 1",
                "watts": 220.0,
                "qty": 1,
                "hours_per_day": 24.0,
                "peak_hours": 4.0,
                "after_hours": 10.0,
                "category": "Refrigeration",
            },
            {
                "name": "CCTV DVR & Router",
                "watts": 55.0,
                "qty": 1,
                "hours_per_day": 24.0,
                "peak_hours": 4.0,
                "after_hours": 10.0,
                "category": "IT & Billing",
            },
            {
                "name": "1.5-Ton Split AC (Non-Inverter)",
                "watts": 1650.0,
                "qty": 1,
                "hours_per_day": 9.0,
                "peak_hours": 3.0,
                "after_hours": 0.0,
                "category": "Cooling",
            },
        ]
    )
    findings = detect_waste(df, tariff=8.0)
    after_issues = [f for f in findings if f["issue"] == "After-hours usage"]
    assert after_issues == []

    audit = build_audit_result(waste_items=findings)
    ac_action = audit["actions"][0]
    assert ac_action["cost_inr"] is None
    html_card = ui_app.format_action_card_html(ac_action)
    assert "Free / Immediate" not in html_card
    assert "Varies by model" in html_card


def test_saas_calculations_bridge_uses_numeric_after_hours_and_payback_series(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify calculations.py + database.py work cleanly with numeric after_hours and calc/solar payback_curve."""
    import calculations
    import database
    from calc import solar

    # Isolate SQLite DB and PVGIS cache in tmp_path
    db_file = tmp_path / "test_wattwise.db"
    test_engine = database.create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False}, future=True)
    test_session_local = database.sessionmaker(bind=test_engine, autoflush=False, autocommit=False, expire_on_commit=False)
    monkeypatch.setattr(database, "engine", test_engine)
    monkeypatch.setattr(database, "SessionLocal", test_session_local)
    monkeypatch.setattr(solar, "DEFAULT_CACHE_PATH", str(tmp_path / "pvgis.json"))
    solar.clear_yield_cache(str(tmp_path / "pvgis.json"))

    database.init_db()
    # Real-world product: no demo or default-password accounts may be auto-seeded.
    assert database.get_user_by_username("kirana_demo") is None
    assert database.get_user_by_username("admin") is None

    created = database.create_shop_user(
        username="patel_kirana",
        password="StrongPass#2026",
        shop_name="Patel Kirana Store",
        city="Bengaluru",
        template_name="Sample Grocery Shop",
    )
    u, profile, appliances = database.get_shop_data(created.id)
    assert u is not None and profile is not None
    city_yields = {c["city"]: c for c in database.get_city_solar_yields()}

    analytics = calculations.compute_shop_analytics(u, profile, appliances, city_yields)
    assert "series" in analytics["solar_payback"]
    assert len(analytics["solar_payback"]["series"]["solar_only"]) == 26
    assert all(not isinstance(v, bool) for v in analytics["raw_df"]["after_hours"])
    assert "audit_result" in analytics
    assert analytics["audit_result"]["monthly_bill_inr"] == pytest.approx(float(profile.monthly_bill))


def test_ai_explain_uses_google_genai_and_configurable_model() -> None:
    """ai/explain.py must use google-genai Interactions API, current Gemini 4/3.5 models, and .env.example."""
    repo_root = Path(__file__).resolve().parent.parent
    env_example = repo_root / ".env.example"
    assert env_example.is_file(), ".env.example must exist"
    env_text = env_example.read_text(encoding="utf-8")
    assert "GEMINI_API_KEY" in env_text
    assert "GEMINI_MODEL" in env_text

    # Default model must not be a deprecated 2.5/2.0/1.5 series model
    assert not ai_explain.DEFAULT_GEMINI_MODEL.startswith(("gemini-2.5", "gemini-2.0", "gemini-1.5"))
    src = inspect.getsource(ai_explain)
    assert "google.generativeai" not in src

    fake_interaction = types.SimpleNamespace(output_text="Save ₹500/month by switching off signage.")
    fake_client_instance = mock.MagicMock()
    fake_client_instance.interactions.create.return_value = fake_interaction

    fake_genai_mod = types.ModuleType("google.genai")
    fake_genai_mod.Client = mock.MagicMock(return_value=fake_client_instance)
    fake_google_pkg = types.ModuleType("google")
    fake_google_pkg.genai = fake_genai_mod

    with (
        mock.patch.dict(sys.modules, {"google": fake_google_pkg, "google.genai": fake_genai_mod}),
        mock.patch.dict(os.environ, {"GEMINI_MODEL": "gemini-3.5-flash-lite"}, clear=False),
    ):
        meta = ai_explain.explain_with_metadata({"monthly_bill_inr": 1000}, api_key="test-key")

    assert meta["source"] == "gemini"
    assert meta["model"] == "gemini-3.5-flash-lite"
    assert "₹500/month" in meta["text"]
    fake_genai_mod.Client.assert_called_once_with(api_key="test-key")
    call_kwargs = fake_client_instance.interactions.create.call_args.kwargs
    assert call_kwargs["model"] == "gemini-3.5-flash-lite"
    assert call_kwargs["store"] is False


def test_no_demo_users_or_default_passwords_in_db_and_auth(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Real-world orientation: no seeded demo users, one-click demo buttons, or hardcoded passwords."""
    import auth
    import create_admin
    import database

    db_file = tmp_path / "clean_wattwise.db"
    test_engine = database.create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False}, future=True)
    test_session_local = database.sessionmaker(bind=test_engine, autoflush=False, autocommit=False, expire_on_commit=False)
    monkeypatch.setattr(database, "engine", test_engine)
    monkeypatch.setattr(database, "SessionLocal", test_session_local)

    database.init_db()
    assert database.get_user_by_username("kirana_demo") is None
    assert database.get_user_by_username("admin") is None
    assert database.get_all_shops_with_details() == []

    auth_src = inspect.getsource(auth)
    for forbidden in ("kirana_demo", "demo123", "admin123", "Quick Demo Access", "Demo Shop Owner", "Demo Platform Admin"):
        assert forbidden not in auth_src

    db_src = inspect.getsource(database)
    for forbidden in ("kirana_demo", "demo123", "admin123"):
        assert forbidden not in db_src

    # First admin must be created explicitly via CLI helper without a default password.
    with pytest.raises(ValueError):
        create_admin.create_admin_account(username="ops_admin", password="123")
    admin_user = create_admin.create_admin_account(username="ops_admin", password="RealAdminPass#2026", city="Bengaluru")
    assert admin_user.role == "admin"
    assert database.authenticate_user("ops_admin", "RealAdminPass#2026") is not None


def test_shop_portal_preserves_numeric_after_hours(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """views/shop_portal.py must keep after_hours as numeric float hours, never bool."""
    import database
    from views import shop_portal

    db_file = tmp_path / "shop_hours.db"
    test_engine = database.create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False}, future=True)
    test_session_local = database.sessionmaker(bind=test_engine, autoflush=False, autocommit=False, expire_on_commit=False)
    monkeypatch.setattr(database, "engine", test_engine)
    monkeypatch.setattr(database, "SessionLocal", test_session_local)

    database.init_db()
    owner = database.create_shop_user(
        username="sign_shop",
        password="StrongPass#2026",
        shop_name="Sign Shop",
        city="Bengaluru",
    )
    database.save_shop_profile(
        owner.id,
        shop_name="Sign Shop",
        city="Bengaluru",
        business_type="Kirana & General Store",
        monthly_bill=518.4,
        monthly_units=64.8,
        roof_area_sqft=300.0,
        operating_days=30,
        open_hour=7,
        close_hour=22,
        tariff_type="flat",
        normal_rate=8.0,
        peak_rate=8.0,
        fixed_charge=235.0,
        duty_tax_pct=9.0,
    )
    database.replace_appliances(
        owner.id,
        [
            {
                "name": "Shop Glow Sign",
                "watts": 180.0,
                "quantity": 1,
                "daily_hours": 12.0,
                "peak_hours": 0.0,
                "after_hours": 6.0,
                "category": "Signage",
            }
        ],
    )

    bundle = shop_portal._load_shop_bundle.__wrapped__(owner.id, 0)
    assert bundle is not None
    app_row = bundle["appliances"][0]
    assert not isinstance(app_row.after_hours, bool)
    assert app_row.after_hours == pytest.approx(6.0)
    ah_waste = [w for w in bundle["analytics"]["waste_items"] if w["issue"] == "After-hours usage"]
    assert len(ah_waste) == 1
    assert ah_waste[0]["kwh_wasted"] == pytest.approx(32.4)


def test_portals_escape_untrusted_html_in_headers_and_cards() -> None:
    """Both views/shop_portal.py and views/admin_portal.py must escape untrusted strings in HTML."""
    from views import admin_portal, shop_portal

    xss = '<img src=x onerror="alert(1)"><script>x()</script>'
    for mod in (shop_portal, admin_portal):
        kpi = mod._kpi_card(xss, xss, xss)
        assert "<img" not in kpi and "<script>" not in kpi
        assert "&lt;img" in kpi and "&lt;script&gt;" in kpi

        hdr = mod._section_header_html("bolt", xss, xss)
        assert "<img" not in hdr and "<script>" not in hdr
        assert "&lt;img" in hdr and "&lt;script&gt;" in hdr

        prof = mod._sidebar_profile_html(xss, xss)
        assert "<img" not in prof and "<script>" not in prof
        assert "&lt;img" in prof and "&lt;script&gt;" in prof


def test_shop_portal_connects_tariffs_templates_ocr_and_explain() -> None:
    """SaaS portal must expose data/sample_*.csv templates, data/tariffs.json, ai/ocr, and ai/explain."""
    from views import shop_portal

    src = inspect.getsource(shop_portal)
    assert "explain_with_metadata" in src
    assert "extract_bill_data" in src or "run_bill_ocr" in src
    assert "load_tariffs_catalog" in src
    assert "load_sample_presets" in src


def test_chatbot_uses_google_genai_only_without_openai() -> None:
    """chatbot.py must use google-genai (no openai), respect GEMINI_MODEL, and return metadata."""
    import chatbot

    src = inspect.getsource(chatbot)
    assert "openai" not in src.lower()

    fake_interaction = types.SimpleNamespace(output_text="Your after-hours sign costs ₹259/month.")
    fake_client_instance = mock.MagicMock()
    fake_client_instance.interactions.create.return_value = fake_interaction
    fake_genai_mod = types.ModuleType("google.genai")
    fake_genai_mod.Client = mock.MagicMock(return_value=fake_client_instance)
    fake_google_pkg = types.ModuleType("google")
    fake_google_pkg.genai = fake_genai_mod

    profile = types.SimpleNamespace(
        business_type="Kirana & General Store",
        monthly_bill=3000.0,
        monthly_units=400.0,
        roof_area_sqft=300.0,
        tariff_type="flat",
        normal_rate=8.0,
        peak_rate=8.0,
        fixed_charge=235.0,
        open_hour=7,
        close_hour=22,
    )
    analytics = {
        "calibrated_df": pd.DataFrame(
            [{"name": "Sign", "kwh_month": 64.8, "cost_month": 518.4, "watts": 180.0, "qty": 1, "hours_per_day": 12.0, "after_hours": 6.0}]
        ),
        "waste_items": [],
        "solar_eval": {"battery_kwh": 0.0, "cases": {"solar_only": {"upfront_cost_inr": 0.0, "annual_savings_inr": 0.0, "payback_years": None}, "solar_plus_battery": {"upfront_cost_inr": 0.0, "annual_savings_inr": 0.0, "payback_years": None}}},
        "solar_sizing": {"recommended_kwp": 1.5, "estimated_monthly_generation_kwh": 200.0},
        "solar_yield": 4.5,
        "effective_rate": 7.5,
        "connected_load_kw": 0.18,
        "roof_area_m2": 27.87,
        "total_waste_rs": 0.0,
        "total_waste_kwh": 0.0,
        "after_hours_waste_rs": 0.0,
        "subsidy_info": "Standard",
        "cost_res": {"peak_kwh": 0.0, "peak_cost": 0.0, "off_peak_kwh": 64.8, "off_peak_cost": 518.4},
    }

    with (
        mock.patch.dict(sys.modules, {"google": fake_google_pkg, "google.genai": fake_genai_mod}),
        mock.patch.dict(os.environ, {"GEMINI_API_KEY": "test-key", "GEMINI_MODEL": "gemini-3.5-flash-lite"}, clear=False),
    ):
        meta = chatbot.ask_energy_advisor_with_metadata(
            "Where is power wasted?",
            [],
            {"shop_name": "Test Shop", "city": "Bengaluru"},
            profile,
            analytics,
        )
    assert meta["source"] == "gemini"
    assert meta["model"] == "gemini-3.5-flash-lite"
    assert "₹259/month" in meta["text"]


def test_ocr_optional_gemini_vision_fallback_when_tesseract_missing() -> None:
    """When Tesseract is missing and allow_gemini_fallback=True with a key, Gemini Vision extracts confirmation fields."""
    from PIL import Image
    import io
    from ai import ocr as ai_ocr

    buf = io.BytesIO()
    Image.new("RGB", (60, 40), color="white").save(buf, format="PNG")
    img_bytes = buf.getvalue()

    class FakeTesseractNotFoundError(Exception):
        pass

    fake_pytesseract = types.ModuleType("pytesseract")
    fake_pytesseract.TesseractNotFoundError = FakeTesseractNotFoundError
    fake_pytesseract.pytesseract = types.SimpleNamespace(tesseract_cmd="tesseract")
    fake_pytesseract.image_to_string = mock.MagicMock(side_effect=FakeTesseractNotFoundError("missing"))

    fake_interaction = types.SimpleNamespace(output_text='{"units_kwh": 950, "amount_inr": 7450, "raw_text": "BESCOM 950 kWh Rs 7450"}')
    fake_client = mock.MagicMock()
    fake_client.interactions.create.return_value = fake_interaction
    fake_genai_mod = types.ModuleType("google.genai")
    fake_genai_mod.Client = mock.MagicMock(return_value=fake_client)
    fake_google_pkg = types.ModuleType("google")
    fake_google_pkg.genai = fake_genai_mod

    with (
        mock.patch.dict(sys.modules, {"pytesseract": fake_pytesseract, "google": fake_google_pkg, "google.genai": fake_genai_mod}),
        mock.patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}, clear=False),
    ):
        res = ai_ocr.extract_bill_data(img_bytes, allow_gemini_fallback=True)

    assert res["units_kwh"] == pytest.approx(950.0)
    assert res["amount_inr"] == pytest.approx(7450.0)
    assert res["source"] == "gemini_vision"
    assert res["needs_confirmation"] is True
    assert res["error"] is None


def test_brand_palette_jet_black_cerulean_neon_rose_consistent() -> None:
    """UI modules must use Jet Black (#09090B), Cerulean Blue (#0EA5E9/#007BA7), and Neon Rose (#FF2E93)."""
    import theme
    from ui import app as ui_app
    from ui import charts as ui_charts

    dark = theme.get_palette() if hasattr(theme, "get_palette") else {}
    assert dark["bg"] == "#09090B"
    assert dark["cerulean"] == "#0EA5E9"
    assert dark["neon_rose"] == "#FF2E93"

    charts_src = inspect.getsource(ui_charts)
    assert "#0F766E" not in charts_src
    assert "#0EA5E9" in charts_src or "#007BA7" in charts_src
    assert "#FF2E93" in charts_src

    ui_src = inspect.getsource(ui_app)
    assert "#0F766E" not in ui_src
    assert "theme" in ui_src
