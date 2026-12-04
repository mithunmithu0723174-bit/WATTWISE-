"""Canonical JSON-serializable audit result schema shared across calc/, ui/, and ai/."""

from __future__ import annotations

from typing import Any

import pandas as pd


def _safe_float(val: Any, default: float = 0.0) -> float:
    if val is None or isinstance(val, bool):
        return default
    try:
        num = float(val)
    except (TypeError, ValueError):
        return default
    return num if pd.notna(num) else default


def _build_top_appliances(cost_result: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not isinstance(cost_result, dict):
        return []
    df = cost_result.get("breakdown")
    if not isinstance(df, pd.DataFrame) or df.empty:
        return []

    work = df.copy()
    total_kwh = _safe_float(work["kwh_month"].sum() if "kwh_month" in work.columns else 0.0)
    sort_col = "cost_month" if "cost_month" in work.columns else "kwh_month"
    if sort_col in work.columns:
        work = work.sort_values(by=sort_col, ascending=False)

    top_rows: list[dict[str, Any]] = []
    for _, row in work.head(5).iterrows():
        kwh = _safe_float(row.get("kwh_month"))
        cost_val = _safe_float(row.get("cost_month"))
        share = round((kwh / total_kwh) * 100.0, 1) if total_kwh > 0.0 else 0.0
        top_rows.append(
            {
                "name": str(row.get("name", "Appliance")),
                "category": str(row.get("category", "Other")),
                "monthly_kwh": round(kwh, 2),
                "monthly_cost_inr": round(cost_val, 2),
                "share_pct": share,
            }
        )
    return top_rows


def _build_solar_summary(
    solar_eval: dict[str, Any] | None,
    days_per_month: float,
) -> dict[str, Any]:
    if not isinstance(solar_eval, dict):
        return {}
    cases = solar_eval.get("cases")
    if not isinstance(cases, dict):
        return {}

    rec_key = str(solar_eval.get("recommended_case") or "solar_only")
    chosen = cases.get(rec_key)
    if not isinstance(chosen, dict) or rec_key == "no_solar":
        chosen = cases.get("solar_only") or {}
        if isinstance(cases.get("solar_plus_battery"), dict) and rec_key == "solar_plus_battery":
            chosen = cases["solar_plus_battery"]

    if not isinstance(chosen, dict):
        return {}

    inputs = solar_eval.get("inputs") if isinstance(solar_eval.get("inputs"), dict) else {}
    daily_yield = _safe_float(inputs.get("solar_yield"), 4.5)
    kwp = _safe_float(chosen.get("system_kwp"))
    ann_sav = _safe_float(chosen.get("annual_savings_inr"))
    pb_yrs_raw = chosen.get("payback_years")
    pb_yrs = round(float(pb_yrs_raw), 2) if isinstance(pb_yrs_raw, (int, float)) else None

    return {
        "recommended_case": rec_key,
        "label": str(chosen.get("label", rec_key)),
        "system_kwp": round(kwp, 2),
        "battery_kwh": round(_safe_float(chosen.get("battery_kwh")), 2),
        "monthly_generation_kwh": round(kwp * daily_yield * days_per_month, 1),
        "monthly_savings_inr": round(ann_sav / 12.0, 2),
        "annual_savings_inr": round(ann_sav, 2),
        "upfront_cost_inr": round(_safe_float(chosen.get("upfront_cost_inr")), 2),
        "payback_years": pb_yrs,
        "roi_25yr_pct": (
            round(float(chosen["roi_25yr_pct"]), 1)
            if isinstance(chosen.get("roi_25yr_pct"), (int, float))
            else None
        ),
        "co2_avoided_kg_yr": round(_safe_float(chosen.get("co2_avoided_kg_yr")), 1),
        "formula": str(chosen.get("formula") or solar_eval.get("formula") or ""),
    }


def _build_actions(
    waste_items: list[dict[str, Any]],
    solar_summary: dict[str, Any],
) -> list[dict[str, Any]]:
    actions: list[dict[str, Any]] = []

    for item in waste_items[:4]:
        sav_mo = _safe_float(item.get("rupees_per_month"))
        if sav_mo <= 0.0:
            continue
        kwh_mo = _safe_float(item.get("kwh_wasted"))
        issue = str(item.get("issue", "Waste"))
        appl = str(item.get("appliance", "Appliance"))
        fix = str(item.get("fix", ""))
        formula = str(item.get("formula", ""))
        title = f"{issue}: {appl}" if appl else issue
        is_op_action = issue in ("After-hours usage", "Peak-hour usage")
        actions.append(
            {
                "title": title,
                "action": fix or title,
                "short_label": f"{issue}: {appl}"[:36],
                "headline": f"Do {fix or title}, save ₹{sav_mo:,.0f}/month",
                "savings_inr_per_month": round(sav_mo, 2),
                "annual_savings_inr": round(sav_mo * 12.0, 2),
                "savings_kwh_per_month": round(kwh_mo, 2),
                "cost_inr": 0.0 if is_op_action else None,
                "payback_months": 0.0 if is_op_action else None,
                "category": issue,
                "why": f"Detected {kwh_mo:.1f} kWh/month waste on {appl}.",
                "formula": formula,
            }
        )

    sol_kwp = _safe_float(solar_summary.get("system_kwp"))
    sol_sav_mo = _safe_float(solar_summary.get("monthly_savings_inr"))
    if sol_kwp > 0.0 and sol_sav_mo > 0.0:
        batt_kwh = _safe_float(solar_summary.get("battery_kwh"))
        capex = _safe_float(solar_summary.get("upfront_cost_inr"))
        pb_yrs = solar_summary.get("payback_years")
        pb_months = round(float(pb_yrs) * 12.0, 1) if isinstance(pb_yrs, (int, float)) else None
        solar_title = (
            f"Install {sol_kwp:.2f} kWp Rooftop Solar + {batt_kwh:.1f} kWh Battery"
            if batt_kwh > 0.0
            else f"Install {sol_kwp:.2f} kWp Rooftop Solar"
        )
        pb_text = f"{pb_yrs:.1f} years" if isinstance(pb_yrs, (int, float)) else "long-term"
        actions.append(
            {
                "title": solar_title,
                "action": solar_title,
                "short_label": f"{sol_kwp:.1f} kWp Solar" + (" + Batt" if batt_kwh > 0.0 else ""),
                "headline": f"Do {solar_title}, save ₹{sol_sav_mo:,.0f}/month (payback {pb_text})",
                "savings_inr_per_month": round(sol_sav_mo, 2),
                "annual_savings_inr": round(_safe_float(solar_summary.get("annual_savings_inr")), 2),
                "savings_kwh_per_month": round(_safe_float(solar_summary.get("monthly_generation_kwh")), 2),
                "cost_inr": round(capex, 2),
                "payback_months": pb_months,
                "category": "Solar & Storage",
                "why": (
                    f"Generates ~{solar_summary.get('monthly_generation_kwh', 0.0):.0f} kWh/month "
                    f"and avoids {solar_summary.get('co2_avoided_kg_yr', 0.0):.0f} kg CO2/year."
                ),
                "formula": str(solar_summary.get("formula", "")),
            }
        )

    actions = actions[:5]
    for idx, act in enumerate(actions, start=1):
        act["rank"] = idx
    return actions


def build_audit_result(
    *,
    shop_name: str = "",
    business_type: str = "",
    city: str = "",
    state: str = "",
    tariff_label: str = "",
    actual_bill_inr: float = 0.0,
    est_result: dict[str, Any] | None = None,
    cal_result: dict[str, Any] | None = None,
    cost_result: dict[str, Any] | None = None,
    waste_items: list[dict[str, Any]] | None = None,
    schedule_result: dict[str, Any] | None = None,
    solar_eval: dict[str, Any] | None = None,
    days_per_month: float = 30.0,
) -> dict[str, Any]:
    """Assemble one canonical JSON-serializable audit dictionary from calc/ outputs."""
    est_kwh = _safe_float(
        (cal_result or {}).get("estimated_kwh") or (est_result or {}).get("total_kwh")
    )
    cal_kwh = _safe_float((cal_result or {}).get("actual_kwh"))
    monthly_kwh = cal_kwh if cal_kwh > 0.0 else est_kwh

    computed_cost = _safe_float((cost_result or {}).get("total_cost"))
    monthly_bill_inr = actual_bill_inr if actual_bill_inr > 0.0 else computed_cost
    effective_rate = round(monthly_bill_inr / monthly_kwh, 2) if monthly_kwh > 0.0 else 0.0

    waste_list = list(waste_items or [])
    waste_kwh = round(sum(_safe_float(w.get("kwh_wasted")) for w in waste_list), 2)
    waste_cost = round(sum(_safe_float(w.get("rupees_per_month")) for w in waste_list), 2)

    solar_summary = _build_solar_summary(solar_eval, days_per_month=days_per_month)
    actions = _build_actions(waste_list, solar_summary)

    total_action_savings_inr = round(
        sum(_safe_float(a.get("savings_inr_per_month")) for a in actions), 2
    )
    total_action_savings_kwh = round(
        sum(_safe_float(a.get("savings_kwh_per_month")) for a in actions), 2
    )

    schedule_summary: dict[str, Any] = {}
    if isinstance(schedule_result, dict) and schedule_result:
        schedule_summary = {
            "before_cost_inr": round(_safe_float(schedule_result.get("before_cost")), 2),
            "after_cost_inr": round(_safe_float(schedule_result.get("after_cost")), 2),
            "monthly_savings_inr": round(_safe_float(schedule_result.get("savings")), 2),
            "annual_savings_inr": round(_safe_float(schedule_result.get("savings")) * 12.0, 2),
            "before_kwh": round(_safe_float(schedule_result.get("before_kwh")), 2),
            "after_kwh": round(_safe_float(schedule_result.get("after_kwh")), 2),
            "kwh_saved": round(_safe_float(schedule_result.get("kwh_saved")), 2),
            "formula": str(schedule_result.get("formula", "")),
        }

    return {
        "shop_name": str(shop_name or business_type or "Your Shop"),
        "business_type": str(business_type),
        "city": str(city),
        "state": str(state),
        "tariff_label": str(tariff_label),
        "tariff_type": str((cost_result or {}).get("tariff_type", "")),
        "monthly_bill_inr": round(monthly_bill_inr, 2),
        "monthly_kwh": round(monthly_kwh, 2),
        "estimated_kwh": round(est_kwh, 2),
        "gap_kwh": round(_safe_float((cal_result or {}).get("gap_kwh")), 2),
        "gap_pct": round(_safe_float((cal_result or {}).get("gap_pct")), 2),
        "effective_rate_inr": effective_rate,
        "peak_kwh": round(_safe_float((cost_result or {}).get("peak_kwh")), 2),
        "peak_cost_inr": round(_safe_float((cost_result or {}).get("peak_cost")), 2),
        "waste_kwh": waste_kwh,
        "waste_cost_inr": waste_cost,
        "total_savings_inr_per_month": total_action_savings_inr,
        "total_savings_kwh_per_month": total_action_savings_kwh,
        "top_appliances": _build_top_appliances(cost_result),
        "actions": actions,
        "schedule_comparison": schedule_summary,
        "solar": solar_summary,
    }
