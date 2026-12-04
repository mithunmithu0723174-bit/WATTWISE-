"""Unit and integration tests for Phase 1 Karnataka ESCOM LT-3(a) integration."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from calc.consumption import monthly_cost
from calc.solar import evaluate_solar, size_system
from calc.tariffs import (
    ESCOM_CODES,
    billing_fy_for_month,
    calculate_lt3a_bill,
    evaluate_bill_reproduction,
    list_karnataka_districts,
    load_karnataka_districts_data,
    load_karnataka_tariff_data,
    resolve_escom_for_district,
)
from calc.waste import detect_waste


def test_all_31_karnataka_districts_map_to_5_escoms() -> None:
    districts = list_karnataka_districts()
    assert len(districts) == 31

    counts = {code: 0 for code in ESCOM_CODES}
    for d in districts:
        resolved = resolve_escom_for_district(d)
        assert resolved["escom"] in ESCOM_CODES
        counts[resolved["escom"]] += 1

    assert counts == {
        "BESCOM": 8,
        "MESCOM": 4,
        "CESC": 5,
        "HESCOM": 7,
        "GESCOM": 7,
    }


@pytest.mark.parametrize(
    ("alias", "expected_district", "expected_escom"),
    [
        ("Bangalore", "Bengaluru Urban", "BESCOM"),
        ("Bengaluru", "Bengaluru Urban", "BESCOM"),
        ("Mysore", "Mysuru", "CESC"),
        ("Mangalore", "Dakshina Kannada", "MESCOM"),
        ("Hubli", "Dharwad", "HESCOM"),
        ("Belgaum", "Belagavi", "HESCOM"),
        ("Gulbarga", "Kalaburagi", "GESCOM"),
        ("Bellary", "Ballari", "GESCOM"),
        ("Vijayanagara", "Vijayanagara", "GESCOM"),
    ],
)
def test_district_aliases_and_escom_resolution(
    alias: str, expected_district: str, expected_escom: str
) -> None:
    res = resolve_escom_for_district(alias)
    assert res["district"] == expected_district
    assert res["escom"] == expected_escom


def test_fy_resolution_and_rate_conflict_evidence_metadata() -> None:
    ka = load_karnataka_tariff_data()
    assert ka["tod_applicable"] is False
    assert ka["gruha_jyothi_applicable_to_shops"] is False
    assert "fy2026_27_rate_conflict_resolution" in ka["evidence_notes"]

    for src in ka["sources"]:
        assert src["url"].startswith("https://")
        assert src["effective_date"]
        assert src["last_checked_date"]

    assert billing_fy_for_month("2025-12") == "FY2025-26"
    assert billing_fy_for_month("2026-03") == "FY2025-26"
    assert billing_fy_for_month("2026-04") == "FY2026-27"
    assert billing_fy_for_month("2026-11") == "FY2026-27"
    assert billing_fy_for_month("2027-03") == "FY2026-27"
    assert billing_fy_for_month("2027-06") == "FY2027-28"

    assert ka["lt3a_by_fy"]["FY2025-26"]["energy_charge_inr_per_kwh"] == pytest.approx(7.10)
    assert ka["lt3a_by_fy"]["FY2025-26"]["fixed_charge_inr_per_kw"] == pytest.approx(235.0)
    assert ka["lt3a_by_fy"]["FY2025-26"]["pg_surcharge_inr_per_kwh"] == pytest.approx(0.36)

    assert ka["lt3a_by_fy"]["FY2026-27"]["energy_charge_inr_per_kwh"] == pytest.approx(6.80)
    assert ka["lt3a_by_fy"]["FY2026-27"]["fixed_charge_inr_per_kw"] == pytest.approx(215.0)
    assert ka["lt3a_by_fy"]["FY2026-27"]["demand_based_fixed_charge_inr_per_kw"] == pytest.approx(235.0)
    assert ka["lt3a_by_fy"]["FY2026-27"]["pg_surcharge_inr_per_kwh"] == pytest.approx(0.35)


def test_itemized_lt3a_bill_bescom_and_hescom_hand_checked() -> None:
    # Case 1: BESCOM FY2026-27 (2026-11), 5 kW, 500 kWh, FPPCA unverified (defaults 0.0)
    # Energy: 500 * 6.80 = 3400.00
    # Fixed: 5.0 * 215.0 = 1075.00
    # FPPCA: 0.00 (unverified)
    # P&G: 500 * 0.35 = 175.00
    # Tax: 9% * (3400 + 1075) = 402.75
    # Exact = 5052.75 -> KERC rounded = 5053.0
    bescom_bill = calculate_lt3a_bill(
        "Bengaluru Urban",
        sanctioned_load_kw=5.0,
        units_kwh=500.0,
        billing_month="2026-11",
    )
    assert bescom_bill["escom"] == "BESCOM"
    assert bescom_bill["tod_applicable"] is False
    assert bescom_bill["gruha_jyothi_eligible"] is False
    assert bescom_bill["pm_surya_ghar_eligible"] is False
    assert bescom_bill["energy_charge_rs"] == pytest.approx(3400.0)
    assert bescom_bill["fixed_charge_rs"] == pytest.approx(1075.0)
    assert bescom_bill["fppca_charge_rs"] == pytest.approx(0.0)
    assert bescom_bill["fppca_status"] == "unverified"
    assert bescom_bill["pg_surcharge_rs"] == pytest.approx(175.0)
    assert bescom_bill["electricity_tax_rs"] == pytest.approx(402.75)
    assert bescom_bill["total_exact_rs"] == pytest.approx(5052.75)
    assert bescom_bill["total_bill_rs"] == pytest.approx(5053.0)
    assert any("FPPCA" in item for item in bescom_bill["unverified_items"])
    assert len(bescom_bill["line_items"]) == 6

    # Case 2: HESCOM Dec 2026 verified FPPCA (-₹0.14/kWh), 4.0 kW, 1000 kWh
    # Energy: 1000 * 6.80 = 6800.00
    # Fixed: 4.0 * 215.0 = 860.00
    # FPPCA: 1000 * (-0.14) = -140.00 [verified]
    # P&G: 1000 * 0.35 = 350.00
    # Tax: 9% * (6800 + 860) = 689.40
    # Exact = 8559.40 -> KERC rounded = 8559.0
    hescom_bill = calculate_lt3a_bill(
        "Dharwad",
        sanctioned_load_kw=4.0,
        units_kwh=1000.0,
        billing_month="2026-12",
    )
    assert hescom_bill["escom"] == "HESCOM"
    assert hescom_bill["fppca_status"] == "verified"
    assert hescom_bill["fppca_charge_rs"] == pytest.approx(-140.0)
    assert hescom_bill["unverified_items"] == []
    assert hescom_bill["total_exact_rs"] == pytest.approx(8559.40)
    assert hescom_bill["total_bill_rs"] == pytest.approx(8559.0)


def test_fy25_26_rp08_and_apr_trueup_adjustments() -> None:
    # RP-08 applies to FY2025-26 (e.g. 2026-02)
    bill_25 = calculate_lt3a_bill(
        "Mysuru",
        sanctioned_load_kw=3.0,
        units_kwh=400.0,
        billing_month="2026-02",
        fppca_rs_per_kwh=0.25,
    )
    assert bill_25["escom"] == "CESC"
    assert bill_25["energy_rate_rs_per_kwh"] == pytest.approx(7.10)
    assert bill_25["fixed_rate_rs_per_kw"] == pytest.approx(235.0)
    assert bill_25["pg_surcharge_rate_rs_per_kwh"] == pytest.approx(0.36)
    assert bill_25["fppca_status"] == "user_entered"
    assert bill_25["fppca_charge_rs"] == pytest.approx(100.0)

    # Optional rural panchayat rebate + FY25 APR true-up baseline
    bill_rural = calculate_lt3a_bill(
        "Mandya",
        sanctioned_load_kw=2.0,
        units_kwh=300.0,
        billing_month="2026-07",
        fy25_avg_monthly_kwh=300.0,
        rural_panchayat_rebate=True,
    )
    assert bill_rural["rural_rebate_rs"] == pytest.approx(-60.0)
    # CESC APR true-up = +15 paise/kWh on FY25 baseline -> 300 * 0.15 = +45.00
    assert bill_rural["apr_fy25_trueup_rs"] == pytest.approx(45.0)
    assert bill_rural["other_adjustments_rs"] == pytest.approx(-15.0)


def test_bill_reproduction_tolerance_and_no_lt3_tod_waste() -> None:
    sample_bill = calculate_lt3a_bill(
        "Bengaluru Urban",
        sanctioned_load_kw=5.0,
        units_kwh=1559.0,
        billing_month="2026-11",
    )
    # Verify Sample Grocery Shop demo bill matches within 2%
    repro = evaluate_bill_reproduction(actual_bill_rs=13273.0, calculated_bill_rs=sample_bill["total_bill_rs"])
    assert repro["within_tolerance"] is True
    assert repro["diff_pct"] <= 2.0

    # Ensure UI Kirana preset uses Flat Karnataka LT-3(a), zero ToD peak waste
    os.environ.setdefault("STREAMLIT_SERVER_HEADLESS", "true")
    from ui.app import _to_engine_tariff, load_sample_presets

    presets = load_sample_presets()
    shop = presets["Sample Grocery Shop"]
    assert shop["state_key"] == "karnataka"
    assert shop["tariff_type"] == "Flat"
    assert shop["duty_pct"] == pytest.approx(9.0)

    eng_t = _to_engine_tariff(
        {
            "state_key": "karnataka",
            "ka_bill": sample_bill,
            "type": "Flat",
        }
    )
    assert eng_t["type"] == "flat"
    waste = detect_waste(shop["appliances_df"], eng_t)
    assert not any("peak" in w["issue"].lower() for w in waste)
    cost = monthly_cost(shop["appliances_df"], eng_t)
    assert cost["tariff_type"] == "flat"


def test_karnataka_dspv_solar_sanctioned_load_cap_and_export_rate() -> None:
    # Shop has big roof (100 m2 -> 14.29 kWp) and high load, but sanctioned_load_kw = 5.0 kW
    sizing = size_system(
        monthly_kwh=1500.0,
        roof_area_m2=100.0,
        daily_yield_kwh_per_kwp=4.8,
        net_metering=True,
        max_kwp_limit=5.0,
    )
    assert sizing["recommended_kwp"] == pytest.approx(5.0)
    assert sizing["limiting_factor"] == "sanctioned_load"

    # KERC DSPV DCR export tariff is ₹3.11/kWh
    res = evaluate_solar(
        monthly_kwh=500.0,
        tariff=7.76,
        solar_yield=4.8,
        system_kwp=5.0,
        roof_area_m2=100.0,
        export_tariff_inr_per_kwh=3.11,
    )
    assert res["inputs"]["export_tariff_inr_per_kwh"] == pytest.approx(3.11)


def test_calculations_enforces_flat_no_tod_and_dspv_cap_for_karnataka() -> None:
    import calculations
    from database import Appliance, ShopProfile, User

    user = User(id=99, username="ka_shop", password_hash="x", shop_name="Mysuru Mart", city="Mysuru")
    # Even if a legacy profile has tariff_type='tod', Karnataka LT-3(a) must stay Flat
    profile = ShopProfile(
        user_id=99,
        tariff_type="tod",
        normal_rate=6.80,
        peak_rate=9.50,
        fixed_charge=1075.0,
        duty_tax_pct=9.0,
        monthly_units=1200.0,
        monthly_bill=10500.0,
        roof_area_sqft=1200.0,
        operating_days=30,
        open_hour=8,
        close_hour=22,
        district="Mysuru",
        escom="CESC",
        sanctioned_load_kw=5.0,
        billing_month="2026-11",
    )
    appliances = [
        Appliance(
            id=1,
            user_id=99,
            name="Counter AC",
            watts=1600.0,
            quantity=1,
            daily_hours=10.0,
            peak_hours=4.0,
            after_hours=0.0,
            category="Cooling",
        )
    ]

    spec = calculations.build_tariff_spec(profile)
    assert spec["type"] == "flat"

    analytics = calculations.compute_shop_analytics(user, profile, appliances)
    assert analytics["tariff_spec"]["type"] == "flat"
    assert not any("peak" in w["issue"].lower() for w in analytics["waste_items"])
    assert analytics["karnataka_bill"]["escom"] == "CESC"
    assert analytics["solar_sizing"]["recommended_kwp"] <= 5.0
    assert analytics["solar_eval"]["cases"]["solar_only"]["system_kwp"] <= 5.0
    assert analytics["solar_eval"]["cases"]["solar_only"]["subsidy_inr"] == pytest.approx(0.0)


def test_ui_streamlit_apptest_karnataka_district_switch_without_errors() -> None:
    from streamlit.testing.v1 import AppTest

    ui_path = Path(__file__).resolve().parent.parent / "ui" / "app.py"
    at = AppTest.from_file(str(ui_path), default_timeout=20)
    at.run()
    assert not at.exception, f"Initial Streamlit render raised exceptions: {at.exception}"

    # Verify Assigned ESCOM widget starts at BESCOM and switches to HESCOM for Dharwad
    assigned_vals = [ti.value for ti in at.text_input if ti.label == "Assigned ESCOM"]
    assert assigned_vals == ["BESCOM (LT-3(a) Commercial)"]

    dist_box = next(sb for sb in at.selectbox if sb.label == "Karnataka District")
    dist_box.set_value("Dharwad").run()
    assert not at.exception, f"District switch raised exceptions: {at.exception}"

    assigned_vals_after = [ti.value for ti in at.text_input if ti.label == "Assigned ESCOM"]
    assert assigned_vals_after == ["HESCOM (LT-3(a) Commercial)"]

    # Confirm verified KERC/ESCOM conflict evidence is rendered cleanly (no raw dict repr)
    md_text = "\n".join(m.value for m in at.markdown)
    assert "FY2025-26 vs FY2026-27 Rate Evidence" in md_text
    assert "kerc.karnataka.gov.in" in md_text or "bescom.karnataka.gov.in" in md_text
    assert "{'title'" not in md_text
