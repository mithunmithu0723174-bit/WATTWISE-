"""Pytest suite for calc/solar.py (WattWise solar yield, sizing, ROI & payback curves)."""

from __future__ import annotations

import json
import urllib.error
from pathlib import Path
from typing import Any

import pytest

from calc import solar
from calc.solar import (
    clear_yield_cache,
    evaluate_solar,
    get_solar_yield,
    payback_curve,
    size_system,
)


def _assert_plain_python_types(value: Any, path: str = "root") -> None:
    """Recursively verify that a value uses only plain JSON-safe Python primitives."""
    allowed_scalars = (str, int, float, bool, type(None))
    if isinstance(value, dict):
        for key, item in value.items():
            assert type(key) is str, f"{path}: dict key {key!r} must be exact str, got {type(key)}"
            _assert_plain_python_types(item, f"{path}.{key}")
    elif isinstance(value, list):
        for idx, item in enumerate(value):
            _assert_plain_python_types(item, f"{path}[{idx}]")
    else:
        assert type(value) in allowed_scalars, f"{path}: non-plain type {type(value)} ({value!r})"


@pytest.fixture(autouse=True)
def _isolated_pvgis_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Isolate in-memory and disk PVGIS caches per test."""
    test_cache = tmp_path / "pvgis_test_cache.json"
    monkeypatch.setattr(solar, "DEFAULT_CACHE_PATH", str(test_cache))
    clear_yield_cache(str(test_cache))
    return test_cache


# ---------------------------------------------------------------------------
# get_solar_yield tests
# ---------------------------------------------------------------------------
def test_get_solar_yield_parses_pvgis_and_caches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sample_response = {
        "inputs": {
            "meteo_data": {"radiation_db": "PVGIS-ERA5"},
            "mounting_system": {
                "fixed": {
                    "slope": {"value": 17, "optimal": True},
                    "azimuth": {"value": -13, "optimal": True},
                }
            },
        },
        "outputs": {
            "monthly": {
                "fixed": [{"month": m, "E_d": round(3.5 + 0.1 * m, 2)} for m in range(1, 13)]
            },
            "totals": {"fixed": {"E_d": 4.16, "E_y": 1519.1}},
        },
    }
    calls: list[str] = []

    def fake_fetch(url: str, timeout_s: float) -> dict[str, Any]:
        calls.append(url)
        assert "lat=12.9716" in url
        assert "lon=77.5946" in url
        assert "optimalangles=1" in url
        return sample_response

    monkeypatch.setattr(solar, "_fetch_pvgis_json", fake_fetch)
    cache_file = str(tmp_path / "yield_cache.json")

    first = get_solar_yield(12.9716, 77.5946, cache_path=cache_file)
    assert first["yield_kwh_per_kwp_day"] == 4.16
    assert first["annual_yield_kwh_per_kwp"] == 1519.1
    assert len(first["monthly_yield_kwh_per_kwp_day"]) == 12
    assert first["optimal_slope_deg"] == 17.0
    assert first["optimal_azimuth_deg"] == -13.0
    assert first["radiation_db"] == "PVGIS-ERA5"
    assert first["source"] == "pvgis"
    assert first["cached"] is False
    assert first["fallback_reason"] is None
    assert "4.16 kWh/kWp/day" in first["formula"]
    assert len(calls) == 1
    _assert_plain_python_types(first)
    json.dumps(first)

    # Mutating caller's copy must not corrupt cached copy
    first["monthly_yield_kwh_per_kwp_day"].append(99.0)

    # Second call within coord_precision hits memory cache (no HTTP call)
    second = get_solar_yield(12.97164, 77.59461, cache_path=cache_file)
    assert second["cached"] is True
    assert second["source"] == "pvgis"
    assert second["yield_kwh_per_kwp_day"] == 4.16
    assert len(second["monthly_yield_kwh_per_kwp_day"]) == 12
    assert "[from cache]" in second["formula"]
    assert len(calls) == 1

    # Clearing in-memory cache still hits disk cache
    solar._YIELD_MEMORY_CACHE.clear()
    third = get_solar_yield(12.9716, 77.5946, cache_path=cache_file)
    assert third["cached"] is True
    assert third["yield_kwh_per_kwp_day"] == 4.16
    assert len(calls) == 1

    # Different loss assumption bypasses earlier cache entry and makes a new request
    fourth = get_solar_yield(12.9716, 77.5946, system_loss_pct=18.0, cache_path=cache_file)
    assert fourth["cached"] is False
    assert len(calls) == 2


def test_get_solar_yield_minimal_pvgis_json_and_manual_angles(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured_urls: list[str] = []

    def fake_fetch(url: str, timeout_s: float) -> dict[str, Any]:
        captured_urls.append(url)
        return {"outputs": {"totals": {"fixed": {"E_d": 5.2}}}}

    monkeypatch.setattr(solar, "_fetch_pvgis_json", fake_fetch)

    res = get_solar_yield(
        26.9124,
        75.7873,
        optimal_angles=False,
        slope_deg=22.0,
        azimuth_deg=10.0,
        cache_path=None,
    )
    assert res["yield_kwh_per_kwp_day"] == 5.2
    assert res["annual_yield_kwh_per_kwp"] == round(5.2 * 365.0, 2)
    assert res["monthly_yield_kwh_per_kwp_day"] == [5.2] * 12
    assert "angle=22.0" in captured_urls[0]
    assert "aspect=10.0" in captured_urls[0]
    assert "optimalangles" not in captured_urls[0]


@pytest.mark.parametrize(
    "exc",
    [
        urllib.error.URLError("offline"),
        TimeoutError("timed out"),
        json.JSONDecodeError("bad", "x", 0),
        KeyError("outputs"),
    ],
)
def test_get_solar_yield_offline_fallback_and_recovery(
    exc: Exception, monkeypatch: pytest.MonkeyPatch
) -> None:
    def failing_fetch(url: str, timeout_s: float) -> dict[str, Any]:
        raise exc

    monkeypatch.setattr(solar, "_fetch_pvgis_json", failing_fetch)

    offline = get_solar_yield(19.0760, 72.8777, cache_path=None)
    assert offline["yield_kwh_per_kwp_day"] == 4.5
    assert offline["source"] == "fallback"
    assert offline["cached"] is False
    assert offline["fallback_reason"] is not None
    assert "4.50 kWh/kWp/day" in offline["formula"]
    _assert_plain_python_types(offline)

    # Fallback must NOT poison cache once network recovers
    monkeypatch.setattr(
        solar,
        "_fetch_pvgis_json",
        lambda url, timeout_s: {"outputs": {"totals": {"fixed": {"E_d": 4.95}}}},
    )
    recovered = get_solar_yield(19.0760, 72.8777, cache_path=None)
    assert recovered["source"] == "pvgis"
    assert recovered["cached"] is False
    assert recovered["yield_kwh_per_kwp_day"] == 4.95


def test_get_solar_yield_cache_ttl_expiry(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = 0

    def fake_fetch(url: str, timeout_s: float) -> dict[str, Any]:
        nonlocal calls
        calls += 1
        return {"outputs": {"totals": {"fixed": {"E_d": 4.8}}}}

    monkeypatch.setattr(solar, "_fetch_pvgis_json", fake_fetch)
    cache_file = str(tmp_path / "ttl_cache.json")

    now = [1_000_000.0]
    monkeypatch.setattr(solar.time, "time", lambda: now[0])

    first = get_solar_yield(13.08, 80.27, cache_path=cache_file, cache_ttl_days=1.0)
    assert first["cached"] is False
    assert calls == 1

    # Advance past 1-day TTL
    now[0] += 86401.0
    second = get_solar_yield(13.08, 80.27, cache_path=cache_file, cache_ttl_days=1.0)
    assert second["cached"] is False
    assert calls == 2


def test_get_solar_yield_validation() -> None:
    with pytest.raises(ValueError):
        get_solar_yield(91.0, 77.0)
    with pytest.raises(ValueError):
        get_solar_yield(28.0, -181.0)
    with pytest.raises(ValueError):
        get_solar_yield(float("nan"), 77.0)
    with pytest.raises(ValueError):
        get_solar_yield(28.0, 77.0, system_loss_pct=100.0)
    with pytest.raises(TypeError):
        get_solar_yield(True, 77.0)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# size_system tests
# ---------------------------------------------------------------------------
def test_size_system_roof_and_load_capping() -> None:
    # Load cap = (900 * 0.6) / (4.5 * 30) = 540 / 135 = 4.0 kWp
    # Roof cap = 100 / 7 = 14.29 kWp -> capped by load
    load_capped = size_system(monthly_kwh=900, roof_area_m2=100, daytime_share=0.6)
    assert load_capped["recommended_kwp"] == 4.0
    assert load_capped["load_cap_kwp"] == 4.0
    assert load_capped["roof_cap_kwp"] == 14.29
    assert load_capped["limiting_factor"] == "load"
    assert load_capped["estimated_monthly_generation_kwh"] == 540.0
    assert "4.00 kWp" in load_capped["formula"]
    _assert_plain_python_types(load_capped)
    json.dumps(load_capped)

    # Roof cap = 14 / 7 = 2.0 kWp < load cap 4.0 kWp -> capped by roof
    roof_capped = size_system(monthly_kwh=900, roof_area_m2=14, daytime_share=0.6)
    assert roof_capped["recommended_kwp"] == 2.0
    assert roof_capped["limiting_factor"] == "roof"

    # Equal caps -> limiting_factor == "both"
    both_capped = size_system(monthly_kwh=900, roof_area_m2=28, daytime_share=0.6)
    assert both_capped["recommended_kwp"] == 4.0
    assert both_capped["limiting_factor"] == "both"

    # Battery / net metering opens sizing up to 100% of monthly_kwh
    with_battery = size_system(
        monthly_kwh=900, roof_area_m2=100, daytime_share=0.6, include_battery=True
    )
    assert with_battery["recommended_kwp"] == round(900 / 135, 2)
    assert with_battery["recommended_kwp"] == load_capped["recommended_with_battery_kwp"]


def test_size_system_zero_and_invalid_inputs() -> None:
    zero_roof = size_system(monthly_kwh=500, roof_area_m2=0, daytime_share=0.7)
    assert zero_roof["recommended_kwp"] == 0.0
    assert zero_roof["limiting_factor"] == "zero_input"

    night_only = size_system(monthly_kwh=500, roof_area_m2=50, daytime_share=0.0)
    assert night_only["recommended_kwp"] == 0.0

    with pytest.raises(ValueError):
        size_system(monthly_kwh=-10, roof_area_m2=50, daytime_share=0.7)
    with pytest.raises(ValueError):
        size_system(monthly_kwh=500, roof_area_m2=50, daytime_share=1.2)


# ---------------------------------------------------------------------------
# evaluate_solar tests
# ---------------------------------------------------------------------------
def test_evaluate_solar_three_cases_degradation_co2_and_battery() -> None:
    res = evaluate_solar(
        monthly_kwh=900,
        tariff=8.0,
        solar_yield=4.5,
        cost_per_kw=55000.0,
        battery_kwh=5.0,
        battery_cost_per_kwh=15000.0,
        system_kwp=6.0,
        daytime_share=0.7,
    )
    _assert_plain_python_types(res)
    json.dumps(res)

    assert set(res["cases"].keys()) == {"no_solar", "solar_only", "solar_plus_battery"}
    no_solar = res["cases"]["no_solar"]
    solar_only = res["cases"]["solar_only"]
    solar_bat = res["cases"]["solar_plus_battery"]

    # Check upfront costs
    assert no_solar["upfront_cost_inr"] == 0.0
    assert no_solar["annual_savings_inr"] == 0.0
    assert no_solar["payback_years"] is None
    assert no_solar["co2_avoided_kg_yr"] == 0.0

    assert solar_only["upfront_cost_inr"] == 6.0 * 55000.0
    assert solar_bat["upfront_cost_inr"] == 6.0 * 55000.0 + 5.0 * 15000.0

    # Verify Year-1 generation & CO2 = 0.82 kg/kWh
    # Annual load = 10,800 kWh -> daytime load = 7,560 kWh, night = 3,240 kWh
    # 6.0 kWp * 4.5 * 365 = 9,855 kWh/yr -> direct self-consumed = 7,560 kWh, surplus = 2,295 kWh
    assert solar_only["self_consumed_kwh_yr"] == 7560.0
    assert solar_only["annual_savings_inr"] == pytest.approx(7560.0 * 8.0, rel=1e-4)
    assert solar_only["co2_avoided_kg_yr"] == pytest.approx(7560.0 * 0.82, rel=1e-4)

    # Battery (5 kWh * 0.8 DoD * 365 = 1,460 kWh/yr) needs 1,460/0.9 = 1,622.22 kWh surplus (<= 2,295 kWh)
    assert solar_bat["battery_delivered_kwh_yr"] == 1460.0
    assert solar_bat["self_consumed_kwh_yr"] == pytest.approx(7560.0 + 1460.0, rel=1e-4)
    assert solar_bat["annual_savings_inr"] > solar_only["annual_savings_inr"]
    assert solar_bat["co2_avoided_kg_yr"] == pytest.approx(9020.0 * 0.82, rel=1e-4)

    # Verify 0.5%/yr degradation strictly lowers 25-yr total vs zero-degradation when unclipped
    res_unclipped_deg = evaluate_solar(
        monthly_kwh=900,
        tariff=8.0,
        solar_yield=4.5,
        cost_per_kw=55000.0,
        battery_kwh=0.0,
        battery_cost_per_kwh=15000.0,
        system_kwp=2.0,
        daytime_share=0.7,
        degradation_rate=0.005,
    )
    yr1_kwh = 2.0 * 4.5 * 365.0
    expected_25yr_kwh = sum(yr1_kwh * ((1.0 - 0.005) ** (y - 1)) for y in range(1, 26))
    assert res_unclipped_deg["cases"]["solar_only"]["total_25yr_savings_inr"] == pytest.approx(
        expected_25yr_kwh * 8.0, abs=1.0
    )
    assert res_unclipped_deg["cases"]["solar_only"]["co2_avoided_25yr_kg"] == pytest.approx(
        expected_25yr_kwh * 0.82, abs=1.0
    )
    assert all(c["formula"] for c in res["cases"].values())
    assert res["formula"]


def test_evaluate_solar_subsidies_and_recommended_case() -> None:
    base = evaluate_solar(
        monthly_kwh=600,
        tariff=8.0,
        solar_yield=4.5,
        cost_per_kw=55000.0,
        battery_kwh=4.0,
        battery_cost_per_kwh=15000.0,
    )
    with_sub = evaluate_solar(
        monthly_kwh=600,
        tariff=8.0,
        solar_yield=4.5,
        cost_per_kw=55000.0,
        battery_kwh=4.0,
        battery_cost_per_kwh=15000.0,
        subsidy_inr=50000.0,
        subsidy_pct=0.10,
    )
    assert with_sub["cases"]["solar_only"]["upfront_cost_inr"] < base["cases"]["solar_only"]["upfront_cost_inr"]
    assert with_sub["cases"]["solar_only"]["payback_years"] < base["cases"]["solar_only"]["payback_years"]
    assert with_sub["cases"]["solar_only"]["roi_25yr_pct"] > base["cases"]["solar_only"]["roi_25yr_pct"]

    # By default subsidy applies only to PV, not battery
    assert with_sub["cases"]["solar_plus_battery"]["subsidy_inr"] == pytest.approx(
        with_sub["cases"]["solar_only"]["subsidy_inr"], abs=1e-2
    )

    # Low daytime share + high tariff makes solar + battery win 25-yr net profit
    night_heavy_shop = evaluate_solar(
        monthly_kwh=900,
        tariff=14.0,
        solar_yield=5.0,
        cost_per_kw=50000.0,
        battery_kwh=10.0,
        battery_cost_per_kwh=12000.0,
        daytime_share=0.25,
    )
    assert night_heavy_shop["recommended_case"] == "solar_plus_battery"

    # Very low tariff fails to pay back within 25 years -> payback_years is None, recommend no_solar
    unviable = evaluate_solar(
        monthly_kwh=500,
        tariff=0.5,
        solar_yield=4.0,
        cost_per_kw=80000.0,
        battery_kwh=5.0,
        battery_cost_per_kwh=20000.0,
    )
    assert unviable["cases"]["solar_only"]["payback_years"] is None
    assert unviable["recommended_case"] == "no_solar"


def test_evaluate_solar_edge_cases() -> None:
    zero_load = evaluate_solar(monthly_kwh=0.0, tariff=8.0)
    assert zero_load["system_kwp"] == 0.0
    assert zero_load["battery_kwh"] == 0.0
    assert zero_load["recommended_case"] == "no_solar"

    # Full subsidy caps upfront at 0 without division-by-zero
    free_solar = evaluate_solar(monthly_kwh=500, tariff=8.0, subsidy_pct=1.0, subsidy_applies_to_battery=True)
    assert free_solar["cases"]["solar_only"]["upfront_cost_inr"] == 0.0
    assert free_solar["cases"]["solar_only"]["payback_years"] == 0.0
    assert free_solar["cases"]["solar_only"]["roi_25yr_pct"] is None

    # Roof cap constrains auto-sized system_kwp
    roof_limited = evaluate_solar(monthly_kwh=2000, roof_area_m2=21.0)
    assert roof_limited["system_kwp"] == 3.0

    # Validation checks
    with pytest.raises(ValueError):
        evaluate_solar(monthly_kwh=-100)
    with pytest.raises(ValueError):
        evaluate_solar(monthly_kwh=500, degradation_rate=1.0)
    with pytest.raises(ValueError):
        evaluate_solar(monthly_kwh=500, battery_dod=0.0)


def test_evaluate_solar_optional_escalation_export_om_and_battery_replacement() -> None:
    base = evaluate_solar(
        monthly_kwh=900,
        tariff=8.0,
        solar_yield=4.5,
        cost_per_kw=55000.0,
        battery_kwh=5.0,
        battery_cost_per_kwh=15000.0,
        system_kwp=6.0,
    )
    with_extras = evaluate_solar(
        monthly_kwh=900,
        tariff=8.0,
        solar_yield=4.5,
        cost_per_kw=55000.0,
        battery_kwh=5.0,
        battery_cost_per_kwh=15000.0,
        system_kwp=6.0,
        export_tariff_inr_per_kwh=2.5,
        tariff_escalation_rate=0.05,
        annual_om_cost_pct=0.01,
        battery_replacement_year=12,
        subsidy_pct=0.2,
        subsidy_applies_to_battery=True,
    )
    assert with_extras["cases"]["solar_only"]["exported_kwh_yr"] > 0.0
    assert with_extras["cases"]["solar_only"]["total_25yr_savings_inr"] > base["cases"]["solar_only"]["total_25yr_savings_inr"]
    assert with_extras["cases"]["solar_plus_battery"]["subsidy_inr"] > with_extras["cases"]["solar_only"]["subsidy_inr"]

    curve = payback_curve(evaluation=with_extras)
    # Year 12 battery replacement reduces annual cash flow below Year 11
    bat_cfs = curve["annual_cash_flows"]["solar_plus_battery"]
    assert bat_cfs[12] < bat_cfs[11]


# ---------------------------------------------------------------------------
# payback_curve tests
# ---------------------------------------------------------------------------
def test_payback_curve_consistency_with_evaluate_solar() -> None:
    eval_res = evaluate_solar(
        monthly_kwh=900,
        tariff=8.5,
        solar_yield=4.7,
        cost_per_kw=54000.0,
        battery_kwh=5.0,
        battery_cost_per_kwh=14000.0,
        daytime_share=0.65,
        subsidy_inr=30000.0,
    )
    curve_direct = payback_curve(
        monthly_kwh=900,
        tariff=8.5,
        solar_yield=4.7,
        cost_per_kw=54000.0,
        battery_kwh=5.0,
        battery_cost_per_kwh=14000.0,
        daytime_share=0.65,
        subsidy_inr=30000.0,
    )
    curve_from_eval = payback_curve(evaluation=eval_res)

    _assert_plain_python_types(curve_direct)
    json.dumps(curve_direct)
    assert curve_direct == curve_from_eval

    assert curve_direct["years"] == list(range(0, 26))
    assert len(curve_direct["rows"]) == 26
    assert curve_direct["formula"]

    for case in ("no_solar", "solar_only", "solar_plus_battery"):
        series = curve_direct["series"][case]
        assert len(series) == 26
        assert series[0] == pytest.approx(-eval_res["cases"][case]["upfront_cost_inr"], abs=0.01)
        assert series[-1] == pytest.approx(eval_res["cases"][case]["net_25yr_profit_inr"], abs=0.5)
        assert curve_direct["break_even_years"][case] == eval_res["cases"][case]["payback_years"]

    # Custom horizon works cleanly
    short_curve = payback_curve(monthly_kwh=500, years=10)
    assert short_curve["years"] == list(range(0, 11))
    assert len(short_curve["rows"]) == 11

    with pytest.raises(ValueError):
        payback_curve()
