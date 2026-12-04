"""Phase 0 regression tests (written failing first, then fixed)."""

from __future__ import annotations

import os
import sys
import types
from pathlib import Path
from unittest import mock

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from calc import detect_waste, estimate_consumption
from tests.conftest import make_appliance_df


def test_after_hours_uses_hours_not_boolean() -> None:
    """Bug #1: 180W sign, 12 h/day with 6 h after closing (open 15h) -> 32.4 kWh, not 64.8."""
    df = make_appliance_df(
        [
            {
                "name": "Shop Glow Sign Board",
                "watts": 180,
                "qty": 1,
                "hours_per_day": 12.0,
                "peak_hours": 4.0,
                "after_hours": 6.0,
                "category": "signage",
            }
        ]
    )
    est = estimate_consumption(df, days_per_month=30)
    assert est["total_kwh"] == pytest.approx(64.8)

    waste = detect_waste(est, tariff=8.0, days_per_month=30, operating_hours=15.0)
    after_items = [w for w in waste if w["issue"] == "After-hours usage"]
    assert len(after_items) == 1
    assert after_items[0]["kwh_wasted"] == pytest.approx(32.4)
    assert after_items[0]["rupees_per_month"] == pytest.approx(259.2)


def test_unified_audit_schema_and_explain_compatibility() -> None:
    """Bug #2: Unified audit schema feeds ai.explain.explain with actions & savings."""
    from ai.explain import explain_with_metadata
    from calc.schema import build_audit_results

    df = make_appliance_df(
        [
            {
                "name": "Glow Sign Board",
                "watts": 180,
                "qty": 1,
                "hours_per_day": 12.0,
                "peak_hours": 4.0,
                "after_hours": 6.0,
                "category": "signage",
            },
            {
                "name": "Fluorescent Tube Lights",
                "watts": 40,
                "qty": 6,
                "hours_per_day": 12.0,
                "peak_hours": 4.0,
                "after_hours": 0.0,
                "category": "lighting",
            },
        ]
    )

    audit = build_audit_results(
        appliances_df=df,
        actual_bill_inr=2500.0,
        actual_kwh=200.0,
        tariff={"type": "flat", "rate": 8.0, "fixed_charge": 100.0},
        days_per_month=30,
        operating_hours=15.0,
        city="Bengaluru",
        state="Karnataka",
        shop_name="Test Kirana",
        roof_area_sqft=300.0,
        solar_yield_kwh_per_kwp_day=4.6,
    )

    assert audit["monthly_bill_inr"] == pytest.approx(2500.0)
    assert len(audit["actions"]) >= 2
    assert audit["total_savings_inr_per_month"] > 0

    with mock.patch.dict(os.environ, {}, clear=True):
        explained = explain_with_metadata(audit, api_key="")
    assert explained["source"] == "template"
    assert "Glow Sign Board" in explained["text"]
    assert "Priority steps to lower your bill" in explained["text"]
    assert "₹" in explained["text"]


def test_ui_has_no_mock_engine_and_connects_real_data_and_ocr() -> None:
    """Bugs #3 & #4: ui/app.py uses calc/, data/, and ai/ocr.py without mock_* or _call_compat."""
    ui_source = (ROOT / "ui" / "app.py").read_text(encoding="utf-8")
    assert "def mock_" not in ui_source
    assert "def _call_compat" not in ui_source
    assert "tariffs.json" in ui_source
    assert "sample_shop.csv" in ui_source
    assert "extract_bill_data" in ui_source


def test_ui_escapes_untrusted_appliance_names_in_html() -> None:
    """Bug #5: User-provided appliance names are HTML-escaped before rendering."""
    from ui import app as ui_app

    payload = '<img src=x onerror="alert(1)">'
    escaped = ui_app._esc(payload)
    assert "<img" not in escaped
    assert "&lt;img" in escaped
    assert "&quot;" in escaped


def test_explain_uses_google_genai_sdk_and_configurable_model() -> None:
    """Bug #6: ai/explain.py uses google.genai Client (not google.generativeai) and GEMINI_MODEL."""
    from ai.explain import explain_with_metadata

    fake_resp = types.SimpleNamespace(text="Turn off your sign after closing to save ₹259/month.")
    fake_models = mock.MagicMock()
    fake_models.generate_content.return_value = fake_resp
    fake_client = types.SimpleNamespace(models=fake_models)
    fake_client_cls = mock.MagicMock(return_value=fake_client)

    fake_genai = types.ModuleType("google.genai")
    fake_genai.Client = fake_client_cls
    fake_types = types.ModuleType("google.genai.types")
    fake_types.GenerateContentConfig = mock.MagicMock(side_effect=lambda **kw: kw)
    fake_genai.types = fake_types

    fake_google = types.ModuleType("google")
    fake_google.genai = fake_genai

    results = {"monthly_bill_inr": 2500, "actions": [{"title": "Timer", "savings_inr_per_month": 259}]}
    with (
        mock.patch.dict(
            sys.modules,
            {
                "google": fake_google,
                "google.genai": fake_genai,
                "google.genai.types": fake_types,
            },
        ),
        mock.patch.dict(os.environ, {"GEMINI_MODEL": "gemini-3.8-flash"}),
    ):
        meta = explain_with_metadata(results, api_key="fake-key-123")

    assert meta["source"] == "gemini"
    assert meta["model"] == "gemini-3.8-flash"
    fake_client_cls.assert_called_once_with(api_key="fake-key-123")
    assert fake_models.generate_content.call_args.kwargs["model"] == "gemini-3.8-flash"


def test_ui_app_renders_without_runtime_exceptions() -> None:
    """Smoke test ui/app.py end-to-end via Streamlit AppTest with no uncaught exceptions."""
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(ROOT / "ui" / "app.py"), default_timeout=20)
    at.run()
    assert not at.exception, f"UI raised exception: {at.exception}"
    assert not at.error, f"UI displayed error: {at.error}"

