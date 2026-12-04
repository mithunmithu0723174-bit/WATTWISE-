"""Hand-checked unit tests for calc/schedule.py."""

from __future__ import annotations

import pytest

from calc.consumption import estimate_consumption
from calc.schedule import compare_schedule
from tests.conftest import make_appliance_df


def test_compare_schedule_tod_hand_checked() -> None:
    before_df = make_appliance_df(
        [
            {
                "name": "Split AC",
                "watts": 1500,
                "qty": 1,
                "hours_per_day": 10,
                "peak_hours": 4,
                "after_hours": True,
                "category": "cooling",
            },
            {
                "name": "Water Pump",
                "watts": 1000,
                "qty": 1,
                "hours_per_day": 2,
                "peak_hours": 2,
                "after_hours": False,
                "category": "motor",
            },
        ]
    )
    after_df = make_appliance_df(
        [
            {
                "name": "Split AC",
                "watts": 1500,
                "qty": 1,
                "hours_per_day": 8,
                "peak_hours": 2,
                "after_hours": False,
                "category": "cooling",
            },
            {
                "name": "Water Pump",
                "watts": 1000,
                "qty": 1,
                "hours_per_day": 2,
                "peak_hours": 0,
                "after_hours": False,
                "category": "motor",
            },
        ]
    )
    tod = {"type": "tod", "peak_rate": 10.0, "off_peak_rate": 6.0}

    result = compare_schedule(before_df, after_df, tariff=tod, days_per_month=30)

    # Before: AC=450 kWh (180 peak, 270 off), Pump=60 kWh (60 peak, 0 off) -> 240*10 + 270*6 = ₹4020
    # After:  AC=360 kWh (90 peak, 270 off),  Pump=60 kWh (0 peak, 60 off) -> 90*10 + 330*6 = ₹2880
    # Savings = 4020 - 2880 = ₹1140; kWh saved = 510 - 420 = 90 kWh
    assert result["before_kwh"] == pytest.approx(510.0)
    assert result["after_kwh"] == pytest.approx(420.0)
    assert result["kwh_saved"] == pytest.approx(90.0)
    assert result["before_cost"] == pytest.approx(4020.0)
    assert result["after_cost"] == pytest.approx(2880.0)
    assert result["savings"] == pytest.approx(1140.0)
    assert result["savings_pct"] == pytest.approx((1140.0 / 4020.0) * 100.0)
    assert "4020.00" in result["formula"]
    assert "2880.00" in result["formula"]
    assert "1140.00" in result["formula"]


def test_compare_schedule_recomputes_stale_kwh_month() -> None:
    before_df = estimate_consumption(
        make_appliance_df(
            [
                {
                    "name": "Display Light",
                    "watts": 500,
                    "qty": 1,
                    "hours_per_day": 12,
                    "peak_hours": 0,
                    "after_hours": True,
                    "category": "lighting",
                }
            ]
        ),
        days_per_month=30,
    )["df"]

    # Simulate UI copying before_df and editing hours_per_day without clearing stale kwh_month.
    after_df = before_df.copy()
    after_df.loc[0, "hours_per_day"] = 8
    after_df.loc[0, "after_hours"] = False

    result = compare_schedule(before_df, after_df, tariff=8.0, days_per_month=30)

    # Before: 500*12*30/1000 = 180 kWh -> ₹1440
    # After:  500*8*30/1000  = 120 kWh -> ₹960
    # Savings = ₹480 (60 kWh)
    assert result["before_kwh"] == pytest.approx(180.0)
    assert result["after_kwh"] == pytest.approx(120.0)
    assert result["savings"] == pytest.approx(480.0)


def test_compare_schedule_cost_increase_and_empty_tables() -> None:
    base = make_appliance_df(
        [
            {
                "name": "Fan",
                "watts": 100,
                "qty": 1,
                "hours_per_day": 10,
                "peak_hours": 0,
                "after_hours": False,
                "category": "ventilation",
            }
        ]
    )
    longer = base.copy()
    longer.loc[0, "hours_per_day"] = 15

    res_inc = compare_schedule(base, longer, tariff=10.0, days_per_month=30)
    # Before: 30 kWh * 10 = 300; After: 45 kWh * 10 = 450 -> savings = -150
    assert res_inc["savings"] == pytest.approx(-150.0)
    assert res_inc["savings_pct"] == pytest.approx(-50.0)

    empty = make_appliance_df([])
    res_empty = compare_schedule(empty, empty, tariff=10.0)
    assert res_empty["before_cost"] == 0.0
    assert res_empty["after_cost"] == 0.0
    assert res_empty["savings"] == 0.0
    assert res_empty["savings_pct"] == 0.0
