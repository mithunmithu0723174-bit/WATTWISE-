"""Service orchestration layer strictly wrapping calc/ and ai/ modules."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import pandas as pd
from sqlalchemy.orm import Session

from ai.explain import explain_with_metadata
from ai.ocr import extract_bill_data
from backend.config import REPO_ROOT
from backend.models import MonthlyFppcaRate
from backend.schemas import (
    ApplianceIn,
    AuditRequest,
    KarnatakaBillIn,
    ScheduleCompareRequest,
    SolarEvalRequest,
)
from calc.consumption import calibrate, estimate_consumption, monthly_cost, validate_appliance_df
from calc.schedule import compare_schedule
from calc.schema import build_audit_result
from calc.solar import evaluate_solar, get_solar_yield, payback_curve, size_system
from calc.tariffs import calculate_lt3a_bill, evaluate_bill_reproduction, resolve_escom_for_district
from calc.waste import detect_waste

DATA_DIR = REPO_ROOT / "data"
SQFT_TO_M2 = 0.092903


def _appliances_to_df(items: list[ApplianceIn] | list[dict[str, Any]]) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for item in items:
        data = item.model_dump() if isinstance(item, ApplianceIn) else dict(item)
        hrs = max(0.0, min(24.0, float(data.get("hours_per_day", 0.0))))
        raw_ah = data.get("after_hours", 0.0)
        after_hrs = 0.0 if isinstance(raw_ah, bool) else min(hrs, max(0.0, float(raw_ah)))
        raw_pk = data.get("peak_hours", 0.0)
        peak_hrs = min(hrs, max(0.0, float(raw_pk)))
        rows.append(
            {
                "name": str(data.get("name", "Appliance")).strip(),
                "watts": max(0.0, float(data.get("watts", 0.0))),
                "qty": max(0, int(data.get("qty", 1))),
                "hours_per_day": hrs,
                "peak_hours": peak_hrs,
                "after_hours": after_hrs,
                "category": str(data.get("category", "Other") or "Other").strip(),
            }
        )
    if not rows:
        return pd.DataFrame(columns=["name", "watts", "qty", "hours_per_day", "peak_hours", "after_hours", "category"])
    return validate_appliance_df(pd.DataFrame(rows))


def _resolve_db_fppca(db: Session | None, district_or_escom: str, billing_month: str, manual: float | None) -> float | None:
    if manual is not None:
        return float(manual)
    if db is None:
        return None
    try:
        escom = resolve_escom_for_district(district_or_escom)["escom"]
    except ValueError:
        return None
    row = (
        db.query(MonthlyFppcaRate)
        .filter(MonthlyFppcaRate.escom == escom, MonthlyFppcaRate.billing_month == billing_month)
        .first()
    )
    if row is not None and row.verification_status == "verified":
        return float(row.fppca_inr_per_kwh)
    return None


def _df_to_records(df: Any) -> list[dict[str, Any]]:
    if isinstance(df, dict) and "breakdown" in df:
        df = df["breakdown"]
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return []
    records = df.to_dict(orient="records")
    clean: list[dict[str, Any]] = []
    for row in records:
        clean_row: dict[str, Any] = {}
        for k, v in row.items():
            if hasattr(v, "item"):
                clean_row[str(k)] = v.item()
            elif pd.isna(v):
                clean_row[str(k)] = None
            else:
                clean_row[str(k)] = v
        clean.append(clean_row)
    return clean


@lru_cache(maxsize=4)
def load_csv_presets() -> list[dict[str, Any]]:
    specs = [
        {
            "id": "sample_shop",
            "title": "Sample Grocery Shop",
            "file": "sample_shop.csv",
            "shop_name": "Sri Lakshmi Kirana & General Store",
            "business_type": "Kirana / Grocery",
            "district": "Bengaluru Urban",
            "sanctioned_load_kw": 5.0,
            "billing_month": "2026-11",
            "roof_area_sqft": 320.0,
            "operating_days": 30,
            "open_hours": 14.0,
            "use_verified_bill_match": True,
        },
        {
            "id": "sample_cafe",
            "title": "Sample Tea & Snack Cafe",
            "file": "sample_cafe.csv",
            "shop_name": "Malgudi Coffee & Snacks Corner",
            "business_type": "Cafe / Tea Shop",
            "district": "Mysuru",
            "sanctioned_load_kw": 4.0,
            "billing_month": "2026-11",
            "roof_area_sqft": 260.0,
            "operating_days": 30,
            "open_hours": 15.0,
            "use_verified_bill_match": False,
        },
        {
            "id": "sample_salon",
            "title": "Sample Hair & Beauty Salon",
            "file": "sample_salon.csv",
            "shop_name": "Karavali Glow Studio",
            "business_type": "Salon / Parlour",
            "district": "Dakshina Kannada",
            "sanctioned_load_kw": 3.0,
            "billing_month": "2026-11",
            "roof_area_sqft": 240.0,
            "operating_days": 30,
            "open_hours": 12.0,
            "use_verified_bill_match": False,
        },
    ]
    out: list[dict[str, Any]] = []
    for item in specs:
        csv_path = DATA_DIR / str(item["file"])
        raw_df = pd.read_csv(csv_path)
        valid_df = validate_appliance_df(raw_df)
        est = estimate_consumption(valid_df, days_per_month=float(item["operating_days"]))
        est_kwh = round(float(est["total_kwh"]), 0)
        ka_bill = calculate_lt3a_bill(
            str(item["district"]),
            sanctioned_load_kw=float(item["sanctioned_load_kw"]),
            units_kwh=est_kwh,
            billing_month=str(item["billing_month"]),
        )
        out.append(
            {
                "id": item["id"],
                "title": item["title"],
                "shop_name": item["shop_name"],
                "business_type": item["business_type"],
                "district": item["district"],
                "escom": ka_bill["escom"],
                "sanctioned_load_kw": item["sanctioned_load_kw"],
                "billing_month": item["billing_month"],
                "actual_kwh": est_kwh,
                "actual_bill_rs": ka_bill["total_bill_rs"],
                "roof_area_sqft": item["roof_area_sqft"],
                "operating_days": item["operating_days"],
                "open_hours": item["open_hours"],
                "appliances": _df_to_records(valid_df),
            }
        )
    return out


def compute_karnataka_bill_response(req: KarnatakaBillIn, db: Session | None = None) -> dict[str, Any]:
    fppca_val = _resolve_db_fppca(db, req.district_or_escom, req.billing_month, req.fppca_rs_per_kwh)
    bill = calculate_lt3a_bill(
        req.district_or_escom,
        sanctioned_load_kw=req.sanctioned_load_kw,
        units_kwh=req.units_kwh,
        billing_month=req.billing_month,
        fppca_rs_per_kwh=fppca_val,
        other_adjustments_rs=req.other_adjustments_rs,
        fy25_avg_monthly_kwh=req.fy25_avg_monthly_kwh,
        rural_panchayat_rebate=req.rural_panchayat_rebate,
        demand_based_optional=req.demand_based_optional,
        tax_base=req.tax_base,
    )
    repro = None
    if req.actual_bill_rs is not None and req.actual_bill_rs > 0:
        repro = evaluate_bill_reproduction(req.actual_bill_rs, bill["total_bill_rs"])
    return {"bill": bill, "reproduction_check": repro}


def compute_full_audit_response(req: AuditRequest, db: Session | None = None) -> dict[str, Any]:
    fppca_val = _resolve_db_fppca(db, req.district, req.billing_month, req.fppca_rs_per_kwh)
    ka_bill = calculate_lt3a_bill(
        req.district,
        sanctioned_load_kw=req.sanctioned_load_kw,
        units_kwh=req.actual_kwh,
        billing_month=req.billing_month,
        fppca_rs_per_kwh=fppca_val,
        other_adjustments_rs=req.other_adjustments_rs,
        rural_panchayat_rebate=req.rural_panchayat_rebate,
        demand_based_optional=req.demand_based_optional,
        tax_base=req.tax_base,
    )
    repro = (
        evaluate_bill_reproduction(req.actual_bill_rs, ka_bill["total_bill_rs"])
        if req.actual_bill_rs > 0
        else None
    )

    df = _appliances_to_df(req.appliances)
    days = float(req.operating_days)
    # Karnataka LT-3(a) has no official ToD order -> always enforce Flat tariff in calc/
    tariff_spec = {
        "type": "flat",
        "rate": float(ka_bill["effective_variable_rate_rs_per_kwh"]),
        "fixed_charge": float(ka_bill["fixed_charge_rs"]),
    }

    est = estimate_consumption(df, days_per_month=days)
    if float(est["total_kwh"]) > 0 and req.actual_kwh >= 0:
        cal = calibrate(est["df"], actual_kwh=float(req.actual_kwh), days_per_month=days)
    else:
        cal = {
            "df": est["df"],
            "estimated_kwh": float(est["total_kwh"]),
            "actual_kwh": float(req.actual_kwh),
            "gap_kwh": float(req.actual_kwh),
            "gap_pct": 100.0 if req.actual_kwh > 0 else 0.0,
            "scaling_factor": 1.0,
            "formula": "No active appliance kWh estimated; gap equals billed kWh.",
        }

    cost_res = monthly_cost(cal["df"], tariff=tariff_spec, days_per_month=days)
    waste_items = detect_waste(
        cal["df"],
        tariff=tariff_spec,
        days_per_month=days,
        operating_hours=float(req.open_hours),
    )

    roof_sqm = float(req.roof_area_sqft) * SQFT_TO_M2
    usable_sqm = round(roof_sqm * 0.75, 2)
    solar_cap_kw = min(float(req.sanctioned_load_kw), 1000.0)
    yield_info = get_solar_yield(float(ka_bill["lat"]), float(ka_bill["lon"]), timeout_s=3.0)
    yield_day = float(yield_info["yield_kwh_per_kwp_day"])
    baseline_kwh = float(req.actual_kwh) if req.actual_kwh > 0 else float(est["total_kwh"])
    eff_rate = (
        float(req.actual_bill_rs) / float(req.actual_kwh)
        if req.actual_bill_rs > 0 and req.actual_kwh > 0
        else float(ka_bill["effective_avg_rate_rs_per_kwh"])
    )
    export_rate = float(ka_bill["dspv_rules"]["export_tariff_dcr_inr_per_kwh"])

    sizing = size_system(
        monthly_kwh=baseline_kwh,
        roof_area_m2=usable_sqm,
        daily_yield_kwh_per_kwp=yield_day,
        days_per_month=days,
        net_metering=True,
        max_kwp_limit=solar_cap_kw,
    )
    solar_eval = evaluate_solar(
        monthly_kwh=baseline_kwh,
        tariff=eff_rate,
        solar_yield=yield_day,
        system_kwp=float(sizing["recommended_kwp"]) if sizing["recommended_kwp"] > 0 else None,
        roof_area_m2=usable_sqm,
        lifetime_years=15,
        subsidy_inr=0.0,
        export_tariff_inr_per_kwh=export_rate,
    )
    solar_payback = payback_curve(evaluation=solar_eval)

    audit_result = build_audit_result(
        shop_name=req.shop_name,
        business_type=req.business_type,
        city=ka_bill["district"],
        state="Karnataka",
        tariff_label=f"{ka_bill['escom']} LT-3(a) ({ka_bill['financial_year']})",
        actual_bill_inr=float(req.actual_bill_rs or ka_bill["total_bill_rs"]),
        est_result=est,
        cal_result=cal,
        cost_result=cost_res,
        waste_items=waste_items,
        solar_eval=solar_eval,
        days_per_month=days,
    )

    # Category summary derived strictly from calc/ calibrated dataframe
    cal_rows = _df_to_records(cost_res["breakdown"])
    cat_totals: dict[str, dict[str, float]] = {}
    for row in cal_rows:
        cat = str(row.get("category") or "Other")
        bucket = cat_totals.setdefault(cat, {"kwh": 0.0, "cost_inr": 0.0})
        bucket["kwh"] = round(bucket["kwh"] + float(row.get("kwh_month") or 0.0), 2)
        bucket["cost_inr"] = round(bucket["cost_inr"] + float(row.get("cost_month") or 0.0), 2)

    categories = [
        {"category": k, "kwh": v["kwh"], "cost_inr": v["cost_inr"]}
        for k, v in sorted(cat_totals.items(), key=lambda kv: kv[1]["kwh"], reverse=True)
    ]

    total_waste_kwh = round(sum(float(w["kwh_wasted"]) for w in waste_items), 2)
    total_waste_rs = round(sum(float(w["rupees_per_month"]) for w in waste_items), 2)
    connected_load_kw = round(
        sum(float(a.watts) * float(a.qty) for a in req.appliances) / 1000.0, 2
    )

    energy_flow = {
        "grid_kwh": round(baseline_kwh, 2),
        "bill_rs": round(float(req.actual_bill_rs or ka_bill["total_bill_rs"]), 2),
        "calculated_bill_rs": ka_bill["total_bill_rs"],
        "escom": ka_bill["escom"],
        "productive_kwh": round(max(0.0, baseline_kwh - total_waste_kwh), 2),
        "waste_kwh": total_waste_kwh,
        "waste_rs": total_waste_rs,
        "solar_offset_kwh": round(float(sizing["estimated_monthly_generation_kwh"]), 2),
        "categories": categories,
    }

    return {
        "karnataka_bill": ka_bill,
        "reproduction_check": repro,
        "tariff_spec": tariff_spec,
        "consumption": {
            "estimated_kwh": round(float(est["total_kwh"]), 2),
            "actual_kwh": round(float(cal["actual_kwh"]), 2),
            "scaling_factor": round(float(cal["scaling_factor"]), 4),
            "gap_kwh": round(float(cal["gap_kwh"]), 2),
            "gap_pct": round(float(cal["gap_pct"]), 2),
            "connected_load_kw": connected_load_kw,
            "formula": str(cal.get("formula", est.get("formula", ""))),
            "appliances": cal_rows,
            "categories": categories,
        },
        "waste": {
            "items": waste_items,
            "total_waste_kwh": total_waste_kwh,
            "total_waste_rs": total_waste_rs,
            "annual_waste_rs": round(total_waste_rs * 12.0, 2),
            "tod_note": "Time-of-Day (ToD) does NOT apply to Karnataka LT-3(a) commercial shops.",
        },
        "solar": {
            "yield_info": yield_info,
            "sizing": sizing,
            "evaluation": solar_eval,
            "payback_curve": solar_payback,
            "dspv_rules": ka_bill["dspv_rules"],
        },
        "energy_flow": energy_flow,
        "audit_result": audit_result,
    }


def compute_schedule_compare_response(req: ScheduleCompareRequest, db: Session | None = None) -> dict[str, Any]:
    ka_bill = calculate_lt3a_bill(
        req.district,
        sanctioned_load_kw=req.sanctioned_load_kw,
        units_kwh=1000.0,
        billing_month=req.billing_month,
    )
    tariff_spec = {
        "type": "flat",
        "rate": float(ka_bill["effective_variable_rate_rs_per_kwh"]),
        "fixed_charge": float(ka_bill["fixed_charge_rs"]),
    }
    before_df = _appliances_to_df(req.before_appliances)
    after_df = _appliances_to_df(req.after_appliances)
    res = compare_schedule(before_df, after_df, tariff=tariff_spec, days_per_month=float(req.operating_days))
    rupees_saved = round(float(res["savings"]), 2)
    return {
        "escom": ka_bill["escom"],
        "tariff_spec": tariff_spec,
        "before_kwh": round(float(res["before_kwh"]), 2),
        "after_kwh": round(float(res["after_kwh"]), 2),
        "before_cost_inr": round(float(res["before_cost"]), 2),
        "after_cost_inr": round(float(res["after_cost"]), 2),
        "kwh_saved": round(float(res["kwh_saved"]), 2),
        "rupees_saved": rupees_saved,
        "annual_rupees_saved": round(rupees_saved * 12.0, 2),
        "savings_pct": round(float(res["savings_pct"]), 2),
        "formula": str(res.get("formula", "")),
        "before_breakdown": _df_to_records(res.get("before_breakdown")),
        "after_breakdown": _df_to_records(res.get("after_breakdown")),
    }


def compute_solar_eval_response(req: SolarEvalRequest, db: Session | None = None) -> dict[str, Any]:
    ka_bill = calculate_lt3a_bill(
        req.district,
        sanctioned_load_kw=req.sanctioned_load_kw,
        units_kwh=req.monthly_kwh,
        billing_month=req.billing_month,
    )
    yield_info = get_solar_yield(float(ka_bill["lat"]), float(ka_bill["lon"]), timeout_s=3.0)
    yield_day = float(yield_info["yield_kwh_per_kwp_day"])
    usable_sqm = round(float(req.roof_area_sqft) * SQFT_TO_M2 * float(req.roof_usable_factor), 2)
    sanctioned_cap = min(float(req.sanctioned_load_kw), 1000.0)
    days = 30.0
    sizing = size_system(
        monthly_kwh=float(req.monthly_kwh),
        roof_area_m2=usable_sqm,
        area_per_kw_m2=float(req.roof_sqm_per_kwp),
        daily_yield_kwh_per_kwp=yield_day,
        days_per_month=days,
        net_metering=True,
        max_kwp_limit=sanctioned_cap,
    )
    eff_rate = (
        float(req.actual_bill_rs) / float(req.monthly_kwh)
        if req.actual_bill_rs and req.actual_bill_rs > 0 and req.monthly_kwh > 0
        else float(ka_bill["effective_avg_rate_rs_per_kwh"])
    )
    chosen_kwp = (
        min(float(req.system_kwp), sanctioned_cap)
        if req.system_kwp is not None and req.system_kwp > 0
        else (float(sizing["recommended_kwp"]) if sizing["recommended_kwp"] > 0 else None)
    )
    export_rate = float(ka_bill["dspv_rules"]["export_tariff_dcr_inr_per_kwh"])
    solar_eval = evaluate_solar(
        monthly_kwh=float(req.monthly_kwh),
        tariff=eff_rate,
        solar_yield=yield_day,
        cost_per_kw=float(req.solar_cost_per_kwp_rs),
        battery_kwh=req.battery_kwh,
        battery_cost_per_kwh=float(req.battery_cost_per_kwh_rs),
        system_kwp=chosen_kwp,
        roof_area_m2=usable_sqm,
        area_per_kw_m2=float(req.roof_sqm_per_kwp),
        degradation_rate=float(req.solar_degradation_pct) / 100.0,
        co2_factor_kg_per_kwh=float(req.grid_co2_kg_per_kwh),
        lifetime_years=int(req.lifetime_years),
        subsidy_inr=0.0,
        export_tariff_inr_per_kwh=export_rate,
        tariff_escalation_rate=float(req.tariff_escalation_pct) / 100.0,
        annual_om_cost_pct=float(req.solar_om_pct) / 100.0,
    )
    pb_curve = payback_curve(evaluation=solar_eval, years=int(req.lifetime_years))
    return {
        "escom": ka_bill["escom"],
        "district": ka_bill["district"],
        "sanctioned_load_kw": req.sanctioned_load_kw,
        "max_allowed_kwp": round(min(float(sizing["roof_cap_kwp"]), sanctioned_cap), 2),
        "yield_info": yield_info,
        "sizing": sizing,
        "evaluation": solar_eval,
        "payback_curve": pb_curve,
        "dspv_rules": ka_bill["dspv_rules"],
    }


def explain_audit_payload(audit_result: dict[str, Any]) -> dict[str, Any]:
    model_name = os.getenv("GEMINI_MODEL") or None
    return explain_with_metadata(audit_result, model_name=model_name)


def run_bill_ocr_bytes(raw_bytes: bytes, max_bytes: int) -> dict[str, Any]:
    if len(raw_bytes) > max_bytes:
        return {"units_kwh": None, "amount_inr": None, "error": "Uploaded file exceeds 5 MB limit.", "warnings": []}
    return extract_bill_data(raw_bytes, tesseract_cmd=os.getenv("TESSERACT_CMD") or None)
