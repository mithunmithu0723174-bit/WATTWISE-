"""Hand-checked unit tests for calc/consumption.py."""

from __future__ import annotations

import pytest

from calc import calibrate, estimate_consumption, monthly_cost
from tests.conftest import make_appliance_df


def test_estimate_consumption_hand_checked() -> None:
    df = make_appliance_df(
        [
            {
                "name": "Ceiling Fan",
                "watts": 75,
                "qty": 2,
                "hours_per_day": 10,
                "peak_hours": 2,
                "after_hours": 0.0,
                "category": "ventilation",
            },
            {
                "name": "Split AC 1.5T",
                "watts": 1500,
                "qty": 1,
                "hours_per_day": 8,
                "peak_hours": 3,
                "after_hours": 0.0,
                "category": "cooling",
            },
            {
                "name": "LED Tube Light",
                "watts": 20,
                "qty": 5,
                "hours_per_day": 12,
                "peak_hours": 4,
                "after_hours": 0.0,
                "category": "lighting",
            },
        ]
    )

    result = estimate_consumption(df, days_per_month=30)

    # Hand calculations:
    # Fan:   75 * 2 * 10 * 30 / 1000 = 45.0 kWh
    # AC:  1500 * 1 *  8 * 30 / 1000 = 360.0 kWh
    # LED:   20 * 5 * 12 * 30 / 1000 = 36.0 kWh
    # Total = 441.0 kWh
    assert "kwh_month" not in df.columns  # Input DataFrame must not be mutated.
    assert result["df"]["kwh_month"].tolist() == pytest.approx([45.0, 360.0, 36.0])
    assert result["total_kwh"] == pytest.approx(441.0)
    assert result["days_per_month"] == 30.0
    assert isinstance(result["formula"], str) and "441.00" in result["formula"]


def test_estimate_consumption_custom_days_per_month() -> None:
    df = make_appliance_df(
        [
            {
                "name": "Ceiling Fan",
                "watts": 75,
                "qty": 2,
                "hours_per_day": 10,
                "peak_hours": 2,
                "after_hours": 0.0,
                "category": "ventilation",
            },
            {
                "name": "LED Tube Light",
                "watts": 20,
                "qty": 5,
                "hours_per_day": 12,
                "peak_hours": 4,
                "after_hours": 0.0,
                "category": "lighting",
            },
        ]
    )

    result = estimate_consumption(df, days_per_month=26)

    # 75*2*10*26/1000 = 39.0; 20*5*12*26/1000 = 31.2 -> total = 70.2
    assert result["df"]["kwh_month"].tolist() == pytest.approx([39.0, 31.2])
    assert result["total_kwh"] == pytest.approx(70.2)


def test_calibrate_underestimated_and_overestimated_hand_checked() -> None:
    df = make_appliance_df(
        [
            {
                "name": "AC",
                "watts": 1000,
                "qty": 1,
                "hours_per_day": 10,
                "peak_hours": 4,
                "after_hours": 0.0,
                "category": "cooling",
            },
            {
                "name": "Lights",
                "watts": 200,
                "qty": 1,
                "hours_per_day": 10,
                "peak_hours": 5,
                "after_hours": 0.0,
                "category": "lighting",
            },
        ]
    )
    # Estimated: 300.0 + 60.0 = 360.0 kWh
    # Case 1: actual_kwh = 450.0 -> scaling = 450/360 = 1.25, gap_pct = (90/450)*100 = +20.0%
    cal_up = calibrate(df, actual_kwh=450.0)
    assert cal_up["estimated_kwh"] == pytest.approx(360.0)
    assert cal_up["actual_kwh"] == pytest.approx(450.0)
    assert cal_up["scaling_factor"] == pytest.approx(1.25)
    assert cal_up["gap_kwh"] == pytest.approx(90.0)
    assert cal_up["gap_pct"] == pytest.approx(20.0)
    assert cal_up["df"]["kwh_month"].tolist() == pytest.approx([375.0, 75.0])
    assert cal_up["df"]["kwh_month"].sum() == pytest.approx(450.0)
    assert "1.2500" in cal_up["formula"] and "+20.00%" in cal_up["formula"]

    # Case 2: actual_kwh = 300.0 -> scaling = 300/360 = 5/6, gap_pct = (-60/300)*100 = -20.0%
    cal_down = calibrate(df, actual_kwh=300.0)
    assert cal_down["scaling_factor"] == pytest.approx(5.0 / 6.0)
    assert cal_down["gap_kwh"] == pytest.approx(-60.0)
    assert cal_down["gap_pct"] == pytest.approx(-20.0)
    assert cal_down["df"]["kwh_month"].tolist() == pytest.approx([250.0, 50.0])


def test_monthly_cost_flat_and_tod_and_calibrated_pipeline() -> None:
    df = make_appliance_df(
        [
            {
                "name": "AC",
                "watts": 1000,
                "qty": 1,
                "hours_per_day": 10,
                "peak_hours": 4,
                "after_hours": 0.0,
                "category": "cooling",
            },
            {
                "name": "Lights",
                "watts": 200,
                "qty": 1,
                "hours_per_day": 10,
                "peak_hours": 5,
                "after_hours": 0.0,
                "category": "lighting",
            },
        ]
    )
    # Uncalibrated kWh: AC = 300 (120 peak, 180 off-peak), Lights = 60 (30 peak, 30 off-peak)
    # Totals: total = 360 kWh, peak = 150 kWh, off-peak = 210 kWh
    flat_scalar = monthly_cost(df, 8.0)
    assert flat_scalar["tariff_type"] == "flat"
    assert flat_scalar["total_kwh"] == pytest.approx(360.0)
    assert flat_scalar["energy_cost"] == pytest.approx(2880.0)
    assert flat_scalar["total_cost"] == pytest.approx(2880.0)
    assert "2880.00" in flat_scalar["formula"]

    flat_with_fixed = monthly_cost(df, {"type": "flat", "rate": 8.0, "fixed_charge": 150.0})
    assert flat_with_fixed["energy_cost"] == pytest.approx(2880.0)
    assert flat_with_fixed["fixed_charge"] == pytest.approx(150.0)
    assert flat_with_fixed["total_cost"] == pytest.approx(3030.0)

    tod_tariff = {"type": "tod", "peak_rate": 10.0, "off_peak_rate": 6.0, "fixed_charge": 200.0}
    tod_cost = monthly_cost(df, tod_tariff)
    # Peak cost = 150 * 10 = 1500; Off-peak cost = 210 * 6 = 1260; Energy = 2760; Total = 2960
    assert tod_cost["tariff_type"] == "tod"
    assert tod_cost["peak_kwh"] == pytest.approx(150.0)
    assert tod_cost["off_peak_kwh"] == pytest.approx(210.0)
    assert tod_cost["peak_cost"] == pytest.approx(1500.0)
    assert tod_cost["off_peak_cost"] == pytest.approx(1260.0)
    assert tod_cost["energy_cost"] == pytest.approx(2760.0)
    assert tod_cost["total_cost"] == pytest.approx(2960.0)
    assert "2760.00" in tod_cost["formula"] and "2960.00" in tod_cost["formula"]

    # Chaining estimate_consumption -> calibrate -> monthly_cost preserves calibrated kWh.
    cal = calibrate(estimate_consumption(df, 30), actual_kwh=450.0)
    cal_cost = monthly_cost(cal, tod_tariff)
    # Scaled by 1.25 -> peak=187.5 (₹1875), off_peak=262.5 (₹1575), energy=₹3450, total=₹3650
    assert cal_cost["total_kwh"] == pytest.approx(450.0)
    assert cal_cost["peak_cost"] == pytest.approx(1875.0)
    assert cal_cost["off_peak_cost"] == pytest.approx(1575.0)
    assert cal_cost["total_cost"] == pytest.approx(3650.0)


def test_empty_dataframe_and_validation_errors() -> None:
    empty_df = make_appliance_df([])
    est = estimate_consumption(empty_df, days_per_month=30)
    assert est["total_kwh"] == 0.0
    assert est["df"].empty
    assert isinstance(est["formula"], str)

    cal_zero = calibrate(empty_df, actual_kwh=0.0)
    assert cal_zero["scaling_factor"] == 1.0
    assert cal_zero["gap_pct"] == 0.0

    cost_empty = monthly_cost(empty_df, {"type": "tod", "peak_rate": 10.0, "off_peak_rate": 6.0})
    assert cost_empty["total_cost"] == 0.0

    with pytest.raises(ValueError, match="estimated_kwh is 0"):
        calibrate(empty_df, actual_kwh=100.0)

    bad_cols = empty_df.drop(columns=["category"])
    with pytest.raises(ValueError, match="Missing required appliance columns"):
        estimate_consumption(bad_cols)

    bad_peak = make_appliance_df(
        [
            {
                "name": "Pump",
                "watts": 1000,
                "qty": 1,
                "hours_per_day": 4,
                "peak_hours": 5,
                "after_hours": 0.0,
                "category": "motor",
            }
        ]
    )
    with pytest.raises(ValueError, match="peak_hours"):
        estimate_consumption(bad_peak)

    bad_hours = make_appliance_df(
        [
            {
                "name": "Fridge",
                "watts": 200,
                "qty": 1,
                "hours_per_day": 25,
                "peak_hours": 4,
                "after_hours": 0.0,
                "category": "refrigeration",
            }
        ]
    )
    with pytest.raises(ValueError, match="24"):
        estimate_consumption(bad_hours)

    with pytest.raises(ValueError, match="Unrecognized tariff"):
        monthly_cost(empty_df, {"foo": 123})

    bad_after = make_appliance_df(
        [
            {
                "name": "Sign",
                "watts": 100,
                "qty": 1,
                "hours_per_day": 8,
                "peak_hours": 0,
                "after_hours": 9,
                "category": "signage",
            }
        ]
    )
    with pytest.raises(ValueError, match="after_hours"):
        estimate_consumption(bad_after)


def test_zero_hours_zero_actual_kwh_and_tariff_aliases() -> None:
    df = make_appliance_df(
        [
            {
                "name": "Backup Generator Light",
                "watts": 100,
                "qty": 2,
                "hours_per_day": 0,
                "peak_hours": 0,
                "after_hours": 0.0,
                "category": "lighting",
            },
            {
                "name": "Counter POS",
                "watts": 100,
                "qty": 1,
                "hours_per_day": 10,
                "peak_hours": 4,
                "after_hours": 0.0,
                "category": "electronics",
            },
        ]
    )
    # POS kWh = 100 * 1 * 10 * 30 / 1000 = 30.0 kWh (12 peak, 18 off-peak)
    est = estimate_consumption(df, days_per_month=30)
    assert est["df"]["kwh_month"].tolist() == pytest.approx([0.0, 30.0])

    # Calibrating positive estimate to 0 actual_kwh gives scaling_factor=0, gap_pct=-100%
    cal_zero = calibrate(est, actual_kwh=0.0)
    assert cal_zero["scaling_factor"] == pytest.approx(0.0)
    assert cal_zero["gap_pct"] == pytest.approx(-100.0)
    assert cal_zero["df"]["kwh_month"].sum() == pytest.approx(0.0)

    # Alternative flat and ToD tariff keys work uniformly.
    assert monthly_cost(est, {"flat_rate": 7.5})["total_cost"] == pytest.approx(225.0)
    assert monthly_cost(est, {"rate_per_kwh": 9.0})["total_cost"] == pytest.approx(270.0)
    tod_alias = monthly_cost(est, {"type": "time_of_day", "peak": 12.0, "off_peak": 6.0})
    # 12*12 + 18*6 = 144 + 108 = ₹252
    assert tod_alias["total_cost"] == pytest.approx(252.0)
    tod_base = monthly_cost(est, {"peak_rate": 10.0, "base_rate": 7.0})
    # 12*10 + 18*7 = 120 + 126 = ₹246
    assert tod_base["total_cost"] == pytest.approx(246.0)
