"""Hand-checked unit tests for calc/waste.py."""

from __future__ import annotations

import pandas as pd
import pytest

from calc import calibrate, detect_waste
from tests.conftest import make_appliance_df


def test_after_hours_usage_flat_tod_and_operating_hours() -> None:
    df = make_appliance_df(
        [
            {
                "name": "Night LED Signage",
                "watts": 200,
                "qty": 1,
                "hours_per_day": 10,
                "peak_hours": 2,
                "after_hours": 6.0,
                "category": "signage",
            }
        ]
    )
    # kwh_month = 200 * 1 * 10 * 30 / 1000 = 60.0 kWh; 6/10 after hours = 36.0 kWh
    flat_waste = detect_waste(df, tariff=8.0)
    assert len(flat_waste) == 1
    assert flat_waste[0]["issue"] == "After-hours usage"
    assert flat_waste[0]["appliance"] == "Night LED Signage"
    assert flat_waste[0]["kwh_wasted"] == pytest.approx(36.0)
    assert flat_waste[0]["rupees_per_month"] == pytest.approx(288.0)
    assert "Turn off" in flat_waste[0]["fix"]
    assert "288.00" in flat_waste[0]["formula"]

    # Explicit 2 after-hours out of 10 hours/day -> 2/10 = 20% = 12.0 kWh wasted = ₹96.00
    partial_df = df.copy()
    partial_df["after_hours"] = [2.0]
    partial_waste = detect_waste(partial_df, tariff=8.0, operating_hours=15)
    assert len(partial_waste) == 1
    assert partial_waste[0]["kwh_wasted"] == pytest.approx(12.0)
    assert partial_waste[0]["rupees_per_month"] == pytest.approx(96.0)

    # Under ToD (peak=10, off_peak=6): after-hours priced at off_peak ₹6/kWh -> 36 * 6 = ₹216;
    # Peak surcharge = 12 * (10 - 6) = ₹48
    tod = {"type": "tod", "peak_rate": 10.0, "off_peak_rate": 6.0}
    tod_waste = detect_waste(df, tariff=tod)
    assert len(tod_waste) == 2
    assert tod_waste[0]["issue"] == "After-hours usage"
    assert tod_waste[0]["kwh_wasted"] == pytest.approx(36.0)
    assert tod_waste[0]["rupees_per_month"] == pytest.approx(216.0)
    assert tod_waste[1]["issue"] == "Peak-hour usage"
    assert tod_waste[1]["kwh_wasted"] == pytest.approx(12.0)
    assert tod_waste[1]["rupees_per_month"] == pytest.approx(48.0)


def test_peak_hour_rule_skipped_on_flat_or_equal_tod_rates() -> None:
    df = make_appliance_df(
        [
            {
                "name": "Inverter AC 5-star",
                "watts": 1000,
                "qty": 1,
                "hours_per_day": 10,
                "peak_hours": 4,
                "after_hours": 0.0,
                "category": "cooling",
            }
        ]
    )
    assert detect_waste(df, tariff=8.0) == []
    assert detect_waste(df, tariff={"type": "tod", "peak_rate": 8.0, "off_peak_rate": 8.0}) == []

    # Under ToD (11 peak vs 7 off-peak): peak_kwh = 300 * 0.4 = 120 kWh -> 120 * 4 = ₹480
    waste = detect_waste(df, tariff={"type": "tod", "peak_rate": 11.0, "off_peak_rate": 7.0})
    assert len(waste) == 1
    assert waste[0]["issue"] == "Peak-hour usage"
    assert waste[0]["kwh_wasted"] == pytest.approx(120.0)
    assert waste[0]["rupees_per_month"] == pytest.approx(480.0)


def test_equipment_upgrade_rules_and_priority_sorting() -> None:
    df = make_appliance_df(
        [
            # 1. Old Split AC: 2000*1*10*30/1000 = 600 kWh -> 30% = 180 kWh * 8 = ₹1440
            {
                "name": "Old Split AC",
                "watts": 2000,
                "qty": 1,
                "hours_per_day": 10,
                "peak_hours": 0,
                "after_hours": 0.0,
                "category": "cooling",
            },
            # 2. Old Display Fridge: 400*1*20*30/1000 = 240 kWh -> 30% = 72 kWh * 8 = ₹576
            {
                "name": "Old Display Fridge",
                "watts": 400,
                "qty": 1,
                "hours_per_day": 20,
                "peak_hours": 0,
                "after_hours": 0.0,
                "category": "refrigeration",
            },
            # 3. Ceiling Fan: 75*4*10*30/1000 = 90 kWh -> 50% = 45 kWh * 8 = ₹360
            {
                "name": "Ceiling Fan",
                "watts": 75,
                "qty": 4,
                "hours_per_day": 10,
                "peak_hours": 0,
                "after_hours": 0.0,
                "category": "ventilation",
            },
            # 4. Incandescent Bulb: 100*2*10*30/1000 = 60 kWh -> 75% = 45 kWh * 8 = ₹360
            {
                "name": "Incandescent Bulb",
                "watts": 100,
                "qty": 2,
                "hours_per_day": 10,
                "peak_hours": 0,
                "after_hours": 0.0,
                "category": "lighting",
            },
            # 5. Fluorescent Tube: 40*5*10*30/1000 = 60 kWh -> 50% = 30 kWh * 8 = ₹240
            {
                "name": "Fluorescent Tube",
                "watts": 40,
                "qty": 5,
                "hours_per_day": 10,
                "peak_hours": 0,
                "after_hours": 0.0,
                "category": "lighting",
            },
        ]
    )

    waste = detect_waste(df, tariff=8.0)
    assert len(waste) == 5

    # Verify descending order by rupees_per_month.
    rupees = [item["rupees_per_month"] for item in waste]
    assert rupees == sorted(rupees, reverse=True)
    assert rupees == pytest.approx([1440.0, 576.0, 360.0, 360.0, 240.0])

    by_name = {item["appliance"]: item for item in waste}
    assert "inverter ac" in by_name["Old Split AC"]["fix"].lower()
    assert "5-star" in by_name["Old Display Fridge"]["fix"].lower()
    assert "5-star" in by_name["Ceiling Fan"]["fix"].lower()
    assert "led" in by_name["Incandescent Bulb"]["fix"].lower()
    assert "led" in by_name["Fluorescent Tube"]["fix"].lower()

    for item in waste:
        assert set(item.keys()) == {
            "issue",
            "appliance",
            "kwh_wasted",
            "rupees_per_month",
            "fix",
            "formula",
        }
        assert item["formula"]


def test_no_false_positives_on_efficient_equipment_or_substrings() -> None:
    df = make_appliance_df(
        [
            {
                "name": "Cold Drink Inverter Fridge 5-star",
                "watts": 200,
                "qty": 1,
                "hours_per_day": 24,
                "peak_hours": 0,
                "after_hours": 0.0,
                "category": "refrigeration",
            },
            {
                "name": "Air Cooled Compact LED Light",
                "watts": 18,
                "qty": 6,
                "hours_per_day": 10,
                "peak_hours": 0,
                "after_hours": 0.0,
                "category": "lighting",
            },
            {
                "name": "BLDC Ceiling Fan",
                "watts": 30,
                "qty": 4,
                "hours_per_day": 10,
                "peak_hours": 0,
                "after_hours": 0.0,
                "category": "ventilation",
            },
            {
                "name": "Inverter AC 5-star",
                "watts": 1100,
                "qty": 1,
                "hours_per_day": 8,
                "peak_hours": 0,
                "after_hours": 0.0,
                "category": "cooling",
            },
        ]
    )
    assert detect_waste(df, tariff=8.0) == []


def test_duplicate_index_rows_and_numeric_after_hours_strings() -> None:
    row = make_appliance_df(
        [
            {
                "name": "Night LED Board",
                "watts": 100,
                "qty": 1,
                "hours_per_day": 10,
                "peak_hours": 0,
                "after_hours": "0",
                "category": "signage",
            }
        ]
    )
    dup_df = pd.concat([row, row], ignore_index=False)
    assert detect_waste(dup_df, tariff=8.0) == []


def test_oversized_inverter_ac_heavy_motor_and_calibrated_waste() -> None:
    df = make_appliance_df(
        [
            # Oversized Inverter AC (>2200W) -> 20% savings
            # 2500 * 1 * 10 * 30 / 1000 = 750 kWh -> 150 kWh wasted * ₹8 = ₹1200
            {
                "name": "Inverter AC 2.5 Ton",
                "watts": 2500,
                "qty": 1,
                "hours_per_day": 10,
                "peak_hours": 0,
                "after_hours": 0.0,
                "category": "cooling",
            },
            # Heavy motor >=1000W without 5-star -> 25% savings
            # 1000 * 1 * 4 * 30 / 1000 = 120 kWh -> 30 kWh wasted * ₹8 = ₹240
            {
                "name": "Water Pump 1HP",
                "watts": 1000,
                "qty": 1,
                "hours_per_day": 4,
                "peak_hours": 0,
                "after_hours": 0.0,
                "category": "motor",
            },
        ]
    )
    waste = detect_waste(df, tariff=8.0)
    assert len(waste) == 2
    assert waste[0]["appliance"] == "Inverter AC 2.5 Ton"
    assert waste[0]["kwh_wasted"] == pytest.approx(150.0)
    assert waste[0]["rupees_per_month"] == pytest.approx(1200.0)
    assert waste[1]["appliance"] == "Water Pump 1HP"
    assert waste[1]["kwh_wasted"] == pytest.approx(30.0)
    assert waste[1]["rupees_per_month"] == pytest.approx(240.0)
    assert "5-star" in waste[1]["fix"].lower()

    # Calibrated input propagates scaled kWh into detect_waste.
    night_df = make_appliance_df(
        [
            {
                "name": "Night LED Signage",
                "watts": 200,
                "qty": 1,
                "hours_per_day": 10,
                "peak_hours": 0,
                "after_hours": 10.0,
                "category": "signage",
            }
        ]
    )
    cal = calibrate(night_df, actual_kwh=90.0)
    cal_waste = detect_waste(cal, tariff=8.0)
    assert len(cal_waste) == 1
    assert cal_waste[0]["kwh_wasted"] == pytest.approx(90.0)
    assert cal_waste[0]["rupees_per_month"] == pytest.approx(720.0)
