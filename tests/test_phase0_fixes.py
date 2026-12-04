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
    user = database.get_user_by_username("kirana_demo")
    assert user is not None
    u, profile, appliances = database.get_shop_data(user.id)
    assert u is not None and profile is not None
    city_yields = {c["city"]: c for c in database.get_city_solar_yields()}

    analytics = calculations.compute_shop_analytics(u, profile, appliances, city_yields)
    assert "series" in analytics["solar_payback"]
    assert len(analytics["solar_payback"]["series"]["solar_only"]) == 26
    assert all(not isinstance(v, bool) for v in analytics["raw_df"]["after_hours"])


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
