"""Canonical WattWise audit result schema and deterministic pipeline builder.

All kWh, rupee (₹), waste, schedule, and solar numbers originate strictly from
``calc/`` modules. Both ``ui/app.py`` and ``ai/explain.py`` consume this single
result schema so numbers and action lists stay 100% consistent.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import pandas as pd

from calc.consumption import (
    DEFAULT_DAYS_PER_MONTH,
    calibrate,
    estimate_consumption,
    monthly_cost,
    parse_tariff,
)
from calc.schedule import compare_schedule
from calc.solar import evaluate_solar, payback_curve, size_system
from calc.waste import detect_waste

SQFT_TO_M2: float = 0.092903

DEFAULT_ACTION_COSTS: dict[str, float] = {
    "timer_switch_cost_rs": 450.0,
    "led_tube_cost_rs": 250.0,
    "bldc_fan_cost_rs": 3200.0,
}


def _estimate_action_capex(
    waste_item: Mapping[str, Any],
    row_lookup: Mapping[str, Mapping[str, Any]],
    cost_cfg: Mapping[str, float],
) -> tuple[float, str, str]:
    """Estimate deterministic upfront cost (₹), category label, and rationale for a waste item."""
    issue = str(waste_item.get("issue", ""))
    appliance = str(waste_item.get("appliance", ""))
    fix = str(waste_item.get("fix", ""))
    fix_lower = fix.lower()
    issue_lower = issue.lower()
    row = row_lookup.get(appliance, {})
    qty = max(1, int(float(row.get("qty", 1) or 1)))

    if "peak" in issue_lower:
        return 0.0, "Schedule / ToD Shift", "Shifting runtime out of peak tariff hours costs ₹0 upfront."
    if "after-hours" in issue_lower:
        if "timer" in fix_lower or "sign" in appliance.lower() or "fridge" in appliance.lower() or "cooler" in appliance.lower():
            return float(cost_cfg.get("timer_switch_cost_rs", 450.0)), "After-Hours Control", "Switching off or adding a plug-in timer stops closed-hours leakage."
        return 0.0, "After-Hours Control", "Turn off equipment at shop closing for zero-cost savings."
    if "led" in fix_lower:
        return float(cost_cfg.get("led_tube_cost_rs", 250.0)) * qty, "Lighting Upgrade", "LED tubes cut lighting watts by 50–75% with short payback."
    if "5-star" in fix_lower and "fan" in appliance.lower():
        return float(cost_cfg.get("bldc_fan_cost_rs", 3200.0)) * qty, "BLDC Fan Upgrade", "BLDC ceiling fans draw ~32 W instead of ~75 W."
    if "inverter ac" in fix_lower:
        return 0.0, "Cooling Efficiency", "Set thermostat to 24°C and clean filters now (or choose 5-star inverter AC on replacement)."
    return 0.0, "Equipment Efficiency", "Upgrading legacy equipment cuts wasted kWh each billing cycle."


def build_audit_bundle(
    *,
    appliances_df: pd.DataFrame,
    actual_bill_inr: float = 0.0,
    actual_kwh: float = 0.0,
    tariff: float | int | Mapping[str, Any] = 8.0,
    days_per_month: float = DEFAULT_DAYS_PER_MONTH,
    operating_hours: float | None = None,
    duty_pct: float = 0.0,
    city: str = "",
    state: str = "",
    tariff_label: str = "",
    shop_name: str = "",
    roof_area_sqft: float = 0.0,
    solar_yield_kwh_per_kwp_day: float = 4.6,
    solar_yield_source: str = "configured_city_yield",
    solar_kwp_override: float | None = None,
    battery_kwh_override: float | None = None,
    solar_cost_per_kw: float = 55000.0,
    battery_cost_per_kwh: float = 15000.0,
    area_per_kw_m2: float = 10.0,
    roof_usable_factor: float = 0.75,
    lifetime_years: int = 15,
    degradation_rate: float = 0.005,
    co2_factor_kg_per_kwh: float = 0.82,
    battery_efficiency: float = 0.90,
    export_credit_ratio: float = 0.85,
    tariff_escalation_rate: float = 0.05,
    annual_om_cost_pct: float = 0.01,
    action_costs: Mapping[str, float] | None = None,
    schedule_proposed_df: pd.DataFrame | None = None,
    schedule_days_per_month: float | None = None,
) -> dict[str, Any]:
    """Run the complete deterministic ``calc/`` pipeline and return ``{audit, frames}``.

    ``audit`` is 100% JSON-serializable and matches ``ai/explain.py``'s expected schema.
    ``frames`` holds pandas DataFrames for ``ui/charts.py`` and Streamlit tables.
    """
    cost_cfg = {**DEFAULT_ACTION_COSTS, **(action_costs or {})}
    spec = parse_tariff(tariff)

    # 1. Consumption estimation
    est_res = estimate_consumption(appliances_df, days_per_month=days_per_month)
    est_df = est_res["df"]
    estimated_kwh = float(est_res["total_kwh"])

    # 2. Calibration to actual billed kWh (when both > 0)
    if actual_kwh > 0.0 and estimated_kwh > 0.0:
        cal_res = calibrate(est_res, actual_kwh=actual_kwh, days_per_month=days_per_month)
        cal_df = cal_res["df"]
        scaling_factor = float(cal_res["scaling_factor"])
        gap_kwh = float(cal_res["gap_kwh"])
        gap_pct = float(cal_res["gap_pct"])
    else:
        cal_df = est_df.copy()
        scaling_factor = 1.0
        gap_kwh = float(actual_kwh) - estimated_kwh if actual_kwh > 0.0 else 0.0
        gap_pct = ((gap_kwh / actual_kwh) * 100.0) if actual_kwh > 0.0 else 0.0

    # 3. Monthly cost via calc.consumption.monthly_cost
    cost_res = monthly_cost(cal_df, tariff, days_per_month=days_per_month)
    work_df = cost_res["breakdown"].copy()

    duty_fraction = max(0.0, float(duty_pct)) / 100.0
    duty_inr = float(cost_res["total_cost"]) * duty_fraction
    total_cost_with_duty = float(cost_res["total_cost"]) + duty_inr

    # Enrich UI-friendly columns derived directly from calc/ columns
    if not work_df.empty:
        work_df["monthly_kwh"] = work_df["kwh_month"].astype(float)
        work_df["monthly_cost_rs"] = work_df["cost_month"].astype(float) * (1.0 + duty_fraction)
        ah_hours = pd.to_numeric(work_df["after_hours"], errors="coerce")
        # If legacy bool True, treat as after-hours outside operating_hours else full hours
        if work_df["after_hours"].dtype == bool:
            if operating_hours is not None:
                ah_frac = ((work_df["hours_per_day"] - float(operating_hours)).clip(lower=0.0) / work_df["hours_per_day"].replace(0, 1)).where(work_df["after_hours"], 0.0)
            else:
                ah_frac = work_df["after_hours"].astype(float)
        else:
            ah_frac = (ah_hours.fillna(0.0) / work_df["hours_per_day"].replace(0, 1)).clip(0.0, 1.0)
        work_df["after_hours_kwh"] = work_df["monthly_kwh"] * ah_frac
        total_sum_kwh = float(work_df["monthly_kwh"].sum())
        work_df["share_pct"] = (
            (work_df["monthly_kwh"] / total_sum_kwh) * 100.0 if total_sum_kwh > 0.0 else 0.0
        )
    else:
        for col in ("monthly_kwh", "monthly_cost_rs", "after_hours_kwh", "share_pct"):
            work_df[col] = pd.Series(dtype=float)

    effective_kwh = float(actual_kwh) if actual_kwh > 0.0 else float(cost_res["total_kwh"])
    if actual_bill_inr > 0.0 and effective_kwh > 0.0:
        effective_rate_inr = float(actual_bill_inr) / effective_kwh
    elif float(cost_res["total_kwh"]) > 0.0:
        effective_rate_inr = total_cost_with_duty / float(cost_res["total_kwh"])
    else:
        effective_rate_inr = float(spec.flat_rate or spec.off_peak_rate or 8.0)

    # 4. Waste detection via calc.waste.detect_waste
    waste_raw = detect_waste(
        cal_df,
        tariff=tariff,
        days_per_month=days_per_month,
        operating_hours=operating_hours,
    )

    row_lookup: dict[str, dict[str, Any]] = {}
    if not work_df.empty:
        for _, r in work_df.iterrows():
            row_lookup[str(r["name"])] = r.to_dict()

    waste_items: list[dict[str, Any]] = []
    actions: list[dict[str, Any]] = []
    for item in waste_raw:
        sav_mo = float(item["rupees_per_month"]) * (1.0 + duty_fraction)
        kwh_w = float(item["kwh_wasted"])
        capex, cat_label, why = _estimate_action_capex(item, row_lookup, cost_cfg)
        pb_months = (capex / sav_mo) if (capex > 0.0 and sav_mo > 0.0) else 0.0
        severity = "High" if sav_mo >= 500.0 else ("Medium" if sav_mo >= 150.0 else "Low")

        enriched_waste = {
            **item,
            "title": f"{item['appliance']} — {item['issue']}",
            "category": cat_label,
            "severity": severity,
            "waste_kwh_month": round(kwh_w, 2),
            "monthly_savings_rs": round(sav_mo, 2),
            "annual_savings_rs": round(sav_mo * 12.0, 2),
            "upfront_cost_rs": round(capex, 2),
            "payback_months": round(pb_months, 1),
            "fix_action": item["fix"],
        }
        waste_items.append(enriched_waste)

        actions.append({
            "rank": len(actions) + 1,
            "title": item["fix"],
            "action": item["fix"],
            "short_label": item["appliance"],
            "category": cat_label,
            "why": why,
            "savings_inr_per_month": round(sav_mo, 2),
            "monthly_savings_rs": round(sav_mo, 2),
            "savings_kwh_per_month": round(kwh_w, 2),
            "annual_savings_rs": round(sav_mo * 12.0, 2),
            "upfront_cost_inr": round(capex, 2),
            "upfront_cost_rs": round(capex, 2),
            "payback_months": round(pb_months, 1),
            "formula": item["formula"],
        })

    total_waste_kwh = round(sum(w["waste_kwh_month"] for w in waste_items), 2)
    total_waste_inr = round(sum(w["monthly_savings_rs"] for w in waste_items), 2)

    # 5. Schedule comparison (optional)
    schedule_dict: dict[str, Any] = {}
    schedule_breakdown_df = pd.DataFrame()
    if schedule_proposed_df is not None and not appliances_df.empty:
        target_sched_days = float(schedule_days_per_month or days_per_month)
        if target_sched_days == float(days_per_month):
            comp = compare_schedule(
                appliances_df,
                schedule_proposed_df,
                tariff=tariff,
                days_per_month=days_per_month,
            )
            b_res = comp["before_breakdown"]
            a_res = comp["after_breakdown"]
            before_cost = float(comp["before_cost"]) * (1.0 + duty_fraction)
            after_cost = float(comp["after_cost"]) * (1.0 + duty_fraction)
            before_kwh = float(comp["before_kwh"])
            after_kwh = float(comp["after_kwh"])
            formula_str = comp["formula"]
        else:
            b_est = estimate_consumption(appliances_df, days_per_month=days_per_month)
            a_est = estimate_consumption(schedule_proposed_df, days_per_month=target_sched_days)
            b_res = monthly_cost(b_est, tariff=tariff, days_per_month=days_per_month)
            a_res = monthly_cost(a_est, tariff=tariff, days_per_month=target_sched_days)
            before_cost = float(b_res["total_cost"]) * (1.0 + duty_fraction)
            after_cost = float(a_res["total_cost"]) * (1.0 + duty_fraction)
            before_kwh = float(b_res["total_kwh"])
            after_kwh = float(a_res["total_kwh"])
            formula_str = f"before={before_cost:.2f} ({days_per_month:g}d), after={after_cost:.2f} ({target_sched_days:g}d)"

        sav_rs = before_cost - after_cost
        sav_pct = (sav_rs / before_cost * 100.0) if before_cost > 0.0 else 0.0
        b_df = b_res["breakdown"]
        a_df = a_res["breakdown"]
        schedule_breakdown_df = pd.DataFrame({
            "name": b_df["name"],
            "category": b_df["category"],
            "before_kwh": b_df["kwh_month"],
            "after_kwh": a_df["kwh_month"],
            "before_rs": b_df["cost_month"] * (1.0 + duty_fraction),
            "after_rs": a_df["cost_month"] * (1.0 + duty_fraction),
            "savings_rs": (b_df["cost_month"] - a_df["cost_month"]) * (1.0 + duty_fraction),
        })
        schedule_dict = {
            "current_cost_inr": round(before_cost, 2),
            "optimized_cost_inr": round(after_cost, 2),
            "monthly_savings_inr": round(sav_rs, 2),
            "annual_savings_inr": round(sav_rs * 12.0, 2),
            "savings_pct": round(sav_pct, 2),
            "before_kwh": round(before_kwh, 2),
            "after_kwh": round(after_kwh, 2),
            "kwh_saved": round(before_kwh - after_kwh, 2),
            "formula": formula_str,
        }

    # 6. Solar sizing, evaluation, and payback curve via calc.solar
    roof_area_m2 = max(0.0, float(roof_area_sqft)) * SQFT_TO_M2
    usable_roof_m2 = roof_area_m2 * max(0.1, float(roof_usable_factor))
    solar_sizing = size_system(
        monthly_kwh=effective_kwh,
        roof_area_m2=usable_roof_m2,
        area_per_kw_m2=area_per_kw_m2,
        daily_yield_kwh_per_kwp=solar_yield_kwh_per_kwp_day,
        days_per_month=days_per_month,
    )
    chosen_kwp = float(solar_kwp_override) if solar_kwp_override is not None else max(0.5, solar_sizing["recommended_kwp"])
    chosen_batt = float(battery_kwh_override) if battery_kwh_override is not None else round(max(1.0, chosen_kwp * 2.0), 1)

    solar_eval = evaluate_solar(
        monthly_kwh=effective_kwh,
        tariff=effective_rate_inr,
        solar_yield=solar_yield_kwh_per_kwp_day,
        cost_per_kw=solar_cost_per_kw,
        battery_kwh=chosen_batt,
        battery_cost_per_kwh=battery_cost_per_kwh,
        system_kwp=chosen_kwp,
        roof_area_m2=usable_roof_m2 if usable_roof_m2 > 0 else None,
        area_per_kw_m2=area_per_kw_m2,
        degradation_rate=degradation_rate,
        co2_factor_kg_per_kwh=co2_factor_kg_per_kwh,
        lifetime_years=lifetime_years,
        battery_efficiency=battery_efficiency,
        export_tariff_inr_per_kwh=effective_rate_inr * export_credit_ratio,
        tariff_escalation_rate=tariff_escalation_rate,
        annual_om_cost_pct=annual_om_cost_pct,
    )
    pb_curve = payback_curve(evaluation=solar_eval, years=lifetime_years)

    no_sol = solar_eval["cases"]["no_solar"]
    sol_only = solar_eval["cases"]["solar_only"]
    sol_batt = solar_eval["cases"]["solar_plus_battery"]

    cases_df = pd.DataFrame([
        {
            "case_name": "Grid Only (Current)",
            "system_kwp": 0.0,
            "battery_kwh": 0.0,
            "new_monthly_bill_rs": round(no_sol["annual_bill_inr"] / 12.0, 2),
            "monthly_savings_rs": 0.0,
            "capex_rs": 0.0,
            "payback_years": 0.0,
        },
        {
            "case_name": f"Solar Only ({solar_eval['system_kwp']:.1f} kWp)",
            "system_kwp": solar_eval["system_kwp"],
            "battery_kwh": 0.0,
            "new_monthly_bill_rs": round(sol_only["annual_bill_inr"] / 12.0, 2),
            "monthly_savings_rs": round(sol_only["annual_savings_inr"] / 12.0, 2),
            "capex_rs": sol_only["upfront_cost_inr"],
            "payback_years": float(sol_only["payback_years"] or 0.0),
        },
        {
            "case_name": f"Solar + Battery ({solar_eval['battery_kwh']:.1f} kWh)",
            "system_kwp": solar_eval["system_kwp"],
            "battery_kwh": solar_eval["battery_kwh"],
            "new_monthly_bill_rs": round(sol_batt["annual_bill_inr"] / 12.0, 2),
            "monthly_savings_rs": round(sol_batt["annual_savings_inr"] / 12.0, 2),
            "capex_rs": sol_batt["upfront_cost_inr"],
            "payback_years": float(sol_batt["payback_years"] or 0.0),
        },
    ])

    curve_df = pd.DataFrame({
        "year": pb_curve["years"],
        "solar_only_net_rs": pb_curve["series"]["solar_only"],
        "solar_battery_net_rs": pb_curve["series"]["solar_plus_battery"],
    })

    # Add solar as a ranked action if economical
    sol_mo_save = round(sol_only["annual_savings_inr"] / 12.0, 2)
    if sol_mo_save > 0.0 and sol_only["upfront_cost_inr"] > 0.0:
        sol_pb_months = round(float(sol_only["payback_years"] or 0.0) * 12.0, 1)
        actions.append({
            "rank": len(actions) + 1,
            "title": f"Install {solar_eval['system_kwp']:.1f} kWp rooftop solar PV",
            "action": f"Install {solar_eval['system_kwp']:.1f} kWp rooftop solar PV",
            "short_label": f"{solar_eval['system_kwp']:.1f} kWp Solar",
            "category": "Rooftop Solar",
            "why": f"Offsets daytime grid consumption at ₹{effective_rate_inr:.2f}/kWh effective tariff.",
            "savings_inr_per_month": sol_mo_save,
            "monthly_savings_rs": sol_mo_save,
            "savings_kwh_per_month": round(sol_only["self_consumed_kwh_yr"] / 12.0, 2),
            "annual_savings_rs": round(sol_only["annual_savings_inr"], 2),
            "upfront_cost_inr": round(sol_only["upfront_cost_inr"], 2),
            "upfront_cost_rs": round(sol_only["upfront_cost_inr"], 2),
            "payback_months": sol_pb_months,
            "formula": solar_eval["formula"],
        })

    # Sort actions: waste actions descending by monthly savings, then solar if applicable, re-rank
    actions.sort(key=lambda a: (-float(a["savings_inr_per_month"]), float(a["payback_months"])))
    for idx, act in enumerate(actions, start=1):
        act["rank"] = idx

    top_appliances = []
    if not work_df.empty:
        for _, r in work_df.sort_values(by="monthly_cost_rs", ascending=False).head(5).iterrows():
            top_appliances.append({
                "name": str(r["name"]),
                "category": str(r["category"]),
                "monthly_kwh": round(float(r["monthly_kwh"]), 2),
                "monthly_cost_inr": round(float(r["monthly_cost_rs"]), 2),
                "share_pct": round(float(r["share_pct"]), 1),
            })

    audit: dict[str, Any] = {
        "schema_version": "1.0",
        "shop_name": shop_name or None,
        "city": city or None,
        "state": state or None,
        "tariff_label": tariff_label or spec.tariff_type.upper(),
        "monthly_bill_inr": round(float(actual_bill_inr) if actual_bill_inr > 0.0 else total_cost_with_duty, 2),
        "estimated_bill_inr": round(total_cost_with_duty, 2),
        "monthly_kwh": round(effective_kwh, 2),
        "estimated_kwh": round(estimated_kwh, 2),
        "gap_kwh": round(gap_kwh, 2),
        "gap_pct": round(gap_pct, 2),
        "scaling_factor": round(scaling_factor, 4),
        "effective_rate_inr": round(effective_rate_inr, 2),
        "energy_cost_inr": round(float(cost_res["energy_cost"]), 2),
        "fixed_charge_inr": round(float(cost_res["fixed_charge"]), 2),
        "duty_inr": round(duty_inr, 2),
        "peak_kwh": round(float(cost_res["peak_kwh"]), 2),
        "peak_cost_inr": round(float(cost_res["peak_cost"]) * (1.0 + duty_fraction), 2),
        "waste_kwh": total_waste_kwh,
        "waste_cost_inr": total_waste_inr,
        "total_savings_inr_per_month": total_waste_inr,
        "total_savings_kwh_per_month": total_waste_kwh,
        "top_appliances": top_appliances,
        "waste_items": waste_items,
        "actions": actions,
        "schedule_comparison": schedule_dict,
        "solar": {
            "system_kwp": solar_eval["system_kwp"],
            "battery_kwh": solar_eval["battery_kwh"],
            "roof_cap_kwp": solar_sizing["roof_cap_kwp"],
            "estimated_monthly_generation_kwh": round(sol_only["self_consumed_kwh_yr"] / 12.0, 2),
            "monthly_savings_inr": sol_mo_save,
            "annual_savings_inr": round(sol_only["annual_savings_inr"], 2),
            "upfront_cost_inr": round(sol_only["upfront_cost_inr"], 2),
            "payback_years": sol_only["payback_years"],
            "solar_yield_kwh_per_kwp_day": round(float(solar_yield_kwh_per_kwp_day), 2),
            "yield_source": solar_yield_source,
            "formula": solar_eval["formula"],
        },
        "formulas": {
            "consumption": est_res["formula"],
            "calibration": cal_res["formula"] if actual_kwh > 0.0 and estimated_kwh > 0.0 else "No calibration applied",
            "monthly_cost": cost_res["formula"],
            "solar_sizing": solar_sizing["formula"],
            "solar_eval": solar_eval["formula"],
        },
    }

    frames = {
        "appliances_df": work_df,
        "schedule_breakdown_df": schedule_breakdown_df,
        "solar_cases_df": cases_df,
        "solar_curve_df": curve_df,
    }
    return {"audit": audit, "frames": frames}


def build_audit_results(**kwargs: Any) -> dict[str, Any]:
    """Return the JSON-serializable canonical audit dictionary for ``ai/explain.py``."""
    return build_audit_bundle(**kwargs)["audit"]
