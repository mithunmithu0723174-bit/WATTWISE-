"""Calculations bridge connecting SQLite shop data to the core calc/ engine.

Preserves all existing WattWise formulas (Money Flow, Calibration, Waste Found,
Schedule optimization, Solar & Battery sizing, and Action Plan).
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from calc.consumption import calibrate, estimate_consumption, monthly_cost, validate_appliance_df
from calc.schedule import compare_schedule
from calc.schema import build_audit_result
from calc.solar import evaluate_solar, get_solar_yield, payback_curve, size_system
from calc.tariffs import calculate_lt3a_bill, resolve_escom_for_district
from calc.waste import detect_waste
from database import Appliance, ShopProfile, User

SQFT_TO_M2 = 0.092903


def appliances_to_df(appliances: list[Appliance] | list[dict[str, Any]]) -> pd.DataFrame:
    """Convert ORM Appliance rows or dicts into the canonical calc/ DataFrame schema."""
    rows: list[dict[str, Any]] = []
    for item in appliances:
        if isinstance(item, dict):
            hrs = min(24.0, max(0.0, float(item.get("daily_hours", item.get("hours_per_day", 0.0)))))
            raw_ah = item.get("after_hours", 0.0)
            after_hrs = 0.0 if isinstance(raw_ah, bool) else min(hrs, max(0.0, float(raw_ah)))
            rows.append({
                "name": item.get("name", "Unnamed Appliance"),
                "watts": float(item.get("watts", 0.0)),
                "qty": float(item.get("quantity", item.get("qty", 1))),
                "hours_per_day": hrs,
                "peak_hours": min(hrs, max(0.0, float(item.get("peak_hours", 0.0)))),
                "after_hours": after_hrs,
                "category": str(item.get("category", "other")),
            })
        else:
            hrs = min(24.0, max(0.0, float(item.daily_hours)))
            raw_ah = item.after_hours
            after_hrs = 0.0 if isinstance(raw_ah, bool) else min(hrs, max(0.0, float(raw_ah)))
            rows.append({
                "name": item.name,
                "watts": float(item.watts),
                "qty": float(item.quantity),
                "hours_per_day": hrs,
                "peak_hours": min(hrs, max(0.0, float(item.peak_hours))),
                "after_hours": after_hrs,
                "category": item.category or "other",
            })
    columns = ["name", "watts", "qty", "hours_per_day", "peak_hours", "after_hours", "category"]
    if not rows:
        return pd.DataFrame(columns=columns)
    return validate_appliance_df(pd.DataFrame(rows, columns=columns))


def _is_karnataka_lt3a_profile(profile: ShopProfile) -> bool:
    """Return True if the ShopProfile maps to a regulated Karnataka ESCOM (LT-3a)."""
    escom_val = str(getattr(profile, "escom", "") or "").strip().upper()
    if escom_val in {"BESCOM", "MESCOM", "CESC", "HESCOM", "GESCOM"}:
        return True
    district_val = str(getattr(profile, "district", "") or "").strip()
    if district_val:
        try:
            resolve_escom_for_district(district_val)
            return True
        except ValueError:
            return False
    return False


def build_tariff_spec(profile: ShopProfile) -> dict[str, Any]:
    """Build a calc-compatible tariff dictionary from ShopProfile.

    Karnataka LT-3(a) commercial connections have no official ToD order, so flat
    tariff is enforced even if a legacy profile stored ``tariff_type='tod'``.
    """
    if profile.tariff_type == "flat" or _is_karnataka_lt3a_profile(profile):
        return {
            "type": "flat",
            "rate": float(profile.normal_rate),
            "fixed_charge": float(profile.fixed_charge),
        }
    return {
        "type": "tod",
        "peak_rate": float(profile.peak_rate),
        "off_peak_rate": float(profile.normal_rate),
        "fixed_charge": float(profile.fixed_charge),
    }


def compute_shop_analytics(
    user: User,
    profile: ShopProfile,
    appliances: list[Appliance],
    city_yields: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run the full deterministic WattWise pipeline for a shop."""
    raw_df = appliances_to_df(appliances)
    days_per_month = float(max(1, profile.operating_days))
    tariff_spec = build_tariff_spec(profile)

    # 1. Consumption estimation & calibration to actual monthly_units
    est_res = estimate_consumption(raw_df, days_per_month=days_per_month)
    estimated_kwh = float(est_res["total_kwh"])

    if estimated_kwh > 0 and profile.monthly_units >= 0:
        cal_res = calibrate(est_res["df"], actual_kwh=float(profile.monthly_units), days_per_month=days_per_month)
        calibrated_df = cal_res["df"]
        scaling_factor = float(cal_res["scaling_factor"])
        gap_kwh = float(cal_res["gap_kwh"])
        gap_pct = float(cal_res["gap_pct"])
    else:
        calibrated_df = est_res["df"]
        scaling_factor = 1.0
        gap_kwh = 0.0
        gap_pct = 0.0

    # 2. Money Flow (cost breakdown)
    cost_res = monthly_cost(calibrated_df, tariff_spec, days_per_month=days_per_month)
    cost_df = cost_res["breakdown"]
    duty_pct = float(profile.duty_tax_pct) / 100.0
    duty_tax_inr = float(cost_res["total_cost"]) * duty_pct
    estimated_bill_with_tax = float(cost_res["total_cost"]) + duty_tax_inr

    effective_rate = (
        float(profile.monthly_bill) / float(profile.monthly_units)
        if profile.monthly_units > 0
        else float(profile.normal_rate)
    )
    connected_load_kw = (
        float((raw_df["watts"] * raw_df["qty"]).sum()) / 1000.0 if not raw_df.empty else 0.0
    )

    # 3. Waste Found
    if profile.close_hour > profile.open_hour:
        op_hours = float(profile.close_hour - profile.open_hour)
    elif profile.close_hour < profile.open_hour:
        op_hours = float((24 - profile.open_hour) + profile.close_hour)
    else:
        op_hours = 24.0
    op_hours = float(max(0.0, min(24.0, op_hours)))
    waste_items = detect_waste(
        calibrated_df,
        tariff_spec,
        days_per_month=days_per_month,
        operating_hours=op_hours if op_hours > 0 else None,
    )
    total_waste_kwh = sum(item["kwh_wasted"] for item in waste_items)
    total_waste_rs = sum(item["rupees_per_month"] for item in waste_items)
    after_hours_waste_rs = sum(
        item["rupees_per_month"] for item in waste_items if "after-hours" in item["issue"].lower()
    )

    # 4. Solar & Battery sizing
    ka_bill = None
    solar_max_kwp_limit = None
    export_tariff_rs = 0.0
    try:
        resolved_ka = resolve_escom_for_district(getattr(profile, "district", None) or user.city)
        escom_code = getattr(profile, "escom", None) or resolved_ka["escom"]
        load_kw = float(getattr(profile, "sanctioned_load_kw", 5.0) or 5.0)
        bmonth = str(getattr(profile, "billing_month", "2026-11") or "2026-11")
        fppca_val = float(getattr(profile, "fppca_rate", 0.0) or 0.0)
        other_adj = float(getattr(profile, "other_adjustments_rs", 0.0) or 0.0)
        ka_bill = calculate_lt3a_bill(
            escom_code,
            sanctioned_load_kw=load_kw,
            units_kwh=float(profile.monthly_units),
            billing_month=bmonth,
            fppca_rs_per_kwh=fppca_val if fppca_val != 0.0 else None,
            other_adjustments_rs=other_adj,
        )
        solar_max_kwp_limit = min(load_kw, 1000.0)
        export_tariff_rs = float(ka_bill["dspv_rules"]["export_tariff_dcr_inr_per_kwh"])
    except ValueError:
        ka_bill = None

    city_info = (city_yields or {}).get(user.city, {})
    if ka_bill is not None and not city_info:
        yield_info = get_solar_yield(ka_bill["lat"], ka_bill["lon"], timeout_s=2.0)
        solar_yield = float(yield_info["yield_kwh_per_kwp_day"])
        subsidy_info = (
            f"Karnataka DSPV Net Metering ({ka_bill['escom']}): up to {load_kw:.1f} kW; "
            "export credit Rs 3.11/kWh (DCR). No PM Surya Ghar / Gruha Jyothi subsidy for shops."
        )
    else:
        solar_yield = float(city_info.get("peak_sun_hours", 4.8))
        subsidy_info = str(city_info.get("subsidy_info", "Standard commercial rooftop net-metering applies."))
    roof_area_m2 = float(profile.roof_area_sqft) * SQFT_TO_M2

    solar_sizing = size_system(
        monthly_kwh=float(profile.monthly_units),
        roof_area_m2=roof_area_m2,
        daily_yield_kwh_per_kwp=solar_yield,
        days_per_month=days_per_month,
        max_kwp_limit=solar_max_kwp_limit,
    )
    solar_eval = evaluate_solar(
        monthly_kwh=float(profile.monthly_units),
        tariff=effective_rate,
        solar_yield=solar_yield,
        roof_area_m2=roof_area_m2,
        system_kwp=solar_sizing["recommended_kwp"] if solar_sizing["recommended_kwp"] > 0 else None,
        export_tariff_inr_per_kwh=export_tariff_rs,
    )
    solar_payback = payback_curve(evaluation=solar_eval)

    # 5. Prioritized Action Plan & Canonical AuditResult (for UI + ai/explain.py)
    action_plan = _build_action_plan(waste_items, solar_eval, profile)
    audit_result = build_audit_result(
        shop_name=user.shop_name,
        business_type=profile.business_type,
        city=user.city,
        tariff_label=f"{profile.tariff_type.upper()} (duty {profile.duty_tax_pct:.1f}%)",
        actual_bill_inr=float(profile.monthly_bill),
        est_result=est_res,
        cal_result=cal_res if estimated_kwh > 0 and profile.monthly_units >= 0 else None,
        cost_result=cost_res,
        waste_items=waste_items,
        solar_eval=solar_eval,
        days_per_month=days_per_month,
    )

    return {
        "raw_df": raw_df,
        "calibrated_df": cost_df,
        "tariff_spec": tariff_spec,
        "days_per_month": days_per_month,
        "operating_hours": op_hours,
        "estimated_kwh": estimated_kwh,
        "actual_kwh": float(profile.monthly_units),
        "scaling_factor": scaling_factor,
        "gap_kwh": gap_kwh,
        "gap_pct": gap_pct,
        "cost_res": cost_res,
        "duty_tax_inr": duty_tax_inr,
        "estimated_bill_with_tax": estimated_bill_with_tax,
        "effective_rate": effective_rate,
        "connected_load_kw": connected_load_kw,
        "waste_items": waste_items,
        "total_waste_kwh": total_waste_kwh,
        "total_waste_rs": total_waste_rs,
        "after_hours_waste_rs": after_hours_waste_rs,
        "solar_yield": solar_yield,
        "subsidy_info": subsidy_info,
        "roof_area_m2": roof_area_m2,
        "solar_sizing": solar_sizing,
        "solar_eval": solar_eval,
        "solar_payback": solar_payback,
        "karnataka_bill": ka_bill,
        "action_plan": action_plan,
        "audit_result": audit_result,
    }


def run_schedule_comparison(
    before_df: pd.DataFrame,
    after_df: pd.DataFrame,
    tariff_spec: dict[str, Any],
    days_per_month: float,
) -> dict[str, Any]:
    """Run schedule comparison using calc.schedule.compare_schedule."""
    return compare_schedule(before_df, after_df, tariff_spec, days_per_month=days_per_month)


def _build_action_plan(
    waste_items: list[dict[str, Any]],
    solar_eval: dict[str, Any],
    profile: ShopProfile,
) -> list[dict[str, Any]]:
    """Classify recommendations into Quick Wins (Zero Cost), Low-Cost Swaps, and Capex Upgrades."""
    actions: list[dict[str, Any]] = []
    for item in waste_items:
        issue_lower = item["issue"].lower()
        if "after-hours" in issue_lower or "peak" in issue_lower:
            tier = "Quick Win (₹0 Capex)"
            timeline = "This Week"
        elif any(k in item["fix"].lower() for k in ("led", "bldc", "timer")):
            tier = "Low-Cost Upgrade"
            timeline = "1-2 Weeks"
        else:
            tier = "Equipment Upgrade"
            timeline = "1-3 Months"
        actions.append({
            "priority": len(actions) + 1,
            "tier": tier,
            "timeline": timeline,
            "appliance": item["appliance"],
            "issue": item["issue"],
            "action": item["fix"],
            "monthly_savings_rs": round(item["rupees_per_month"], 0),
            "annual_savings_rs": round(item["rupees_per_month"] * 12.0, 0),
            "kwh_saved": round(item["kwh_wasted"], 1),
        })

    so = solar_eval["cases"]["solar_only"]
    if so["annual_savings_inr"] > 0 and profile.roof_area_sqft >= 100:
        pb = f"{so['payback_years']:.1f} yrs" if so["payback_years"] else ">25 yrs"
        actions.append({
            "priority": len(actions) + 1,
            "tier": "Solar Investment",
            "timeline": f"Payback: {pb}",
            "appliance": f"Rooftop Solar ({solar_eval['system_kwp']:.2f} kWp)",
            "issue": "Grid tariff dependency",
            "action": f"Install {solar_eval['system_kwp']:.2f} kWp solar PV (Upfront ₹{so['upfront_cost_inr']:,.0f})",
            "monthly_savings_rs": round(so["annual_savings_inr"] / 12.0, 0),
            "annual_savings_rs": round(so["annual_savings_inr"], 0),
            "kwh_saved": round(so["self_consumed_kwh_yr"] / 12.0, 1),
        })
    return actions
