"""WattWise — Simple, transparent electricity bill & solar advisor for Indian shops.

Run from repository root:
    streamlit run ui/app.py
"""

from __future__ import annotations

import inspect
import sys
from pathlib import Path
from typing import Any, Callable

import pandas as pd
import streamlit as st

# Ensure repo root is importable regardless of whether Streamlit runs from root or ui/
_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

try:
    from ui import charts
except ImportError:
    import charts

# ---------------------------------------------------------------------------
# Optional external engine imports (developed in parallel by teammates)
# ---------------------------------------------------------------------------

def _optional_import(module_path: str, attr: str) -> Callable[..., Any] | None:
    """Import an attribute from a teammate module if available, else return None."""
    try:
        module = __import__(module_path, fromlist=[attr])
        fn = getattr(module, attr, None)
        return fn if callable(fn) else None
    except Exception:
        return None


_EXT_ESTIMATE_CONSUMPTION = _optional_import("calc.consumption", "estimate_consumption")
_EXT_CALIBRATE = _optional_import("calc.consumption", "calibrate")
_EXT_MONTHLY_COST = _optional_import("calc.consumption", "monthly_cost")
_EXT_DETECT_WASTE = _optional_import("calc.waste", "detect_waste")
_EXT_COMPARE_SCHEDULE = _optional_import("calc.schedule", "compare_schedule")
_EXT_GET_SOLAR_YIELD = _optional_import("calc.solar", "get_solar_yield")
_EXT_SIZE_SYSTEM = _optional_import("calc.solar", "size_system")
_EXT_EVALUATE_SOLAR = _optional_import("calc.solar", "evaluate_solar")
_EXT_PAYBACK_CURVE = _optional_import("calc.solar", "payback_curve")
_EXT_EXPLAIN = _optional_import("ai.explain", "explain")

MODULE_STATUS = {
    "calc.consumption": all([_EXT_ESTIMATE_CONSUMPTION, _EXT_CALIBRATE, _EXT_MONTHLY_COST]),
    "calc.waste": _EXT_DETECT_WASTE is not None,
    "calc.schedule": _EXT_COMPARE_SCHEDULE is not None,
    "calc.solar": all([_EXT_GET_SOLAR_YIELD, _EXT_EVALUATE_SOLAR, _EXT_PAYBACK_CURVE]),
    "ai.explain": _EXT_EXPLAIN is not None,
}


# ---------------------------------------------------------------------------
# Shared schema, Indian shop presets & editable constants
# ---------------------------------------------------------------------------

APPLIANCE_COLUMNS = [
    "name",
    "watts",
    "qty",
    "hours_per_day",
    "peak_hours",
    "after_hours",
    "category",
]

CATEGORIES = [
    "Cooling & AC",
    "Refrigeration",
    "Lighting",
    "Fans & Ventilation",
    "Motors & Appliances",
    "IT & Signage",
    "Other",
]

BUSINESS_TYPES = [
    "Kirana / Grocery",
    "Bakery / Tea & Snacks Cafe",
    "Pharmacy / Medical Store",
    "Salon / Beauty Parlour",
    "Tailoring / Boutique",
    "Electronics / Mobile Shop",
    "Hardware / General Store",
]

CITY_SOLAR_YIELD_KWH_PER_KWP_DAY = {
    "Bengaluru": 4.6,
    "Mumbai": 4.4,
    "Delhi": 4.5,
    "Chennai": 4.8,
    "Hyderabad": 4.9,
    "Pune": 4.8,
    "Jaipur": 5.2,
    "Ahmedabad": 5.1,
    "Kolkata": 4.2,
    "Kochi": 4.3,
    "Lucknow": 4.5,
    "Indore": 5.0,
    "Surat": 4.9,
}

CITY_COORDS = {
    "Bengaluru": (12.9716, 77.5946),
    "Mumbai": (19.0760, 72.8777),
    "Delhi": (28.6139, 77.2090),
    "Chennai": (13.0827, 80.2707),
    "Hyderabad": (17.3850, 78.4867),
    "Pune": (18.5204, 73.8567),
    "Jaipur": (26.9124, 75.7873),
    "Ahmedabad": (23.0225, 72.5714),
    "Kolkata": (22.5726, 88.3639),
    "Kochi": (9.9312, 76.2673),
    "Lucknow": (26.8467, 80.9462),
    "Indore": (22.7196, 75.8577),
    "Surat": (21.1702, 72.8311),
}

DEFAULT_CONSTANTS: dict[str, float] = {
    "days_per_month": 30.0,
    "refrigeration_duty_cycle": 0.65,
    "ac_setpoint_savings_pct": 18.0,
    "bldc_fan_watts": 32.0,
    "bldc_fan_cost_rs": 3200.0,
    "led_tube_watts": 18.0,
    "led_tube_cost_rs": 250.0,
    "timer_switch_cost_rs": 450.0,
    "roof_usable_factor": 0.75,
    "roof_sqm_per_kwp": 10.0,
    "solar_performance_ratio": 0.78,
    "solar_cost_per_kwp_rs": 58000.0,
    "battery_cost_per_kwh_rs": 16000.0,
    "battery_roundtrip_eff": 0.90,
    "net_metering_credit_ratio": 0.85,
    "tariff_escalation_pct": 5.0,
    "solar_degradation_pct": 0.5,
    "solar_om_pct": 1.0,
    "grid_co2_kg_per_kwh": 0.82,
}

DEMO_SHOPS: dict[str, dict[str, Any]] = {
    "Kirana & General Store": {
        "business_type": "Kirana / Grocery",
        "city": "Bengaluru",
        "bill_rs": 9850.0,
        "bill_kwh": 1020.0,
        "tariff_type": "Time-of-Day (ToD)",
        "flat_rate_rs": 8.80,
        "normal_rate_rs": 8.20,
        "peak_rate_rs": 11.20,
        "fixed_charge_rs": 350.0,
        "duty_pct": 5.0,
        "open_hour": 7,
        "close_hour": 22,
        "operating_days": 30,
        "roof_area_sqft": 320.0,
        "appliances": [
            ["Deep Freezer (300L)", 220, 2, 24.0, 4.0, 9.0, "Refrigeration"],
            ["Display Beverage Chiller", 320, 1, 24.0, 4.0, 9.0, "Refrigeration"],
            ["Fluorescent Tube Lights", 40, 10, 15.5, 4.0, 2.0, "Lighting"],
            ["Shop Glow Sign Board", 180, 1, 12.0, 4.0, 6.0, "IT & Signage"],
            ["Old Ceiling Fans", 75, 4, 14.0, 4.0, 1.0, "Fans & Ventilation"],
            ["Split AC (1.5 Ton)", 1550, 1, 7.5, 3.5, 0.5, "Cooling & AC"],
            ["Spice / Atta Grinder", 1500, 1, 2.0, 1.5, 0.0, "Motors & Appliances"],
            ["Billing POS + Printer", 110, 1, 16.0, 4.0, 2.0, "IT & Signage"],
        ],
    },
    "Bakery & Tea Cafe": {
        "business_type": "Bakery / Tea & Snacks Cafe",
        "city": "Pune",
        "bill_rs": 14600.0,
        "bill_kwh": 1480.0,
        "tariff_type": "Time-of-Day (ToD)",
        "flat_rate_rs": 9.20,
        "normal_rate_rs": 8.50,
        "peak_rate_rs": 11.80,
        "fixed_charge_rs": 450.0,
        "duty_pct": 5.0,
        "open_hour": 7,
        "close_hour": 22,
        "operating_days": 30,
        "roof_area_sqft": 400.0,
        "appliances": [
            ["Baking Deck Oven", 2800, 1, 4.5, 1.5, 0.0, "Motors & Appliances"],
            ["Pastry Display Chiller", 420, 1, 24.0, 4.0, 9.0, "Refrigeration"],
            ["Deep Freezer", 240, 1, 24.0, 4.0, 9.0, "Refrigeration"],
            ["Split AC (1.5 Ton)", 1600, 1, 10.0, 4.0, 1.0, "Cooling & AC"],
            ["Commercial Mixer Grinder", 1200, 1, 2.5, 1.5, 0.0, "Motors & Appliances"],
            ["Fluorescent Lights", 40, 8, 16.0, 4.0, 2.5, "Lighting"],
            ["Ceiling Fans", 75, 4, 15.0, 4.0, 1.0, "Fans & Ventilation"],
            ["Outdoor Neon Signage", 220, 1, 11.0, 4.0, 5.5, "IT & Signage"],
        ],
    },
    "Salon & Beauty Parlour": {
        "business_type": "Salon / Beauty Parlour",
        "city": "Jaipur",
        "bill_rs": 8900.0,
        "bill_kwh": 950.0,
        "tariff_type": "Flat",
        "flat_rate_rs": 8.60,
        "normal_rate_rs": 8.60,
        "peak_rate_rs": 8.60,
        "fixed_charge_rs": 300.0,
        "duty_pct": 5.0,
        "open_hour": 10,
        "close_hour": 21,
        "operating_days": 28,
        "roof_area_sqft": 280.0,
        "appliances": [
            ["Split AC (1.5 Ton)", 1600, 2, 9.5, 3.0, 1.0, "Cooling & AC"],
            ["Storage Water Geyser", 2000, 1, 2.5, 1.0, 0.0, "Motors & Appliances"],
            ["Hair Dryers & Straighteners", 1400, 2, 2.5, 1.0, 0.0, "Motors & Appliances"],
            ["Mirror Spot & Tube Lights", 36, 12, 12.0, 3.5, 1.5, "Lighting"],
            ["Ceiling Fans", 75, 3, 11.0, 3.0, 0.5, "Fans & Ventilation"],
            ["Glow Sign Board", 150, 1, 10.0, 3.5, 5.0, "IT & Signage"],
        ],
    },
}


# ---------------------------------------------------------------------------
# Compatibility helpers & mock implementations
# ---------------------------------------------------------------------------

def _stretch_kwargs(fn: Callable[..., Any]) -> dict[str, Any]:
    """Return width='stretch' on modern Streamlit (>=1.50) or use_container_width=True on older versions."""
    try:
        params = inspect.signature(fn).parameters
        if "width" in params:
            return {"width": "stretch"}
    except Exception:
        pass
    return {"use_container_width": True}


def _render_chart(fig: Any, key: str | None = None) -> None:
    """Render a Plotly figure cleanly without deprecation warnings or mobile clutter."""
    kwargs: dict[str, Any] = {"config": {"displayModeBar": False}, **_stretch_kwargs(st.plotly_chart)}
    if key:
        kwargs["key"] = key
    st.plotly_chart(fig, **kwargs)


def _render_dataframe(df: pd.DataFrame, hide_index: bool = True) -> None:
    """Render a pandas DataFrame responsively across Streamlit versions."""
    st.dataframe(df, hide_index=hide_index, **_stretch_kwargs(st.dataframe))


def sanitize_appliances_df(df: pd.DataFrame | None) -> pd.DataFrame:
    """Clean user-edited appliance DataFrame into exact shared schema."""
    if df is None or len(df) == 0:
        return pd.DataFrame(columns=APPLIANCE_COLUMNS)

    work = df.copy()
    for col in APPLIANCE_COLUMNS:
        if col not in work.columns:
            work[col] = 0 if col in ("watts", "qty", "hours_per_day", "peak_hours", "after_hours") else ""

    work = work[APPLIANCE_COLUMNS].copy()
    work["name"] = work["name"].fillna("").astype(str).str.strip()
    work = work[work["name"] != ""].copy()

    if work.empty:
        return pd.DataFrame(columns=APPLIANCE_COLUMNS)

    work["watts"] = pd.to_numeric(work["watts"], errors="coerce").fillna(0.0).clip(lower=0.0)
    work["qty"] = pd.to_numeric(work["qty"], errors="coerce").fillna(1).clip(lower=0).round().astype(int)
    work["hours_per_day"] = pd.to_numeric(work["hours_per_day"], errors="coerce").fillna(0.0).clip(0.0, 24.0)
    work["peak_hours"] = pd.to_numeric(work["peak_hours"], errors="coerce").fillna(0.0).clip(lower=0.0)
    work["after_hours"] = pd.to_numeric(work["after_hours"], errors="coerce").fillna(0.0).clip(lower=0.0)

    # Ensure peak_hours and after_hours never exceed total hours_per_day
    work["peak_hours"] = work[["peak_hours", "hours_per_day"]].min(axis=1)
    work["after_hours"] = work[["after_hours", "hours_per_day"]].min(axis=1)
    work["category"] = work["category"].fillna("Other").astype(str).str.strip()
    work.loc[work["category"] == "", "category"] = "Other"

    return work.reset_index(drop=True)


def _call_compat(
    ext_fn: Callable[..., Any] | None,
    fallback_fn: Callable[..., Any],
    kwargs_pool: dict[str, Any],
    positional_args: tuple[Any, ...],
    warnings_list: list[str],
    module_label: str,
) -> tuple[Any, bool]:
    """Call external teammate function safely using signature matching, else fallback."""
    if ext_fn is None:
        return fallback_fn(*positional_args), False

    try:
        sig = inspect.signature(ext_fn)
        params = sig.parameters
        accepts_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
        if accepts_var_kw:
            return ext_fn(**kwargs_pool), True

        matched_kwargs = {k: v for k, v in kwargs_pool.items() if k in params}
        if matched_kwargs:
            missing_required = [
                name
                for name, p in params.items()
                if p.default is inspect.Parameter.empty
                and p.kind in (inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.KEYWORD_ONLY)
                and name not in matched_kwargs
            ]
            if not missing_required:
                return ext_fn(**matched_kwargs), True

        # Fallback to positional call trimmed to accepted positional parameters
        pos_params = [
            p
            for p in params.values()
            if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
        ]
        if any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in params.values()):
            return ext_fn(*positional_args), True
        return ext_fn(*positional_args[: len(pos_params)]), True
    except Exception as exc:
        warnings_list.append(f"`{module_label}` returned an incompatible response ({exc}); using mock fallback.")
        return fallback_fn(*positional_args), False


# ---- Mock Implementations (matching expected teammate module signatures) ----

def mock_estimate_consumption(
    appliances_df: pd.DataFrame,
    operating_days: int = 30,
    constants: dict[str, float] | None = None,
) -> pd.DataFrame:
    """Estimate daily & monthly kWh per appliance with transparent duty cycles."""
    const = {**DEFAULT_CONSTANTS, **(constants or {})}
    df = sanitize_appliances_df(appliances_df)
    if df.empty:
        for col in ("duty_cycle", "connected_kw", "daily_kwh", "monthly_kwh", "peak_kwh", "offpeak_kwh", "after_hours_kwh"):
            df[col] = pd.Series(dtype=float)
        return df

    duty_ref = float(const["refrigeration_duty_cycle"])
    df["duty_cycle"] = df["category"].apply(lambda c: duty_ref if c == "Refrigeration" else 1.0)
    df["connected_kw"] = (df["watts"] * df["qty"]) / 1000.0
    df["daily_kwh"] = df["connected_kw"] * df["hours_per_day"] * df["duty_cycle"]
    df["monthly_kwh"] = df["daily_kwh"] * float(operating_days)
    df["peak_kwh"] = df["connected_kw"] * df["peak_hours"] * df["duty_cycle"] * float(operating_days)
    df["after_hours_kwh"] = df["connected_kw"] * df["after_hours"] * df["duty_cycle"] * float(operating_days)
    df["offpeak_kwh"] = (df["monthly_kwh"] - df["peak_kwh"]).clip(lower=0.0)
    return df


def mock_calibrate(
    consumption_df: pd.DataFrame,
    actual_kwh: float,
    actual_bill_rs: float | None = None,
) -> dict[str, Any]:
    """Compare estimated appliance sum against actual billed units and compute gap."""
    df = consumption_df.copy()
    est_kwh = float(df["monthly_kwh"].sum()) if "monthly_kwh" in df.columns and not df.empty else 0.0
    act_kwh = max(0.0, float(actual_kwh or 0.0))
    gap_kwh = act_kwh - est_kwh
    gap_pct = (gap_kwh / act_kwh * 100.0) if act_kwh > 0 else 0.0
    scale_factor = (act_kwh / est_kwh) if (est_kwh > 0 and act_kwh > 0) else 1.0

    if not df.empty and "monthly_kwh" in df.columns:
        df["calibrated_kwh"] = df["monthly_kwh"] * scale_factor
        df["share_pct"] = (df["monthly_kwh"] / est_kwh * 100.0) if est_kwh > 0 else 0.0
    else:
        df["calibrated_kwh"] = pd.Series(dtype=float)
        df["share_pct"] = pd.Series(dtype=float)

    return {
        "df": df,
        "estimated_kwh": est_kwh,
        "actual_kwh": act_kwh,
        "actual_bill_rs": float(actual_bill_rs or 0.0),
        "gap_kwh": gap_kwh,
        "gap_pct": gap_pct,
        "scale_factor": scale_factor,
    }


def _effective_rates(tariff: dict[str, Any]) -> tuple[float, float, float]:
    """Return (normal_rate_with_duty, peak_rate_with_duty, fixed_charge_rs)."""
    duty_mult = 1.0 + float(tariff.get("duty_pct", 0.0)) / 100.0
    if tariff.get("type") == "Time-of-Day (ToD)":
        normal = float(tariff.get("normal_rate_rs", 8.0)) * duty_mult
        peak = float(tariff.get("peak_rate_rs", normal)) * duty_mult
    else:
        flat = float(tariff.get("flat_rate_rs", 8.5)) * duty_mult
        normal = flat
        peak = flat
    fixed = float(tariff.get("fixed_charge_rs", 0.0))
    return normal, peak, fixed


def mock_monthly_cost(
    consumption_df: pd.DataFrame,
    tariff: dict[str, Any],
    constants: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Calculate per-appliance and total monthly electricity cost in ₹."""
    del constants
    df = consumption_df.copy()
    normal_eff, peak_eff, fixed_charge = _effective_rates(tariff)
    duty_mult = 1.0 + float(tariff.get("duty_pct", 0.0)) / 100.0

    if df.empty or "monthly_kwh" not in df.columns:
        df["monthly_cost_rs"] = pd.Series(dtype=float)
        return {
            "df": df,
            "energy_cost_rs": 0.0,
            "duty_rs": 0.0,
            "fixed_charge_rs": fixed_charge,
            "total_cost_rs": fixed_charge,
            "avg_rate_rs": normal_eff,
        }

    if tariff.get("type") == "Time-of-Day (ToD)":
        base_normal = float(tariff.get("normal_rate_rs", 8.0))
        base_peak = float(tariff.get("peak_rate_rs", base_normal))
        offpeak_kwh = df["offpeak_kwh"] if "offpeak_kwh" in df.columns else df["monthly_kwh"]
        peak_kwh = df["peak_kwh"] if "peak_kwh" in df.columns else 0.0
        base_energy = offpeak_kwh * base_normal + peak_kwh * base_peak
    else:
        base_flat = float(tariff.get("flat_rate_rs", 8.5))
        base_energy = df["monthly_kwh"] * base_flat

    df["energy_cost_rs"] = base_energy
    df["monthly_cost_rs"] = base_energy * duty_mult

    energy_sum = float(base_energy.sum())
    duty_rs = energy_sum * (duty_mult - 1.0)
    total_cost = energy_sum + duty_rs + fixed_charge
    total_kwh = float(df["monthly_kwh"].sum())
    avg_rate = (total_cost / total_kwh) if total_kwh > 0 else normal_eff

    return {
        "df": df,
        "energy_cost_rs": energy_sum,
        "duty_rs": duty_rs,
        "fixed_charge_rs": fixed_charge,
        "total_cost_rs": total_cost,
        "avg_rate_rs": avg_rate,
        "normal_eff_rate": normal_eff,
        "peak_eff_rate": peak_eff,
    }


def mock_detect_waste(
    consumption_df: pd.DataFrame,
    tariff: dict[str, Any],
    operating_hours: dict[str, Any] | None = None,
    constants: dict[str, float] | None = None,
) -> list[dict[str, Any]]:
    """Detect electricity waste items ranked by ₹/month savings with explicit formulas."""
    const = {**DEFAULT_CONSTANTS, **(constants or {})}
    df = consumption_df.copy()
    if df.empty:
        return []

    days = int((operating_hours or {}).get("operating_days", const["days_per_month"]))
    normal_eff, peak_eff, _ = _effective_rates(tariff)
    is_tod = tariff.get("type") == "Time-of-Day (ToD)"
    waste_items: list[dict[str, Any]] = []

    # 1. After-hours waste (non-refrigeration appliances left running after closing)
    after_mask = (df.get("after_hours_kwh", pd.Series(0.0, index=df.index)) > 0.5) & (
        df["category"] != "Refrigeration"
    )
    after_df = df[after_mask]
    if not after_df.empty:
        for _, row in after_df.iterrows():
            ah_kwh = float(row["after_hours_kwh"])
            ah_hrs = float(row["after_hours"])
            watts = float(row["watts"])
            qty = int(row["qty"])
            savings_rs = ah_kwh * normal_eff
            if savings_rs < 40:
                continue
            name = str(row["name"])
            is_big_or_sign = watts * qty >= 150 or row["category"] in ("Lighting", "IT & Signage")
            upfront = float(const["timer_switch_cost_rs"]) if is_big_or_sign else 0.0
            payback = (upfront / savings_rs) if savings_rs > 0 and upfront > 0 else 0.0
            waste_items.append(
                {
                    "id": f"after_{name}",
                    "title": f"Turn off {name} after closing ({ah_hrs:.1f} h/day)",
                    "short_label": f"After-hrs: {name}",
                    "appliance": name,
                    "category": "After-Hours Waste",
                    "waste_kwh_month": ah_kwh,
                    "monthly_savings_rs": savings_rs,
                    "annual_savings_rs": savings_rs * 12.0,
                    "severity": "High" if savings_rs >= 400 else "Medium",
                    "upfront_cost_rs": upfront,
                    "payback_months": payback,
                    "fix_action": (
                        f"Install a {charts.format_inr(upfront)} timer switch or shut off at closing MCB."
                        if upfront > 0
                        else "Switch off manually as part of shop closing checklist."
                    ),
                    "explanation": f"Runs {ah_hrs:.1f} hrs/day while the shop is closed, wasting {ah_kwh:.1f} units/month.",
                    "formula": (
                        f"({watts:.0f} W × {qty} × {ah_hrs:.1f} h/day × {days} days / 1000) "
                        f"× ₹{normal_eff:.2f}/kWh = {ah_kwh:.1f} kWh × ₹{normal_eff:.2f} = {charts.format_inr(savings_rs)}/mo"
                    ),
                }
            )

    # 2. Peak ToD shifting opportunity for motors & batch loads
    if is_tod and peak_eff > normal_eff:
        shiftable_cats = {"Motors & Appliances", "Other"}
        peak_mask = (df["category"].isin(shiftable_cats)) & (df.get("peak_kwh", 0.0) > 1.0)
        for _, row in df[peak_mask].iterrows():
            pk_kwh = float(row["peak_kwh"])
            pk_hrs = float(row["peak_hours"])
            spread = peak_eff - normal_eff
            savings_rs = pk_kwh * spread
            if savings_rs < 40:
                continue
            name = str(row["name"])
            waste_items.append(
                {
                    "id": f"peak_{name}",
                    "title": f"Shift {name} out of Peak ToD hours",
                    "short_label": f"Peak shift: {name}",
                    "appliance": name,
                    "category": "Peak Tariff Surcharge",
                    "waste_kwh_month": 0.0,
                    "monthly_savings_rs": savings_rs,
                    "annual_savings_rs": savings_rs * 12.0,
                    "severity": "High" if savings_rs >= 350 else "Medium",
                    "upfront_cost_rs": 0.0,
                    "payback_months": 0.0,
                    "fix_action": "Run batch/motor work before 6 PM (afternoon off-peak) instead of evening peak.",
                    "explanation": f"{pk_kwh:.1f} kWh/month runs during expensive peak hours (₹{peak_eff:.2f} vs ₹{normal_eff:.2f}/kWh).",
                    "formula": (
                        f"{pk_kwh:.1f} peak kWh × (₹{peak_eff:.2f} - ₹{normal_eff:.2f})/kWh "
                        f"(at {pk_hrs:.1f} peak h/day) = {charts.format_inr(savings_rs)}/mo"
                    ),
                }
            )

    # 3. Old high-wattage fans -> BLDC upgrade
    bldc_w = float(const["bldc_fan_watts"])
    fan_mask = (
        (df["category"] == "Fans & Ventilation") | df["name"].str.lower().str.contains("fan")
    ) & (df["watts"] > bldc_w + 15.0)
    for _, row in df[fan_mask].iterrows():
        cur_w = float(row["watts"])
        qty = int(row["qty"])
        # Assume after-hours leak is handled separately; evaluate daytime shop hours
        run_hrs = max(0.0, float(row["hours_per_day"]) - float(row["after_hours"]))
        if run_hrs <= 0 or qty <= 0:
            continue
        saved_kwh = ((cur_w - bldc_w) * qty * run_hrs * days) / 1000.0
        savings_rs = saved_kwh * normal_eff
        upfront = qty * float(const["bldc_fan_cost_rs"])
        payback = upfront / savings_rs if savings_rs > 0 else 0.0
        name = str(row["name"])
        waste_items.append(
            {
                "id": f"bldc_{name}",
                "title": f"Upgrade {qty}× {name} ({cur_w:.0f}W → {bldc_w:.0f}W BLDC)",
                "short_label": f"BLDC fans ({qty}×)",
                "appliance": name,
                "category": "Inefficient Equipment",
                "waste_kwh_month": saved_kwh,
                "monthly_savings_rs": savings_rs,
                "annual_savings_rs": savings_rs * 12.0,
                "severity": "Medium",
                "upfront_cost_rs": upfront,
                "payback_months": payback,
                "fix_action": f"Replace {qty} old {cur_w:.0f}W fans with BEE 5-star {bldc_w:.0f}W BLDC fans.",
                "explanation": f"Old induction fans draw {cur_w:.0f}W each vs {bldc_w:.0f}W for BLDC fans.",
                "formula": (
                    f"(({cur_w:.0f}W - {bldc_w:.0f}W) × {qty} × {run_hrs:.1f} h/day × {days} d / 1000) "
                    f"× ₹{normal_eff:.2f} = {saved_kwh:.1f} kWh × ₹{normal_eff:.2f} = {charts.format_inr(savings_rs)}/mo"
                ),
            }
        )

    # 4. Old fluorescent / high-watt lighting -> 18W LED upgrade
    led_w = float(const["led_tube_watts"])
    light_mask = (
        (df["category"] == "Lighting")
        & (df["watts"] > led_w + 10.0)
        & (~df["name"].str.lower().str.contains("led"))
    )
    for _, row in df[light_mask].iterrows():
        cur_w = float(row["watts"])
        qty = int(row["qty"])
        run_hrs = max(0.0, float(row["hours_per_day"]) - float(row["after_hours"]))
        if run_hrs <= 0 or qty <= 0:
            continue
        saved_kwh = ((cur_w - led_w) * qty * run_hrs * days) / 1000.0
        savings_rs = saved_kwh * normal_eff
        upfront = qty * float(const["led_tube_cost_rs"])
        payback = upfront / savings_rs if savings_rs > 0 else 0.0
        name = str(row["name"])
        waste_items.append(
            {
                "id": f"led_{name}",
                "title": f"Swap {qty}× {name} ({cur_w:.0f}W → {led_w:.0f}W LED)",
                "short_label": f"LED upgrade ({qty}×)",
                "appliance": name,
                "category": "Inefficient Equipment",
                "waste_kwh_month": saved_kwh,
                "monthly_savings_rs": savings_rs,
                "annual_savings_rs": savings_rs * 12.0,
                "severity": "High" if payback <= 4 else "Medium",
                "upfront_cost_rs": upfront,
                "payback_months": payback,
                "fix_action": f"Replace {qty} old {cur_w:.0f}W tubes with {led_w:.0f}W LED battens (pays back in ~{payback:.1f} mo).",
                "explanation": f"Old tube lights consume {cur_w / led_w:.1f}× more power than 18W LEDs.",
                "formula": (
                    f"(({cur_w:.0f}W - {led_w:.0f}W) × {qty} × {run_hrs:.1f} h/day × {days} d / 1000) "
                    f"× ₹{normal_eff:.2f} = {saved_kwh:.1f} kWh × ₹{normal_eff:.2f} = {charts.format_inr(savings_rs)}/mo"
                ),
            }
        )

    # 5. AC thermostat & fan-assist optimization
    ac_pct = float(const["ac_setpoint_savings_pct"]) / 100.0
    ac_mask = (df["category"] == "Cooling & AC") & (df["hours_per_day"] >= 4.0)
    for _, row in df[ac_mask].iterrows():
        # Evaluate on daytime open hours
        total_hrs = float(row["hours_per_day"])
        open_hrs = max(0.0, total_hrs - float(row["after_hours"]))
        if open_hrs <= 0 or total_hrs <= 0:
            continue
        open_kwh = float(row["monthly_kwh"]) * (open_hrs / total_hrs)
        saved_kwh = open_kwh * ac_pct
        blended_rate = (peak_eff * 0.4 + normal_eff * 0.6) if is_tod else normal_eff
        savings_rs = saved_kwh * blended_rate
        if savings_rs < 80:
            continue
        name = str(row["name"])
        waste_items.append(
            {
                "id": f"ac_{name}",
                "title": f"Set {name} to 24°C + clean filters monthly",
                "short_label": f"AC 24°C: {name}",
                "appliance": name,
                "category": "Cooling Optimization",
                "waste_kwh_month": saved_kwh,
                "monthly_savings_rs": savings_rs,
                "annual_savings_rs": savings_rs * 12.0,
                "severity": "High" if savings_rs >= 450 else "Medium",
                "upfront_cost_rs": 0.0,
                "payback_months": 0.0,
                "fix_action": "Lock AC remote at 24–25°C with ceiling fans on & rinse mesh filters every 30 days.",
                "explanation": f"Each 1°C raised from 20°C toward 24°C cuts compressor draw ~4–6% ({ac_pct * 100:.0f}% total).",
                "formula": (
                    f"{open_kwh:.1f} daytime kWh × {ac_pct * 100:.0f}% savings × ₹{blended_rate:.2f}/kWh "
                    f"= {saved_kwh:.1f} kWh × ₹{blended_rate:.2f} = {charts.format_inr(savings_rs)}/mo"
                ),
            }
        )

    waste_items.sort(key=lambda x: x["monthly_savings_rs"], reverse=True)
    return waste_items


def mock_compare_schedule(
    baseline_df: pd.DataFrame,
    proposed_df: pd.DataFrame,
    tariff: dict[str, Any],
    operating_days: int = 30,
    constants: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Compare baseline vs proposed appliance schedules in kWh and ₹/month."""
    base_est = mock_estimate_consumption(baseline_df, operating_days=operating_days, constants=constants)
    prop_est = mock_estimate_consumption(proposed_df, operating_days=operating_days, constants=constants)

    base_cost = mock_monthly_cost(base_est, tariff=tariff, constants=constants)
    prop_cost = mock_monthly_cost(prop_est, tariff=tariff, constants=constants)

    b_df = base_cost["df"].copy()
    p_df = prop_cost["df"].copy()

    breakdown = pd.DataFrame(
        {
            "name": b_df["name"],
            "category": b_df["category"],
            "before_kwh": b_df["monthly_kwh"],
            "after_kwh": p_df["monthly_kwh"],
            "before_rs": b_df["monthly_cost_rs"],
            "after_rs": p_df["monthly_cost_rs"],
        }
    )
    breakdown["savings_rs"] = breakdown["before_rs"] - breakdown["after_rs"]

    before_kwh = float(b_df["monthly_kwh"].sum()) if not b_df.empty else 0.0
    after_kwh = float(p_df["monthly_kwh"].sum()) if not p_df.empty else 0.0
    before_rs = float(base_cost["total_cost_rs"])
    after_rs = float(prop_cost["total_cost_rs"])
    savings_rs = before_rs - after_rs
    savings_pct = (savings_rs / before_rs * 100.0) if before_rs > 0 else 0.0

    before_peak = float(b_df["peak_kwh"].sum()) if "peak_kwh" in b_df.columns else 0.0
    after_peak = float(p_df["peak_kwh"].sum()) if "peak_kwh" in p_df.columns else 0.0

    return {
        "before_kwh": before_kwh,
        "after_kwh": after_kwh,
        "delta_kwh": before_kwh - after_kwh,
        "before_cost_rs": before_rs,
        "after_cost_rs": after_rs,
        "monthly_savings_rs": savings_rs,
        "annual_savings_rs": savings_rs * 12.0,
        "savings_pct": savings_pct,
        "before_peak_kwh": before_peak,
        "after_peak_kwh": after_peak,
        "breakdown": breakdown,
    }


def mock_get_solar_yield(
    city: str,
    roof_area_sqm: float = 25.0,
    constants: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Return solar generation potential and max roof kWp for an Indian city."""
    const = {**DEFAULT_CONSTANTS, **(constants or {})}
    base_yield = float(CITY_SOLAR_YIELD_KWH_PER_KWP_DAY.get(city, 4.6))
    usable_sqm = max(0.0, float(roof_area_sqm or 0.0)) * float(const["roof_usable_factor"])
    max_kwp = round(usable_sqm / float(const["roof_sqm_per_kwp"]), 1)
    # Apply slight thermal/wiring adjustment relative to reference PR 0.78
    pr_scale = float(const["solar_performance_ratio"]) / 0.78
    adj_yield_day = base_yield * pr_scale
    return {
        "city": city,
        "yield_kwh_per_kwp_day": adj_yield_day,
        "annual_kwh_per_kwp": adj_yield_day * 365.0,
        "roof_area_sqm": float(roof_area_sqm or 0.0),
        "usable_roof_sqm": usable_sqm,
        "max_kwp": max_kwp,
        "solar_window": "9:00 AM – 4:00 PM",
    }


def mock_evaluate_solar(
    consumption_df: pd.DataFrame,
    tariff: dict[str, Any],
    solar_yield: dict[str, Any],
    roof_area_sqm: float,
    constants: dict[str, float] | None = None,
    system_kwp: float | None = None,
    battery_kwh: float | None = None,
    actual_bill_rs: float | None = None,
    actual_kwh: float | None = None,
) -> dict[str, Any]:
    """Evaluate three cases: Grid Only, Solar Only, and Solar + Battery."""
    const = {**DEFAULT_CONSTANTS, **(constants or {})}
    days = float(const["days_per_month"])
    normal_eff, peak_eff, fixed_charge = _effective_rates(tariff)

    est_cost_res = mock_monthly_cost(consumption_df, tariff, const)
    est_kwh = float(consumption_df["monthly_kwh"].sum()) if not consumption_df.empty and "monthly_kwh" in consumption_df.columns else 0.0
    baseline_kwh = float(actual_kwh) if actual_kwh and actual_kwh > 0 else est_kwh
    baseline_bill = float(actual_bill_rs) if actual_bill_rs and actual_bill_rs > 0 else float(est_cost_res["total_cost_rs"])

    yield_day = float(solar_yield.get("yield_kwh_per_kwp_day", 4.6))
    max_kwp = float(solar_yield.get("max_kwp", round(roof_area_sqm * 0.75 / 10.0, 1)))
    monthly_gen_per_kwp = yield_day * days

    if system_kwp is None:
        needed_kwp = (baseline_kwh * 0.85) / monthly_gen_per_kwp if monthly_gen_per_kwp > 0 else 1.0
        rec_kwp = max(1.0, min(max_kwp, round(needed_kwp * 2.0) / 2.0)) if max_kwp >= 1.0 else max_kwp
    else:
        rec_kwp = max(0.0, float(system_kwp))

    if battery_kwh is None:
        rec_battery_kwh = round(max(2.0, rec_kwp * 2.0) * 2.0) / 2.0 if rec_kwp > 0 else 0.0
    else:
        rec_battery_kwh = max(0.0, float(battery_kwh))

    # Case 1: Grid Only
    case_grid = {
        "case_name": "1. Grid Only",
        "system_kwp": 0.0,
        "battery_kwh": 0.0,
        "capex_rs": 0.0,
        "monthly_gen_kwh": 0.0,
        "self_consumed_kwh": 0.0,
        "exported_kwh": 0.0,
        "new_monthly_bill_rs": baseline_bill,
        "monthly_savings_rs": 0.0,
        "annual_savings_rs": 0.0,
        "payback_years": 0.0,
        "payback_months": 0.0,
        "co2_saved_kg_yr": 0.0,
        "notes": "Status quo — 100% exposed to grid tariff hikes & outages.",
    }

    # Case 2: Rooftop Solar Only (grid-tied net metering)
    monthly_gen = rec_kwp * monthly_gen_per_kwp
    usable_gen = min(monthly_gen, baseline_kwh * 1.05) if baseline_kwh > 0 else monthly_gen
    self_consumed_solar = min(usable_gen * 0.65, baseline_kwh * 0.70)
    exported_solar = max(0.0, usable_gen - self_consumed_solar)
    export_credit_rate = normal_eff * float(const["net_metering_credit_ratio"])

    solar_only_sav = min(
        max(0.0, baseline_bill - fixed_charge),
        self_consumed_solar * normal_eff + exported_solar * export_credit_rate,
    )
    solar_only_bill = max(fixed_charge, baseline_bill - solar_only_sav)
    solar_only_capex = rec_kwp * float(const["solar_cost_per_kwp_rs"])
    solar_only_pb_mo = (solar_only_capex / solar_only_sav) if solar_only_sav > 0 else 0.0

    case_solar = {
        "case_name": "2. Solar Only",
        "system_kwp": rec_kwp,
        "battery_kwh": 0.0,
        "capex_rs": solar_only_capex,
        "monthly_gen_kwh": monthly_gen,
        "self_consumed_kwh": self_consumed_solar,
        "exported_kwh": exported_solar,
        "new_monthly_bill_rs": solar_only_bill,
        "monthly_savings_rs": solar_only_sav,
        "annual_savings_rs": solar_only_sav * 12.0,
        "payback_years": solar_only_pb_mo / 12.0,
        "payback_months": solar_only_pb_mo,
        "co2_saved_kg_yr": monthly_gen * 12.0 * float(const["grid_co2_kg_per_kwh"]),
        "notes": "Lowest capex & fastest payback. Grid needed for night & power cuts.",
    }

    # Case 3: Solar + LFP Battery Hybrid (shifts daytime surplus into evening peak hours)
    rte = float(const["battery_roundtrip_eff"])
    peak_kwh_avail = (
        float(consumption_df["peak_kwh"].sum())
        if not consumption_df.empty and "peak_kwh" in consumption_df.columns
        else baseline_kwh * 0.25
    )
    max_battery_monthly = rec_battery_kwh * 0.85 * days  # 85% usable DoD daily cycle
    stored_kwh = min(exported_solar, max_battery_monthly)
    discharged_kwh = stored_kwh * rte
    peak_offset_kwh = min(discharged_kwh, peak_kwh_avail)
    other_evening_offset_kwh = max(0.0, discharged_kwh - peak_offset_kwh)
    remaining_export_kwh = max(0.0, exported_solar - stored_kwh)

    batt_sav = min(
        max(0.0, baseline_bill - fixed_charge),
        self_consumed_solar * normal_eff
        + peak_offset_kwh * peak_eff
        + other_evening_offset_kwh * normal_eff
        + remaining_export_kwh * export_credit_rate,
    )
    batt_bill = max(fixed_charge, baseline_bill - batt_sav)
    batt_capex = solar_only_capex + rec_battery_kwh * float(const["battery_cost_per_kwh_rs"])
    batt_pb_mo = (batt_capex / batt_sav) if batt_sav > 0 else 0.0

    case_solar_batt = {
        "case_name": "3. Solar + Battery",
        "system_kwp": rec_kwp,
        "battery_kwh": rec_battery_kwh,
        "capex_rs": batt_capex,
        "monthly_gen_kwh": monthly_gen,
        "self_consumed_kwh": self_consumed_solar + discharged_kwh,
        "exported_kwh": remaining_export_kwh,
        "new_monthly_bill_rs": batt_bill,
        "monthly_savings_rs": batt_sav,
        "annual_savings_rs": batt_sav * 12.0,
        "payback_years": batt_pb_mo / 12.0,
        "payback_months": batt_pb_mo,
        "co2_saved_kg_yr": monthly_gen * 12.0 * float(const["grid_co2_kg_per_kwh"]),
        "notes": "Offsets evening Peak ToD tariff + gives blackout backup for freezers/POS.",
    }

    cases_df = pd.DataFrame([case_grid, case_solar, case_solar_batt])
    return {
        "cases": cases_df,
        "recommended_kwp": rec_kwp,
        "recommended_battery_kwh": rec_battery_kwh,
        "max_roof_kwp": max_kwp,
        "baseline_bill_rs": baseline_bill,
        "baseline_kwh": baseline_kwh,
        "solar_only": case_solar,
        "solar_battery": case_solar_batt,
        "grid_only": case_grid,
    }


def mock_payback_curve(
    solar_eval: dict[str, Any],
    years: int = 15,
    constants: dict[str, float] | None = None,
) -> pd.DataFrame:
    """Compute cumulative net cashflow (₹) for Solar Only and Solar + Battery over years."""
    const = {**DEFAULT_CONSTANTS, **(constants or {})}
    esc = float(const["tariff_escalation_pct"]) / 100.0
    deg = float(const["solar_degradation_pct"]) / 100.0
    om_pct = float(const["solar_om_pct"]) / 100.0

    solar_only = solar_eval.get("solar_only", {})
    solar_batt = solar_eval.get("solar_battery", {})

    so_capex = float(solar_only.get("capex_rs", 0.0))
    so_yr1_sav = float(solar_only.get("annual_savings_rs", 0.0))
    sb_capex = float(solar_batt.get("capex_rs", 0.0))
    sb_yr1_sav = float(solar_batt.get("annual_savings_rs", 0.0))

    rows = []
    so_cum = -so_capex
    sb_cum = -sb_capex
    for yr in range(0, int(years) + 1):
        if yr > 0:
            factor = ((1.0 + esc) ** (yr - 1)) * ((1.0 - deg) ** (yr - 1))
            so_net_yr = so_yr1_sav * factor - (so_capex * om_pct)
            sb_net_yr = sb_yr1_sav * factor - (sb_capex * om_pct)
            so_cum += so_net_yr
            sb_cum += sb_net_yr
        rows.append(
            {
                "year": yr,
                "solar_only_net_rs": round(so_cum, 0),
                "solar_battery_net_rs": round(sb_cum, 0),
            }
        )
    return pd.DataFrame(rows)


def mock_explain(results: dict[str, Any]) -> dict[str, Any]:
    """Deterministic, zero-black-box synthesis into top 3-5 prioritized shopkeeper actions."""
    waste_items: list[dict[str, Any]] = list(results.get("waste_items") or [])
    solar_eval: dict[str, Any] = results.get("solar_eval") or {}
    bill_rs = float(results.get("actual_bill_rs", 0.0) or 0.0)

    actions: list[dict[str, Any]] = []

    # Pull top non-solar operational/equipment actions ordered by fast payback then savings
    sorted_waste = sorted(
        waste_items,
        key=lambda item: (
            0 if float(item.get("payback_months", 0.0)) <= 6.0 else 1,
            -float(item.get("monthly_savings_rs", 0.0)),
        ),
    )

    for item in sorted_waste[:3]:
        sav = float(item.get("monthly_savings_rs", 0.0))
        if sav <= 0:
            continue
        pb = float(item.get("payback_months", 0.0))
        do_text = str(item.get("fix_action") or item.get("title", "Optimize load"))
        title = str(item.get("title", do_text))
        pb_label = "0 months (immediate)" if pb <= 0.05 else f"{pb:.1f} months"
        actions.append(
            {
                "action": f"{title} — {do_text}",
                "short_label": str(item.get("short_label", title)),
                "headline": f"Do: {title} → Save {charts.format_inr(sav)}/month, payback {pb_label}",
                "monthly_savings_rs": sav,
                "annual_savings_rs": sav * 12.0,
                "upfront_cost_rs": float(item.get("upfront_cost_rs", 0.0)),
                "payback_months": pb,
                "category": str(item.get("category", "Quick Win")),
                "why": str(item.get("explanation", "")),
                "formula": str(item.get("formula", "")),
            }
        )

    # Add Solar Only or Solar + Battery if viable
    solar_only = solar_eval.get("solar_only", {})
    solar_batt = solar_eval.get("solar_battery", {})
    tariff = results.get("tariff", {})
    use_batt = tariff.get("type") == "Time-of-Day (ToD)" and float(solar_batt.get("monthly_savings_rs", 0.0)) > float(solar_only.get("monthly_savings_rs", 0.0)) * 1.12
    chosen_solar = solar_batt if use_batt else solar_only

    if float(chosen_solar.get("monthly_savings_rs", 0.0)) > 100 and float(chosen_solar.get("system_kwp", 0.0)) > 0:
        kwp = float(chosen_solar.get("system_kwp", 0.0))
        bkwh = float(chosen_solar.get("battery_kwh", 0.0))
        sav = float(chosen_solar.get("monthly_savings_rs", 0.0))
        capex = float(chosen_solar.get("capex_rs", 0.0))
        pb = float(chosen_solar.get("payback_months", 0.0))
        solar_title = (
            f"Install {kwp:.1f} kWp Rooftop Solar + {bkwh:.1f} kWh Battery"
            if bkwh > 0
            else f"Install {kwp:.1f} kWp Rooftop Solar (Grid-Tied)"
        )
        actions.append(
            {
                "action": solar_title,
                "short_label": f"{kwp:.1f} kWp Solar" + (" + Batt" if bkwh > 0 else ""),
                "headline": f"Do: {solar_title} → Save {charts.format_inr(sav)}/month, payback {pb:.1f} months",
                "monthly_savings_rs": sav,
                "annual_savings_rs": sav * 12.0,
                "upfront_cost_rs": capex,
                "payback_months": pb,
                "category": "Solar & Storage",
                "why": str(chosen_solar.get("notes", "Generates clean daytime power on your existing shop roof.")),
                "formula": (
                    f"{kwp:.1f} kWp × {chosen_solar.get('monthly_gen_kwh', 0.0) / max(kwp, 0.1):.0f} kWh/kWp/mo "
                    f"offsetting grid bill → Net Capex {charts.format_inr(capex)} / {charts.format_inr(sav)}/mo = {pb:.1f} months"
                ),
            }
        )

    # Ensure 3-5 clean ranked items
    if len(actions) < 3 and len(sorted_waste) > len(actions) - 1:
        for item in sorted_waste[3:]:
            if len(actions) >= 5:
                break
            sav = float(item.get("monthly_savings_rs", 0.0))
            if sav <= 0:
                continue
            pb = float(item.get("payback_months", 0.0))
            title = str(item.get("title", "Optimize usage"))
            pb_label = "0 months (immediate)" if pb <= 0.05 else f"{pb:.1f} months"
            actions.append(
                {
                    "action": title,
                    "short_label": str(item.get("short_label", title)),
                    "headline": f"Do: {title} → Save {charts.format_inr(sav)}/month, payback {pb_label}",
                    "monthly_savings_rs": sav,
                    "annual_savings_rs": sav * 12.0,
                    "upfront_cost_rs": float(item.get("upfront_cost_rs", 0.0)),
                    "payback_months": pb,
                    "category": str(item.get("category", "Efficiency")),
                    "why": str(item.get("explanation", "")),
                    "formula": str(item.get("formula", "")),
                }
            )

    actions = actions[:5]
    for idx, act in enumerate(actions, start=1):
        act["rank"] = idx

    total_monthly = sum(float(a["monthly_savings_rs"]) for a in actions)
    quick_monthly = sum(float(a["monthly_savings_rs"]) for a in actions if float(a["payback_months"]) <= 6.0)
    pct_cut = (total_monthly / bill_rs * 100.0) if bill_rs > 0 else 0.0

    summary = (
        f"You can cut up to {charts.format_inr(total_monthly)}/month (~{pct_cut:.0f}% of your bill). "
        f"Start with zero/low-cost fixes to save {charts.format_inr(quick_monthly)}/month immediately."
        if actions
        else "Add your shop appliances in Setup to unlock prioritized savings actions."
    )

    return {"summary": summary, "actions": actions}


# ---------------------------------------------------------------------------
# Normalizers for external teammate module outputs
# ---------------------------------------------------------------------------

def _to_engine_df(df: pd.DataFrame) -> pd.DataFrame:
    """Adapt UI appliance DataFrame for calc.* modules (boolean after_hours)."""
    out = sanitize_appliances_df(df)
    if not out.empty:
        out["after_hours"] = pd.to_numeric(out["after_hours"], errors="coerce").fillna(0.0) > 0.0
    else:
        out["after_hours"] = pd.Series(dtype=bool)
    return out


def _to_engine_tariff(tariff: dict[str, Any]) -> dict[str, Any]:
    """Adapt UI tariff dict for calc.consumption.parse_tariff (with electricity duty applied)."""
    normal_eff, peak_eff, fixed = _effective_rates(tariff)
    if tariff.get("type") == "Time-of-Day (ToD)":
        return {
            "type": "tod",
            "peak_rate": peak_eff,
            "off_peak_rate": normal_eff,
            "fixed_charge": fixed,
        }
    return {
        "type": "flat",
        "rate": normal_eff,
        "fixed_charge": fixed,
    }


def _enrich_ui_columns(df: pd.DataFrame, ui_df: pd.DataFrame, operating_days: int) -> pd.DataFrame:
    """Ensure UI chart columns (monthly_kwh, after_hours_kwh, peak_kwh, share_pct) exist."""
    out = df.copy()
    if "monthly_kwh" not in out.columns and "kwh_month" in out.columns:
        out["monthly_kwh"] = pd.to_numeric(out["kwh_month"], errors="coerce").fillna(0.0)
    if "monthly_cost_rs" not in out.columns and "cost_month" in out.columns:
        out["monthly_cost_rs"] = pd.to_numeric(out["cost_month"], errors="coerce").fillna(0.0)
    if "offpeak_kwh" not in out.columns and "off_peak_kwh" in out.columns:
        out["offpeak_kwh"] = pd.to_numeric(out["off_peak_kwh"], errors="coerce").fillna(0.0)
    if "after_hours_kwh" not in out.columns and not out.empty and not ui_df.empty and len(out) == len(ui_df):
        ah_hrs = pd.to_numeric(ui_df["after_hours"], errors="coerce").fillna(0.0).values
        watts = pd.to_numeric(out["watts"], errors="coerce").fillna(0.0).values
        qty = pd.to_numeric(out["qty"], errors="coerce").fillna(0.0).values
        out["after_hours_kwh"] = (watts * qty * ah_hrs * float(operating_days)) / 1000.0
    if "share_pct" not in out.columns and "monthly_kwh" in out.columns:
        tot = float(out["monthly_kwh"].sum())
        out["share_pct"] = (out["monthly_kwh"] / tot * 100.0) if tot > 0 else 0.0
    return out


def _normalize_estimate_result(raw: Any, ui_df: pd.DataFrame, operating_days: int) -> dict[str, Any]:
    """Normalize estimate_consumption() output from either DataFrame or dict."""
    if isinstance(raw, dict) and isinstance(raw.get("df"), pd.DataFrame):
        df_out = _enrich_ui_columns(raw["df"], ui_df, operating_days)
        return {**raw, "df": df_out}
    if isinstance(raw, pd.DataFrame):
        df_out = _enrich_ui_columns(raw, ui_df, operating_days)
        return {"df": df_out, "total_kwh": float(df_out["monthly_kwh"].sum()) if "monthly_kwh" in df_out.columns else 0.0}
    df_fb = mock_estimate_consumption(ui_df, operating_days)
    return {"df": df_fb, "total_kwh": float(df_fb["monthly_kwh"].sum()) if not df_fb.empty else 0.0}


def _normalize_calibrate_result(
    raw: Any,
    est_df: pd.DataFrame,
    actual_kwh: float,
    actual_bill_rs: float,
    ui_df: pd.DataFrame | None = None,
    operating_days: int = 30,
) -> dict[str, Any]:
    """Normalize calibrate() output whether teammate returns dict or DataFrame."""
    ref_ui = ui_df if ui_df is not None else est_df
    if isinstance(raw, pd.DataFrame):
        df_out = _enrich_ui_columns(raw, ref_ui, operating_days)
        est_kwh = float(df_out["monthly_kwh"].sum()) if "monthly_kwh" in df_out.columns else float(est_df.get("monthly_kwh", pd.Series(dtype=float)).sum())
        gap_kwh = actual_kwh - est_kwh
        return {
            "df": df_out,
            "estimated_kwh": est_kwh,
            "actual_kwh": actual_kwh,
            "actual_bill_rs": actual_bill_rs,
            "gap_kwh": gap_kwh,
            "gap_pct": (gap_kwh / actual_kwh * 100.0) if actual_kwh > 0 else 0.0,
            "scale_factor": (actual_kwh / est_kwh) if est_kwh > 0 else 1.0,
        }
    if isinstance(raw, dict):
        raw_df = raw.get("df", raw.get("data", est_df))
        df_out = _enrich_ui_columns(raw_df, ref_ui, operating_days)
        est_kwh = float(raw.get("estimated_kwh", df_out["monthly_kwh"].sum() if "monthly_kwh" in df_out.columns else 0.0))
        act_kwh = float(raw.get("actual_kwh", actual_kwh))
        gap_kwh = float(raw.get("gap_kwh", act_kwh - est_kwh))
        return {
            "df": df_out,
            "estimated_kwh": est_kwh,
            "actual_kwh": act_kwh,
            "actual_bill_rs": float(raw.get("actual_bill_rs", actual_bill_rs)),
            "gap_kwh": gap_kwh,
            "gap_pct": float(raw.get("gap_pct", (gap_kwh / act_kwh * 100.0) if act_kwh > 0 else 0.0)),
            "scale_factor": float(raw.get("scale_factor", raw.get("scaling_factor", (act_kwh / est_kwh) if est_kwh > 0 else 1.0))),
            "formula": str(raw.get("formula", "")),
        }
    return mock_calibrate(est_df, actual_kwh, actual_bill_rs)


def _normalize_cost_result(
    raw: Any,
    df: pd.DataFrame,
    tariff: dict[str, Any],
    const: dict[str, float],
    ui_df: pd.DataFrame | None = None,
    operating_days: int = 30,
) -> dict[str, Any]:
    """Normalize monthly_cost() output whether teammate returns dict, DataFrame, or scalar."""
    ref_ui = ui_df if ui_df is not None else df
    if isinstance(raw, dict):
        out = dict(raw)
        raw_df = out.get("breakdown") if isinstance(out.get("breakdown"), pd.DataFrame) else out.get("df", df)
        df_out = _enrich_ui_columns(raw_df, ref_ui, operating_days)
        out["df"] = df_out
        if "total_cost_rs" not in out:
            if "total_cost" in out:
                out["total_cost_rs"] = float(out["total_cost"])
            elif "monthly_cost_rs" in df_out.columns:
                out["total_cost_rs"] = float(df_out["monthly_cost_rs"].sum())
            else:
                out["total_cost_rs"] = 0.0
        return out
    if isinstance(raw, pd.DataFrame):
        df_out = _enrich_ui_columns(raw, ref_ui, operating_days)
        cost_col = next((c for c in ("monthly_cost_rs", "cost_month", "monthly_cost", "cost_rs") if c in df_out.columns), None)
        total = float(df_out[cost_col].sum()) if cost_col else 0.0
        return {"df": df_out, "total_cost_rs": total}
    if isinstance(raw, (int, float)):
        fallback = mock_monthly_cost(df, tariff, const)
        fallback["total_cost_rs"] = float(raw)
        return fallback
    return mock_monthly_cost(df, tariff, const)


def _normalize_waste_result(raw: Any) -> list[dict[str, Any]]:
    """Normalize detect_waste() output from either calc.waste or mock schema."""
    if isinstance(raw, pd.DataFrame):
        items = raw.to_dict("records")
    elif isinstance(raw, list):
        items = list(raw)
    else:
        return []

    normalized: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            normalized.append({"title": str(item), "monthly_savings_rs": 0.0})
            continue
        if "rupees_per_month" in item and "monthly_savings_rs" not in item:
            sav_mo = float(item.get("rupees_per_month", 0.0) or 0.0)
            issue = str(item.get("issue", "Waste"))
            appl = str(item.get("appliance", ""))
            fix = str(item.get("fix", ""))
            normalized.append(
                {
                    "title": f"{issue}: {appl}" if appl else issue,
                    "short_label": appl or issue,
                    "appliance": appl,
                    "category": issue,
                    "waste_kwh_month": float(item.get("kwh_wasted", 0.0) or 0.0),
                    "monthly_savings_rs": sav_mo,
                    "annual_savings_rs": sav_mo * 12.0,
                    "severity": "High" if sav_mo >= 400 else ("Medium" if sav_mo >= 150 else "Low"),
                    "upfront_cost_rs": 0.0,
                    "payback_months": 0.0,
                    "fix_action": fix,
                    "explanation": fix,
                    "formula": str(item.get("formula", "")),
                }
            )
        else:
            normalized.append(dict(item))
    return normalized


def _normalize_schedule_result(raw: Any, fallback_fn: Callable[..., Any], fallback_args: tuple[Any, ...]) -> dict[str, Any]:
    """Normalize compare_schedule() output from either calc.schedule or mock schema."""
    if not isinstance(raw, dict):
        return fallback_fn(*fallback_args)
    if "before_cost_rs" in raw and "breakdown" in raw:
        return raw
    if "before_cost" in raw and "after_cost" in raw:
        b_res = raw.get("before_breakdown", {})
        a_res = raw.get("after_breakdown", {})
        b_df = b_res.get("breakdown") if isinstance(b_res, dict) else pd.DataFrame()
        a_df = a_res.get("breakdown") if isinstance(a_res, dict) else pd.DataFrame()
        if isinstance(b_df, pd.DataFrame) and isinstance(a_df, pd.DataFrame) and not b_df.empty and not a_df.empty:
            breakdown = pd.DataFrame(
                {
                    "name": b_df["name"],
                    "category": b_df["category"],
                    "before_kwh": b_df["kwh_month"],
                    "after_kwh": a_df["kwh_month"],
                    "before_rs": b_df["cost_month"],
                    "after_rs": a_df["cost_month"],
                    "savings_rs": b_df["cost_month"] - a_df["cost_month"],
                }
            )
        else:
            breakdown = pd.DataFrame()
        sav = float(raw.get("savings", 0.0) or 0.0)
        return {
            "before_kwh": float(raw.get("before_kwh", 0.0) or 0.0),
            "after_kwh": float(raw.get("after_kwh", 0.0) or 0.0),
            "delta_kwh": float(raw.get("kwh_saved", 0.0) or 0.0),
            "before_cost_rs": float(raw.get("before_cost", 0.0) or 0.0),
            "after_cost_rs": float(raw.get("after_cost", 0.0) or 0.0),
            "monthly_savings_rs": sav,
            "annual_savings_rs": sav * 12.0,
            "savings_pct": float(raw.get("savings_pct", 0.0) or 0.0),
            "breakdown": breakdown,
            "formula": str(raw.get("formula", "")),
        }
    return fallback_fn(*fallback_args)


def _normalize_solar_eval(
    raw: Any,
    fallback_args: tuple[Any, ...],
    yield_day: float = 4.5,
    days_per_month: float = 30.0,
) -> dict[str, Any]:
    """Normalize evaluate_solar() output into canonical cases DataFrame + summary dict."""
    if isinstance(raw, pd.DataFrame):
        fb = mock_evaluate_solar(*fallback_args)
        fb["cases"] = raw
        return fb
    if isinstance(raw, dict):
        cases_val = raw.get("cases")
        if isinstance(cases_val, dict):
            # Native calc.solar.evaluate_solar schema: {"no_solar": {...}, "solar_only": {...}, "solar_plus_battery": {...}}
            key_order = ["no_solar", "solar_only", "solar_plus_battery"]
            case_rows = []
            mapped: dict[str, dict[str, Any]] = {}
            for k in key_order:
                c = cases_val.get(k)
                if not isinstance(c, dict):
                    continue
                pb_yrs = float(c["payback_years"]) if c.get("payback_years") is not None else 0.0
                kwp = float(c.get("system_kwp", 0.0) or 0.0)
                ann_sav = float(c.get("annual_savings_inr", 0.0) or 0.0)
                ann_bill = float(c.get("annual_bill_inr", 0.0) or 0.0)
                row = {
                    "case_name": str(c.get("label", k)),
                    "system_kwp": kwp,
                    "battery_kwh": float(c.get("battery_kwh", 0.0) or 0.0),
                    "capex_rs": float(c.get("upfront_cost_inr", 0.0) or 0.0),
                    "monthly_gen_kwh": kwp * yield_day * days_per_month,
                    "self_consumed_kwh": float(c.get("self_consumed_kwh_yr", 0.0) or 0.0) / 12.0,
                    "exported_kwh": float(c.get("exported_kwh_yr", 0.0) or 0.0) / 12.0,
                    "new_monthly_bill_rs": ann_bill / 12.0,
                    "monthly_savings_rs": ann_sav / 12.0,
                    "annual_savings_rs": ann_sav,
                    "payback_years": pb_yrs,
                    "payback_months": pb_yrs * 12.0,
                    "co2_saved_kg_yr": float(c.get("co2_avoided_kg_yr", 0.0) or 0.0),
                    "notes": str(c.get("formula", "")),
                }
                case_rows.append(row)
                mapped[k] = row

            return {
                "cases": pd.DataFrame(case_rows),
                "recommended_kwp": float(raw.get("system_kwp", 0.0) or 0.0),
                "recommended_battery_kwh": float(raw.get("battery_kwh", 0.0) or 0.0),
                "grid_only": mapped.get("no_solar", {}),
                "solar_only": mapped.get("solar_only", {}),
                "solar_battery": mapped.get("solar_plus_battery", {}),
                "formula": str(raw.get("formula", "")),
                "raw_evaluation": raw,
            }
        if isinstance(cases_val, list):
            raw = {**raw, "cases": pd.DataFrame(cases_val)}
        return raw
    return mock_evaluate_solar(*fallback_args)


def _normalize_payback_curve(raw: Any, fallback_eval: dict[str, Any], constants: dict[str, float]) -> tuple[pd.DataFrame, str]:
    """Normalize payback_curve() output from either DataFrame or calc.solar dict schema."""
    if isinstance(raw, pd.DataFrame):
        return raw, ""
    if isinstance(raw, dict):
        formula = str(raw.get("formula", ""))
        if isinstance(raw.get("rows"), list) and raw["rows"]:
            df = pd.DataFrame(raw["rows"]).rename(
                columns={
                    "solar_only": "solar_only_net_rs",
                    "solar_plus_battery": "solar_battery_net_rs",
                }
            )
            return df, formula
        if isinstance(raw.get("series"), dict) and isinstance(raw.get("years"), list):
            s = raw["series"]
            df = pd.DataFrame(
                {
                    "year": raw["years"],
                    "solar_only_net_rs": s.get("solar_only", []),
                    "solar_battery_net_rs": s.get("solar_plus_battery", []),
                }
            )
            return df, formula
    return mock_payback_curve(fallback_eval, 15, constants), ""


def _normalize_explain_result(raw: Any, fallback_results: dict[str, Any]) -> dict[str, Any]:
    """Normalize ai.explain.explain(results) output whether dict, list, or str."""
    if isinstance(raw, dict) and "actions" in raw:
        return raw
    if isinstance(raw, list):
        actions = []
        for idx, item in enumerate(raw[:5], start=1):
            if isinstance(item, dict):
                actions.append({"rank": idx, **item})
            else:
                actions.append(
                    {
                        "rank": idx,
                        "action": str(item),
                        "headline": str(item),
                        "monthly_savings_rs": 0.0,
                        "payback_months": 0.0,
                    }
                )
        return {"summary": "Prioritized actions from advisor:", "actions": actions}
    if isinstance(raw, str) and raw.strip():
        fb = mock_explain(fallback_results)
        fb["summary"] = raw.strip()
        return fb
    return mock_explain(fallback_results)


# ---------------------------------------------------------------------------
# Session state management
# ---------------------------------------------------------------------------

def _demo_dataframe(demo_name: str) -> pd.DataFrame:
    rows = DEMO_SHOPS[demo_name]["appliances"]
    return pd.DataFrame(rows, columns=APPLIANCE_COLUMNS)


def _apply_demo_shop(demo_name: str | None = None) -> None:
    """Load selected demo shop into session state safely (used in callbacks & init)."""
    selected = demo_name or st.session_state.get("demo_choice", "Kirana & General Store")
    preset = DEMO_SHOPS[selected]

    st.session_state["business_type"] = preset["business_type"]
    st.session_state["city"] = preset["city"]
    st.session_state["bill_rs"] = float(preset["bill_rs"])
    st.session_state["bill_kwh"] = float(preset["bill_kwh"])
    st.session_state["tariff_type"] = preset["tariff_type"]
    st.session_state["flat_rate_rs"] = float(preset["flat_rate_rs"])
    st.session_state["normal_rate_rs"] = float(preset["normal_rate_rs"])
    st.session_state["peak_rate_rs"] = float(preset["peak_rate_rs"])
    st.session_state["fixed_charge_rs"] = float(preset["fixed_charge_rs"])
    st.session_state["duty_pct"] = float(preset["duty_pct"])
    st.session_state["open_hour"] = int(preset["open_hour"])
    st.session_state["close_hour"] = int(preset["close_hour"])
    st.session_state["operating_days"] = int(preset["operating_days"])
    st.session_state["roof_area_sqft"] = float(preset["roof_area_sqft"])
    st.session_state["base_appliances_df"] = _demo_dataframe(selected)
    st.session_state["editor_version"] = st.session_state.get("editor_version", 0) + 1
    st.session_state["sched_days"] = int(preset["operating_days"])
    st.session_state.pop("solar_kwp_slider", None)
    st.session_state.pop("solar_batt_slider", None)


def _clear_appliances() -> None:
    """Reset the editable appliance table to a blank starter row."""
    st.session_state["base_appliances_df"] = pd.DataFrame(
        [["LED Tube Lights", 18, 4, 12.0, 3.0, 0.0, "Lighting"]],
        columns=APPLIANCE_COLUMNS,
    )
    st.session_state["editor_version"] = st.session_state.get("editor_version", 0) + 1


def _reset_constants() -> None:
    """Restore all editable constants in Tab 7 to factory defaults."""
    for key, val in DEFAULT_CONSTANTS.items():
        st.session_state[f"const_{key}"] = val


def init_session_state() -> None:
    """Initialize all session state defaults once on first app load."""
    if "initialized" in st.session_state:
        return
    st.session_state["demo_choice"] = "Kirana & General Store"
    st.session_state["editor_version"] = 0
    _apply_demo_shop("Kirana & General Store")
    _reset_constants()
    st.session_state["initialized"] = True


def get_constants_from_state() -> dict[str, float]:
    """Read editable constants from session state."""
    return {
        key: float(st.session_state.get(f"const_{key}", default_val))
        for key, default_val in DEFAULT_CONSTANTS.items()
    }


def get_tariff_from_state() -> dict[str, Any]:
    """Build current tariff configuration dict from Setup inputs."""
    return {
        "type": st.session_state.get("tariff_type", "Time-of-Day (ToD)"),
        "flat_rate_rs": float(st.session_state.get("flat_rate_rs", 8.8)),
        "normal_rate_rs": float(st.session_state.get("normal_rate_rs", 8.2)),
        "peak_rate_rs": float(st.session_state.get("peak_rate_rs", 11.2)),
        "fixed_charge_rs": float(st.session_state.get("fixed_charge_rs", 350.0)),
        "duty_pct": float(st.session_state.get("duty_pct", 5.0)),
    }


# ---------------------------------------------------------------------------
# Styling & UI helpers
# ---------------------------------------------------------------------------

def inject_mobile_css() -> None:
    """Apply clean, mobile-friendly card & touch-target CSS."""
    st.markdown(
        """
        <style>
        .block-container {
            padding-top: 1.2rem;
            padding-bottom: 2.5rem;
            max-width: 880px;
        }
        .ww-hero {
            background: linear-gradient(135deg, #0F766E 0%, #115E59 100%);
            color: #FFFFFF;
            padding: 1rem 1.2rem;
            border-radius: 14px;
            margin-bottom: 0.9rem;
        }
        .ww-hero h1 {
            font-size: 1.45rem;
            margin: 0 0 0.25rem 0;
            color: #FFFFFF;
        }
        .ww-hero p {
            font-size: 0.92rem;
            margin: 0;
            opacity: 0.92;
        }
        .ww-card {
            border: 1px solid rgba(148, 163, 184, 0.35);
            border-left: 5px solid #0F766E;
            border-radius: 10px;
            padding: 0.85rem 1rem;
            margin-bottom: 0.65rem;
            background: rgba(248, 250, 252, 0.04);
        }
        .ww-card-high { border-left-color: #DC2626; }
        .ww-card-medium { border-left-color: #D97706; }
        .ww-card-low { border-left-color: #0284C7; }
        .ww-badge {
            display: inline-block;
            padding: 0.12rem 0.55rem;
            border-radius: 999px;
            font-size: 0.74rem;
            font-weight: 600;
            margin-right: 0.4rem;
        }
        .ww-badge-high { background: rgba(220,38,38,0.14); color: #DC2626; }
        .ww-badge-medium { background: rgba(217,119,6,0.15); color: #B45309; }
        .ww-badge-low { background: rgba(2,132,199,0.15); color: #0369A1; }
        .ww-badge-teal { background: rgba(15,118,110,0.15); color: #0F766E; }
        div[data-baseweb="tab-list"] {
            gap: 0.25rem;
            overflow-x: auto;
            scrollbar-width: thin;
        }
        button[data-baseweb="tab"] {
            font-size: 0.88rem;
            padding: 0.45rem 0.75rem;
            white-space: nowrap;
        }
        @media (max-width: 640px) {
            .block-container { padding-left: 0.75rem; padding-right: 0.75rem; }
            .ww-hero h1 { font-size: 1.25rem; }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------------------
# Tab Renderers (Pages 1 to 7)
# ---------------------------------------------------------------------------

def render_setup_tab() -> pd.DataFrame:
    """Page 1: Shop profile, electricity bill, tariff, roof area & editable appliance table."""
    st.subheader("1. Shop Setup & Appliances")
    st.caption("Enter your shop details and electricity bill, or load a sample Indian shop in one tap.")

    demo_col1, demo_col2 = st.columns([2, 1])
    with demo_col1:
        st.selectbox(
            "Sample shop preset",
            options=list(DEMO_SHOPS.keys()),
            key="demo_choice",
            label_visibility="collapsed",
        )
    with demo_col2:
        st.button(
            "Load demo shop",
            type="primary",
            on_click=_apply_demo_shop,
            **_stretch_kwargs(st.button),
        )

    c1, c2 = st.columns(2)
    with c1:
        st.selectbox("Shop / Business Type", BUSINESS_TYPES, key="business_type")
        st.number_input("Monthly Electricity Bill (₹)", min_value=0.0, step=100.0, format="%.0f", key="bill_rs")
        st.selectbox("City (for Solar Yield)", list(CITY_SOLAR_YIELD_KWH_PER_KWP_DAY.keys()), key="city")
    with c2:
        st.number_input(
            "Monthly Units Billed (kWh / units)",
            min_value=0.0,
            step=10.0,
            format="%.0f",
            key="bill_kwh",
            help="Found as 'Units Consumed' or 'Billed kWh' on your electricity bill.",
        )
        st.number_input(
            "Available Roof Area (sq.ft)",
            min_value=0.0,
            max_value=20000.0,
            step=25.0,
            format="%.0f",
            key="roof_area_sqft",
            help="Shadow-free terrace/roof area available for solar panels (100 sq.ft ≈ 9.3 m²).",
        )
        st.number_input("Operating Days / Month", min_value=1, max_value=31, step=1, key="operating_days")

    # Operating hours & tariff
    h1, h2 = st.columns(2)
    with h1:
        open_hr = st.slider("Shop Opens (Hour)", 0, 23, key="open_hour", format="%d:00")
    with h2:
        close_hr = st.slider("Shop Closes (Hour)", 1, 24, key="close_hour", format="%d:00")

    shop_open_hrs = (close_hr - open_hr) if close_hr >= open_hr else (24 - open_hr + close_hr)

    st.radio(
        "Electricity Tariff Structure",
        options=["Flat", "Time-of-Day (ToD)"],
        horizontal=True,
        key="tariff_type",
    )

    if st.session_state["tariff_type"] == "Flat":
        t1, t2, t3 = st.columns(3)
        with t1:
            st.number_input("Energy Rate (₹/kWh)", min_value=0.5, max_value=30.0, step=0.25, key="flat_rate_rs")
        with t2:
            st.number_input("Fixed Charge (₹/mo)", min_value=0.0, max_value=10000.0, step=50.0, key="fixed_charge_rs")
        with t3:
            st.number_input("Electricity Duty (%)", min_value=0.0, max_value=30.0, step=0.5, key="duty_pct")
    else:
        t1, t2, t3, t4 = st.columns(4)
        with t1:
            st.number_input("Normal Rate (₹/kWh)", min_value=0.5, max_value=30.0, step=0.25, key="normal_rate_rs")
        with t2:
            st.number_input("Peak ToD Rate (₹/kWh)", min_value=0.5, max_value=35.0, step=0.25, key="peak_rate_rs")
        with t3:
            st.number_input("Fixed Charge (₹/mo)", min_value=0.0, max_value=10000.0, step=50.0, key="fixed_charge_rs")
        with t4:
            st.number_input("Duty / Tax (%)", min_value=0.0, max_value=30.0, step=0.5, key="duty_pct")

    st.markdown("---")
    hdr_col, clr_col = st.columns([3, 1])
    with hdr_col:
        st.markdown("#### Shop Appliances & Daily Usage")
        st.caption("Edit watts, quantity, hours/day, peak hours (e.g. 6–10 PM), and after-hours (left on when closed).")
    with clr_col:
        st.button("Reset to 1 row", on_click=_clear_appliances, **_stretch_kwargs(st.button))

    editor_key = f"appliances_editor_{st.session_state['editor_version']}"
    edited_raw = st.data_editor(
        st.session_state["base_appliances_df"],
        key=editor_key,
        num_rows="dynamic",
        hide_index=True,
        **_stretch_kwargs(st.data_editor),
        column_config={
            "name": st.column_config.TextColumn("Appliance", width="medium", required=True),
            "watts": st.column_config.NumberColumn("Watts (W)", min_value=0, max_value=50000, step=5, format="%d"),
            "qty": st.column_config.NumberColumn("Qty", min_value=0, max_value=500, step=1, format="%d"),
            "hours_per_day": st.column_config.NumberColumn("Total hrs/day", min_value=0.0, max_value=24.0, step=0.5, format="%.1f"),
            "peak_hours": st.column_config.NumberColumn("Peak hrs/day", min_value=0.0, max_value=24.0, step=0.5, format="%.1f"),
            "after_hours": st.column_config.NumberColumn("After-hrs/day", min_value=0.0, max_value=24.0, step=0.5, format="%.1f"),
            "category": st.column_config.SelectboxColumn("Category", options=CATEGORIES, required=True),
        },
    )

    clean_df = sanitize_appliances_df(edited_raw)
    total_kw = float(((clean_df["watts"] * clean_df["qty"]) / 1000.0).sum()) if not clean_df.empty else 0.0
    roof_sqm = float(st.session_state["roof_area_sqft"]) * 0.092903
    implied_rate = (
        float(st.session_state["bill_rs"]) / float(st.session_state["bill_kwh"])
        if float(st.session_state["bill_kwh"]) > 0
        else 0.0
    )

    m1, m2, m3 = st.columns(3)
    m1.metric("Shop Open Window", f"{shop_open_hrs} hrs/day")
    m2.metric("Connected Load", f"{total_kw:.2f} kW")
    m3.metric("Effective Bill Rate", f"₹{implied_rate:.2f}/kWh" if implied_rate > 0 else f"{roof_sqm:.1f} m² roof")

    return clean_df


def render_money_tab(
    cost_result: dict[str, Any],
    cal_result: dict[str, Any],
    actual_bill_rs: float,
) -> None:
    """Page 2: Where your money goes (consumption pie, gap vs bill, appliance split)."""
    st.subheader("2. Where Your Money Goes")
    df = cost_result.get("df", pd.DataFrame())
    est_kwh = float(cal_result.get("estimated_kwh", 0.0))
    act_kwh = float(cal_result.get("actual_kwh", 0.0))
    gap_kwh = float(cal_result.get("gap_kwh", 0.0))
    gap_pct = float(cal_result.get("gap_pct", 0.0))
    est_rs = float(cost_result.get("total_cost_rs", 0.0))

    k1, k2, k3 = st.columns(3)
    k1.metric("Your Actual Bill", charts.format_inr(actual_bill_rs), f"{act_kwh:.0f} kWh")
    k2.metric("Appliance Estimate", charts.format_inr(est_rs), f"{est_kwh:.0f} kWh")
    gap_label = f"+{gap_kwh:.0f} kWh" if gap_kwh >= 0 else f"{gap_kwh:.0f} kWh"
    k3.metric("Bill vs Estimate Gap", gap_label, f"{gap_pct:+.1f}%", delta_color="inverse")

    c_opt1, c_opt2 = st.columns(2)
    with c_opt1:
        group_mode = st.radio("Group slice by", ["Category", "Appliance"], horizontal=True, key="pie_group")
    with c_opt2:
        metric_mode = st.radio("Show values in", ["₹ / month", "kWh / month"], horizontal=True, key="pie_metric")

    _render_chart(
        charts.consumption_pie_chart(
            df,
            group_by="category" if group_mode == "Category" else "name",
            metric="cost" if metric_mode.startswith("₹") else "kwh",
        ),
        key="chart_money_pie",
    )

    _render_chart(
        charts.bill_gap_chart(
            estimated_kwh=est_kwh,
            actual_kwh=act_kwh,
            estimated_rs=est_rs,
            actual_rs=actual_bill_rs,
        ),
        key="chart_bill_gap",
    )

    if act_kwh > 0:
        if gap_kwh > 0.12 * act_kwh:
            st.info(
                f"Your actual bill is **{gap_kwh:.0f} kWh ({gap_pct:.1f}%) higher** than the listed appliances. "
                "Common reasons: uncounted appliances (water pump, kettle, iron), dirty fridge coils, or longer actual hours."
            )
        elif gap_kwh < -0.12 * act_kwh:
            st.info(
                f"Your appliance estimate is **{abs(gap_kwh):.0f} kWh higher** than the bill — likely some appliances run fewer hours or at lower load."
            )
        else:
            st.success(f"Good match! Your appliance list accounts for **{100.0 - abs(gap_pct):.1f}%** of your actual bill.")

    _render_chart(charts.appliance_breakdown_bar(df), key="chart_appliance_bar")

    with st.expander("See appliance-by-appliance table"):
        if not df.empty:
            cols = [c for c in ("name", "category", "watts", "qty", "hours_per_day", "monthly_kwh", "monthly_cost_rs", "share_pct") if c in df.columns]
            display_df = df[cols].copy()
            if "monthly_kwh" in display_df.columns:
                display_df["monthly_kwh"] = display_df["monthly_kwh"].round(1)
            if "monthly_cost_rs" in display_df.columns:
                display_df["monthly_cost_rs"] = display_df["monthly_cost_rs"].round(0)
            if "share_pct" in display_df.columns:
                display_df["share_pct"] = display_df["share_pct"].round(1)
            _render_dataframe(display_df)
        else:
            st.write("No appliances entered yet.")


def render_waste_tab(waste_items: list[dict[str, Any]], actual_bill_rs: float) -> None:
    """Page 3: Ranked cards in ₹/month for detected electricity waste."""
    st.subheader("3. Waste Found")

    total_waste_rs = sum(float(w.get("monthly_savings_rs", 0.0) or 0.0) for w in waste_items)
    total_waste_kwh = sum(float(w.get("waste_kwh_month", 0.0) or 0.0) for w in waste_items)
    bill_share = (total_waste_rs / actual_bill_rs * 100.0) if actual_bill_rs > 0 else 0.0

    k1, k2, k3 = st.columns(3)
    k1.metric("Total Recoverable Waste", f"{charts.format_inr(total_waste_rs)}/mo")
    k2.metric("Annual Savings Opportunity", f"{charts.format_inr(total_waste_rs * 12)}/yr")
    k3.metric("Share of Monthly Bill", f"{bill_share:.1f}%", f"{total_waste_kwh:.0f} kWh/mo")

    _render_chart(charts.waste_ranking_chart(waste_items), key="chart_waste_rank")

    if not waste_items:
        st.success("No major electricity waste flags detected for the current appliance list.")
        return

    st.markdown("#### Ranked Waste Breakdown")
    for idx, item in enumerate(waste_items, start=1):
        sev = str(item.get("severity", "Medium"))
        sev_lower = sev.lower()
        card_cls = f"ww-card ww-card-{sev_lower if sev_lower in ('high', 'medium', 'low') else 'medium'}"
        badge_cls = f"ww-badge ww-badge-{sev_lower if sev_lower in ('high', 'medium', 'low') else 'medium'}"
        sav_mo = float(item.get("monthly_savings_rs", 0.0) or 0.0)
        sav_yr = float(item.get("annual_savings_rs", sav_mo * 12.0) or 0.0)
        upfront = float(item.get("upfront_cost_rs", 0.0) or 0.0)
        pb = float(item.get("payback_months", 0.0) or 0.0)
        pb_text = "Immediate (₹0 cost)" if upfront <= 0 else f"Cost {charts.format_inr(upfront)} · Payback {pb:.1f} mo"

        st.markdown(
            f"""
            <div class="{card_cls}">
                <div>
                    <span class="{badge_cls}">#{idx} · {sev}</span>
                    <span class="ww-badge ww-badge-teal">{item.get("category", "Waste")}</span>
                </div>
                <div style="font-size:1.03rem;font-weight:700;margin:0.3rem 0 0.2rem 0;">
                    {item.get("title", "Electricity waste")}
                </div>
                <div style="font-size:1.1rem;font-weight:700;color:#0F766E;">
                    Save {charts.format_inr(sav_mo)}/month <span style="font-size:0.86rem;font-weight:500;color:#64748B;">({charts.format_inr(sav_yr)}/yr · {pb_text})</span>
                </div>
                <div style="font-size:0.9rem;margin-top:0.35rem;">
                    <b>Fix:</b> {item.get("fix_action", item.get("explanation", ""))}
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        formula = str(item.get("formula", "")).strip()
        if formula:
            with st.expander(f"Formula for #{idx} ({charts.format_inr(sav_mo)}/mo)"):
                st.code(formula, language="text")


def render_schedule_tab(
    baseline_df: pd.DataFrame,
    tariff: dict[str, Any],
    operating_days: int,
    constants: dict[str, float],
    warnings_list: list[str],
) -> dict[str, Any]:
    """Page 4: Interactive schedule what-if sliders & before/after bar chart."""
    st.subheader("4. Schedule What-If Simulator")
    st.caption("Test changing shop hours, cutting closed-hours waste, and shifting heavy work off peak tariff.")

    if baseline_df.empty:
        st.info("Add appliances in Setup to simulate schedule changes.")
        return {}

    s1, s2 = st.columns(2)
    with s1:
        cut_after_pct = st.slider(
            "Cut after-hours waste (lights, signage, fans, AC left on after closing)",
            min_value=0,
            max_value=100,
            value=90,
            step=10,
            format="%d%%",
            key="sched_cut_after_pct",
        )
        ac_delta_hrs = st.slider(
            "Adjust Cooling / AC daily hours",
            min_value=-4.0,
            max_value=2.0,
            value=-1.0,
            step=0.5,
            format="%+.1f h/day",
            key="sched_ac_delta_hrs",
        )
    with s2:
        shift_peak_pct = st.slider(
            "Shift heavy motor/batch loads out of Peak ToD hours",
            min_value=0,
            max_value=100,
            value=80 if tariff.get("type") == "Time-of-Day (ToD)" else 0,
            step=10,
            format="%d%%",
            key="sched_shift_peak_pct",
            disabled=(tariff.get("type") != "Time-of-Day (ToD)"),
            help="Active when Time-of-Day tariff is selected in Setup.",
        )
        if "sched_days" not in st.session_state:
            st.session_state["sched_days"] = max(1, min(31, int(operating_days)))
        else:
            st.session_state["sched_days"] = max(1, min(31, int(st.session_state["sched_days"])))
        new_days = st.slider(
            "Operating days per month",
            min_value=1,
            max_value=31,
            step=1,
            key="sched_days",
        )

    # Build proposed schedule DataFrame cleanly without mutating baseline_df
    proposed_df = baseline_df.copy()

    # 1. Cut after-hours for non-refrigeration appliances
    non_ref = proposed_df["category"] != "Refrigeration"
    after_cut = proposed_df.loc[non_ref, "after_hours"] * (cut_after_pct / 100.0)
    proposed_df.loc[non_ref, "after_hours"] = (proposed_df.loc[non_ref, "after_hours"] - after_cut).clip(lower=0.0)
    proposed_df.loc[non_ref, "hours_per_day"] = (proposed_df.loc[non_ref, "hours_per_day"] - after_cut).clip(lower=0.0)

    # 2. Adjust AC hours
    ac_mask = proposed_df["category"] == "Cooling & AC"
    if ac_mask.any() and ac_delta_hrs != 0.0:
        proposed_df.loc[ac_mask, "hours_per_day"] = (proposed_df.loc[ac_mask, "hours_per_day"] + ac_delta_hrs).clip(0.0, 24.0)
        if ac_delta_hrs < 0:
            proposed_df.loc[ac_mask, "peak_hours"] = (proposed_df.loc[ac_mask, "peak_hours"] + ac_delta_hrs * 0.5).clip(lower=0.0)

    # 3. Shift heavy motors/appliances out of peak hours (same total hours, lower peak hours)
    if shift_peak_pct > 0:
        shift_mask = proposed_df["category"].isin(["Motors & Appliances", "Other"])
        proposed_df.loc[shift_mask, "peak_hours"] = (
            proposed_df.loc[shift_mask, "peak_hours"] * (1.0 - shift_peak_pct / 100.0)
        ).clip(lower=0.0)

    # Keep peak/after consistent with hours_per_day
    proposed_df["peak_hours"] = proposed_df[["peak_hours", "hours_per_day"]].min(axis=1)
    proposed_df["after_hours"] = proposed_df[["after_hours", "hours_per_day"]].min(axis=1)

    # Also compute baseline at baseline operating_days, proposed at simulated new_days
    engine_base = _to_engine_df(baseline_df)
    engine_prop = _to_engine_df(proposed_df)
    engine_tariff = _to_engine_tariff(tariff)

    if new_days != operating_days and _EXT_COMPARE_SCHEDULE is not None and _EXT_ESTIMATE_CONSUMPTION is not None and _EXT_MONTHLY_COST is not None:
        base_est_raw = _normalize_estimate_result(
            _call_compat(_EXT_ESTIMATE_CONSUMPTION, mock_estimate_consumption, {"df": engine_base, "days_per_month": operating_days}, (baseline_df, operating_days, constants), warnings_list, "calc.consumption.estimate_consumption")[0],
            baseline_df,
            operating_days,
        )
        prop_est_raw = _normalize_estimate_result(
            _call_compat(_EXT_ESTIMATE_CONSUMPTION, mock_estimate_consumption, {"df": engine_prop, "days_per_month": new_days}, (proposed_df, new_days, constants), warnings_list, "calc.consumption.estimate_consumption")[0],
            proposed_df,
            new_days,
        )
        base_cost_raw = _normalize_cost_result(
            _call_compat(_EXT_MONTHLY_COST, mock_monthly_cost, {"df": base_est_raw["df"], "tariff": engine_tariff, "days_per_month": operating_days}, (base_est_raw["df"], tariff, constants), warnings_list, "calc.consumption.monthly_cost")[0],
            base_est_raw["df"],
            tariff,
            constants,
            baseline_df,
            operating_days,
        )
        prop_cost_raw = _normalize_cost_result(
            _call_compat(_EXT_MONTHLY_COST, mock_monthly_cost, {"df": prop_est_raw["df"], "tariff": engine_tariff, "days_per_month": new_days}, (prop_est_raw["df"], tariff, constants), warnings_list, "calc.consumption.monthly_cost")[0],
            prop_est_raw["df"],
            tariff,
            constants,
            proposed_df,
            new_days,
        )
        b_df = base_cost_raw["df"]
        p_df = prop_cost_raw["df"]
        before_kwh = float(b_df["monthly_kwh"].sum())
        after_kwh = float(p_df["monthly_kwh"].sum())
        before_rs = float(base_cost_raw["total_cost_rs"])
        after_rs = float(prop_cost_raw["total_cost_rs"])
        sav_rs = before_rs - after_rs
        comp = {
            "before_kwh": before_kwh,
            "after_kwh": after_kwh,
            "delta_kwh": before_kwh - after_kwh,
            "before_cost_rs": before_rs,
            "after_cost_rs": after_rs,
            "monthly_savings_rs": sav_rs,
            "annual_savings_rs": sav_rs * 12.0,
            "savings_pct": (sav_rs / before_rs * 100.0) if before_rs > 0 else 0.0,
            "breakdown": pd.DataFrame(
                {
                    "name": b_df["name"],
                    "category": b_df["category"],
                    "before_kwh": b_df["monthly_kwh"],
                    "after_kwh": p_df["monthly_kwh"],
                    "before_rs": b_df["monthly_cost_rs"],
                    "after_rs": p_df["monthly_cost_rs"],
                    "savings_rs": b_df["monthly_cost_rs"] - p_df["monthly_cost_rs"],
                }
            ),
        }
    else:
        comp_raw, _ = _call_compat(
            _EXT_COMPARE_SCHEDULE,
            mock_compare_schedule,
            {
                "before_df": engine_base,
                "after_df": engine_prop,
                "baseline_df": baseline_df,
                "proposed_df": proposed_df,
                "appliances_df": baseline_df,
                "scenario_df": proposed_df,
                "tariff": engine_tariff if _EXT_COMPARE_SCHEDULE is not None else tariff,
                "days_per_month": new_days,
                "operating_days": new_days,
                "days": new_days,
                "constants": constants,
            },
            (baseline_df, proposed_df, tariff, new_days, constants),
            warnings_list,
            "calc.schedule.compare_schedule",
        )
        comp = _normalize_schedule_result(comp_raw, mock_compare_schedule, (baseline_df, proposed_df, tariff, new_days, constants))

        # Ensure day-count difference against Setup operating_days is reflected accurately when days changed in mock mode
        if new_days != operating_days and _EXT_COMPARE_SCHEDULE is None:
            base_only = mock_monthly_cost(mock_estimate_consumption(baseline_df, operating_days, constants), tariff, constants)
            prop_only = mock_monthly_cost(mock_estimate_consumption(proposed_df, new_days, constants), tariff, constants)
            b_df = base_only["df"]
            p_df = prop_only["df"]
            comp["before_kwh"] = float(b_df["monthly_kwh"].sum())
            comp["after_kwh"] = float(p_df["monthly_kwh"].sum())
            comp["delta_kwh"] = comp["before_kwh"] - comp["after_kwh"]
            comp["before_cost_rs"] = float(base_only["total_cost_rs"])
            comp["after_cost_rs"] = float(prop_only["total_cost_rs"])
            comp["monthly_savings_rs"] = comp["before_cost_rs"] - comp["after_cost_rs"]
            comp["annual_savings_rs"] = comp["monthly_savings_rs"] * 12.0
            comp["savings_pct"] = (comp["monthly_savings_rs"] / comp["before_cost_rs"] * 100.0) if comp["before_cost_rs"] > 0 else 0.0
            comp["breakdown"] = pd.DataFrame(
                {
                    "name": b_df["name"],
                    "category": b_df["category"],
                    "before_kwh": b_df["monthly_kwh"],
                    "after_kwh": p_df["monthly_kwh"],
                    "before_rs": b_df["monthly_cost_rs"],
                    "after_rs": p_df["monthly_cost_rs"],
                    "savings_rs": b_df["monthly_cost_rs"] - p_df["monthly_cost_rs"],
                }
            )

    m1, m2, m3 = st.columns(3)
    m1.metric("Before (Est. Bill)", charts.format_inr(comp.get("before_cost_rs", 0)), f"{comp.get('before_kwh', 0):.0f} kWh")
    m2.metric("After (New Schedule)", charts.format_inr(comp.get("after_cost_rs", 0)), f"{comp.get('after_kwh', 0):.0f} kWh")
    m3.metric(
        "Schedule Savings",
        f"{charts.format_inr(comp.get('monthly_savings_rs', 0))}/mo",
        f"{comp.get('savings_pct', 0):.1f}% cut",
    )

    chart_metric = st.radio("Chart units", ["₹ / month", "kWh / month"], horizontal=True, key="sched_metric")
    breakdown = comp.get("breakdown", pd.DataFrame())
    _render_chart(
        charts.schedule_before_after_chart(
            breakdown,
            metric="cost" if chart_metric.startswith("₹") else "kwh",
        ),
        key="chart_schedule_compare",
    )

    with st.expander("See appliance-level schedule impact & formula"):
        if isinstance(breakdown, pd.DataFrame) and not breakdown.empty:
            disp = breakdown.copy()
            for col in ("before_kwh", "after_kwh", "before_rs", "after_rs", "savings_rs"):
                if col in disp.columns:
                    disp[col] = disp[col].round(1 if "kwh" in col else 0)
            _render_dataframe(disp)
        st.code(
            f"Before: {comp.get('before_kwh', 0):.1f} kWh → {charts.format_inr(comp.get('before_cost_rs', 0))}/mo\n"
            f"After:  {comp.get('after_kwh', 0):.1f} kWh → {charts.format_inr(comp.get('after_cost_rs', 0))}/mo\n"
            f"Net Savings = {charts.format_inr(comp.get('monthly_savings_rs', 0))}/mo ({charts.format_inr(comp.get('annual_savings_rs', 0))}/yr)",
            language="text",
        )

    return comp


def render_solar_tab(
    consumption_df: pd.DataFrame,
    tariff: dict[str, Any],
    city: str,
    roof_area_sqft: float,
    actual_bill_rs: float,
    actual_kwh: float,
    constants: dict[str, float],
    warnings_list: list[str],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Page 5: Solar & battery three-case comparison + 15-year payback curve."""
    st.subheader("5. Solar & Battery Advisor")
    roof_sqm = float(roof_area_sqft) * 0.092903
    usable_sqm = max(0.0, roof_sqm * float(constants["roof_usable_factor"]))
    lat, lon = CITY_COORDS.get(city, (12.9716, 77.5946))
    fallback_city_yield = float(CITY_SOLAR_YIELD_KWH_PER_KWP_DAY.get(city, 4.6))

    if _EXT_GET_SOLAR_YIELD is not None and "lat" in inspect.signature(_EXT_GET_SOLAR_YIELD).parameters:
        solar_yield, _ = _call_compat(
            _EXT_GET_SOLAR_YIELD,
            mock_get_solar_yield,
            {
                "lat": lat,
                "lon": lon,
                "fallback_yield_kwh_per_kwp_day": fallback_city_yield,
                "timeout_s": 3.0,
            },
            (city, roof_sqm, constants),
            warnings_list,
            "calc.solar.get_solar_yield",
        )
    else:
        solar_yield, _ = _call_compat(
            _EXT_GET_SOLAR_YIELD,
            mock_get_solar_yield,
            {"city": city, "roof_area_sqm": roof_sqm, "constants": constants},
            (city, roof_sqm, constants),
            warnings_list,
            "calc.solar.get_solar_yield",
        )

    if not isinstance(solar_yield, dict):
        solar_yield = mock_get_solar_yield(city, roof_sqm, constants)

    yield_day = float(solar_yield.get("yield_kwh_per_kwp_day", fallback_city_yield))
    est_kwh = float(consumption_df["monthly_kwh"].sum()) if not consumption_df.empty and "monthly_kwh" in consumption_df.columns else 0.0
    baseline_kwh = float(actual_kwh) if actual_kwh > 0 else est_kwh

    if _EXT_SIZE_SYSTEM is not None:
        sizing, _ = _call_compat(
            _EXT_SIZE_SYSTEM,
            lambda m, r: {"roof_cap_kwp": round(r / constants["roof_sqm_per_kwp"], 1)},
            {
                "monthly_kwh": baseline_kwh,
                "roof_area_m2": usable_sqm,
                "area_per_kw_m2": float(constants["roof_sqm_per_kwp"]),
                "daily_yield_kwh_per_kwp": yield_day,
                "days_per_month": float(constants["days_per_month"]),
            },
            (baseline_kwh, usable_sqm),
            warnings_list,
            "calc.solar.size_system",
        )
        max_kwp = float((sizing or {}).get("roof_cap_kwp", round(usable_sqm / constants["roof_sqm_per_kwp"], 1)))
    else:
        max_kwp = float(solar_yield.get("max_kwp", round(usable_sqm / constants["roof_sqm_per_kwp"], 1)))

    solar_yield = {
        **solar_yield,
        "city": city,
        "roof_area_sqm": roof_sqm,
        "usable_roof_sqm": usable_sqm,
        "max_kwp": max_kwp,
    }

    y1, y2, y3 = st.columns(3)
    y1.metric(f"{city} Solar Yield", f"{yield_day:.2f} kWh/kWp/d")
    y2.metric("Usable Roof Area", f"{usable_sqm:.1f} m²")
    y3.metric("Max Roof Capacity", f"{max_kwp:.1f} kWp")

    if roof_area_sqft <= 0:
        st.warning("Roof area is 0 sq.ft — previewing a 1.0 kWp reference system. Enter roof sq.ft in Setup for exact roof sizing.")

    # Optional size overrides so shopkeeper can test smaller/larger systems
    slider_max_kwp = max(1.0, max_kwp)
    default_kwp = (
        max(1.0, min(max_kwp, round((max(baseline_kwh, 300.0) * 0.85 / (yield_day * constants["days_per_month"])) * 2.0) / 2.0))
        if max_kwp >= 1.0
        else 1.0
    )
    st.session_state["solar_kwp_slider"] = max(
        0.5, min(slider_max_kwp, float(st.session_state.get("solar_kwp_slider", default_kwp)))
    )

    sc1, sc2 = st.columns(2)
    with sc1:
        custom_kwp = st.slider(
            "Solar System Size (kWp)",
            min_value=0.5,
            max_value=slider_max_kwp,
            step=0.5,
            key="solar_kwp_slider",
        )
    with sc2:
        default_batt = min(20.0, max(2.0, round(custom_kwp * 2.0 * 2.0) / 2.0))
        st.session_state["solar_batt_slider"] = max(
            1.0, min(20.0, float(st.session_state.get("solar_batt_slider", default_batt)))
        )
        custom_batt = st.slider(
            "Battery Size for Case 3 (kWh)",
            min_value=1.0,
            max_value=20.0,
            step=0.5,
            key="solar_batt_slider",
        )

    normal_eff, peak_eff, _ = _effective_rates(tariff)
    blended_rate = (normal_eff * 0.7 + peak_eff * 0.3) if tariff.get("type") == "Time-of-Day (ToD)" else normal_eff
    eff_tariff_rs = (actual_bill_rs / actual_kwh) if (actual_bill_rs > 0 and actual_kwh > 0) else blended_rate

    fallback_eval_args = (
        consumption_df,
        tariff,
        solar_yield,
        roof_sqm,
        constants,
        custom_kwp,
        custom_batt,
        actual_bill_rs,
        actual_kwh,
    )
    if _EXT_EVALUATE_SOLAR is not None and "monthly_kwh" in inspect.signature(_EXT_EVALUATE_SOLAR).parameters:
        solar_eval_raw, _ = _call_compat(
            _EXT_EVALUATE_SOLAR,
            mock_evaluate_solar,
            {
                "monthly_kwh": baseline_kwh,
                "tariff": eff_tariff_rs,
                "solar_yield": yield_day,
                "cost_per_kw": float(constants["solar_cost_per_kwp_rs"]),
                "battery_kwh": custom_batt,
                "battery_cost_per_kwh": float(constants["battery_cost_per_kwh_rs"]),
                "system_kwp": custom_kwp,
                "roof_area_m2": usable_sqm,
                "area_per_kw_m2": float(constants["roof_sqm_per_kwp"]),
                "degradation_rate": float(constants["solar_degradation_pct"]) / 100.0,
                "co2_factor_kg_per_kwh": float(constants["grid_co2_kg_per_kwh"]),
                "lifetime_years": 15,
                "battery_efficiency": float(constants["battery_roundtrip_eff"]),
                "export_tariff_inr_per_kwh": eff_tariff_rs * float(constants["net_metering_credit_ratio"]),
                "tariff_escalation_rate": float(constants["tariff_escalation_pct"]) / 100.0,
                "annual_om_cost_pct": float(constants["solar_om_pct"]) / 100.0,
            },
            fallback_eval_args,
            warnings_list,
            "calc.solar.evaluate_solar",
        )
    else:
        solar_eval_raw, _ = _call_compat(
            _EXT_EVALUATE_SOLAR,
            mock_evaluate_solar,
            {
                "consumption_df": consumption_df,
                "appliances_df": consumption_df,
                "tariff": tariff,
                "solar_yield": solar_yield,
                "roof_area_sqm": roof_sqm,
                "constants": constants,
                "system_kwp": custom_kwp,
                "battery_kwh": custom_batt,
                "actual_bill_rs": actual_bill_rs,
                "actual_kwh": actual_kwh,
            },
            fallback_eval_args,
            warnings_list,
            "calc.solar.evaluate_solar",
        )

    solar_eval = _normalize_solar_eval(
        solar_eval_raw,
        fallback_eval_args,
        yield_day=yield_day,
        days_per_month=float(constants["days_per_month"]),
    )
    cases_df = solar_eval.get("cases", pd.DataFrame())

    # Three-case summary cards (mobile-friendly)
    if isinstance(cases_df, pd.DataFrame) and not cases_df.empty:
        num_cols = min(3, len(cases_df))
        cols = st.columns(num_cols)
        for idx, (_, row) in enumerate(cases_df.iterrows()):
            with cols[idx % num_cols]:
                pb_yrs = float(row.get("payback_years", 0.0) or 0.0)
                capex = float(row.get("capex_rs", 0.0) or 0.0)
                sav = float(row.get("monthly_savings_rs", 0.0) or 0.0)
                new_bill = float(row.get("new_monthly_bill_rs", 0.0) or 0.0)
                pb_disp = "—" if capex <= 0 else (">15 yrs" if pb_yrs <= 0 else f"{pb_yrs:.1f} yrs ({pb_yrs * 12:.0f} mo)")
                st.markdown(
                    f"""
                    <div class="ww-card">
                        <div style="font-weight:700;font-size:0.98rem;">{row.get("case_name", "Case")}</div>
                        <div style="font-size:0.84rem;color:#64748B;">
                            {float(row.get("system_kwp", 0.0)):.1f} kWp solar · {float(row.get("battery_kwh", 0.0)):.1f} kWh batt
                        </div>
                        <div style="margin-top:0.4rem;"><b>New Bill:</b> {charts.format_inr(new_bill)}/mo</div>
                        <div style="color:#0F766E;"><b>Saves:</b> {charts.format_inr(sav)}/mo</div>
                        <div><b>Cost:</b> {charts.format_inr(capex)}</div>
                        <div><b>Payback:</b> {pb_disp}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

    _render_chart(charts.solar_three_case_chart(cases_df), key="chart_solar_3case")

    if _EXT_PAYBACK_CURVE is not None and "evaluation" in inspect.signature(_EXT_PAYBACK_CURVE).parameters and "raw_evaluation" in solar_eval:
        curve_raw, _ = _call_compat(
            _EXT_PAYBACK_CURVE,
            mock_payback_curve,
            {"evaluation": solar_eval["raw_evaluation"], "years": 15},
            (solar_eval, 15, constants),
            warnings_list,
            "calc.solar.payback_curve",
        )
    else:
        curve_raw, _ = _call_compat(
            _EXT_PAYBACK_CURVE,
            mock_payback_curve,
            {"solar_eval": solar_eval, "years": 15, "constants": constants},
            (solar_eval, 15, constants),
            warnings_list,
            "calc.solar.payback_curve",
        )

    curve_df, curve_formula = _normalize_payback_curve(curve_raw, solar_eval, constants)
    _render_chart(charts.solar_payback_curve_chart(curve_df), key="chart_solar_payback")

    with st.expander("Detailed 3-case comparison table & solar math"):
        if isinstance(cases_df, pd.DataFrame) and not cases_df.empty:
            disp_cols = [
                c
                for c in (
                    "case_name",
                    "system_kwp",
                    "battery_kwh",
                    "capex_rs",
                    "monthly_gen_kwh",
                    "new_monthly_bill_rs",
                    "monthly_savings_rs",
                    "payback_months",
                    "co2_saved_kg_yr",
                )
                if c in cases_df.columns
            ]
            disp = cases_df[disp_cols].copy()
            for col in disp_cols:
                if col != "case_name":
                    disp[col] = pd.to_numeric(disp[col], errors="coerce").round(1 if col in ("system_kwp", "battery_kwh", "payback_months") else 0)
            _render_dataframe(disp)
        so = solar_eval.get("solar_only", {})
        formula_lines = [
            f"Yield Source: {solar_yield.get('formula', f'{city} = {yield_day:.2f} kWh/kWp/day')}",
            f"Monthly Generation = {custom_kwp:.1f} kWp × {yield_day:.2f} kWh/kWp/day × {int(constants['days_per_month'])} days = {so.get('monthly_gen_kwh', 0.0):.0f} kWh",
        ]
        if solar_eval.get("formula"):
            formula_lines.append(str(solar_eval["formula"]))
        if curve_formula:
            formula_lines.append(curve_formula)
        st.code("\n".join(formula_lines), language="text")

    return solar_yield, solar_eval


def render_action_plan_tab(explain_result: dict[str, Any]) -> None:
    """Page 6: Top 3-5 prioritized actions formatted as 'Do X, save ₹Y/month, payback Z months'."""
    st.subheader("6. Your Prioritized Action Plan")
    summary = str(explain_result.get("summary", ""))
    actions: list[dict[str, Any]] = list(explain_result.get("actions") or [])

    if summary:
        st.success(summary)

    _render_chart(charts.action_impact_chart(actions), key="chart_action_impact")

    if not actions:
        st.info("No prioritized actions generated yet.")
        return

    whatsapp_lines = ["*WattWise Action Plan for Your Shop*"]
    for act in actions:
        rank = int(act.get("rank", 1))
        sav_mo = float(act.get("monthly_savings_rs", 0.0) or 0.0)
        sav_yr = float(act.get("annual_savings_rs", sav_mo * 12.0) or 0.0)
        upfront = float(act.get("upfront_cost_rs", 0.0) or 0.0)
        pb = float(act.get("payback_months", 0.0) or 0.0)
        pb_str = "0 months (Free / Immediate)" if pb <= 0.05 else f"{pb:.1f} months"
        action_text = str(act.get("action", act.get("headline", "Action"))).strip()
        for prefix in ("Do: ", "Do "):
            if action_text.startswith(prefix):
                action_text = action_text[len(prefix):].strip()
        headline = f"Do {action_text}, save {charts.format_inr(sav_mo)}/month, payback {pb_str}"

        whatsapp_lines.append(f"{rank}. {headline}")

        st.markdown(
            f"""
            <div class="ww-card">
                <div>
                    <span class="ww-badge ww-badge-teal">Priority #{rank}</span>
                    <span class="ww-badge ww-badge-low">{act.get("category", "Action")}</span>
                </div>
                <div style="font-size:1.02rem;font-weight:700;margin:0.35rem 0;">
                    {headline}
                </div>
                <div style="font-size:0.89rem;color:#475569;">
                    {act.get("why", "")}
                </div>
                <div style="font-size:0.86rem;margin-top:0.3rem;">
                    <b>Annual impact:</b> {charts.format_inr(sav_yr)}/yr · <b>Upfront investment:</b> {charts.format_inr(upfront)}
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        formula = str(act.get("formula", "")).strip()
        if formula:
            with st.expander(f"Transparent formula for Priority #{rank}"):
                st.code(formula, language="text")

    with st.expander("Copy / share summary checklist"):
        st.code("\n".join(whatsapp_lines), language="text")


def render_assumptions_tab(
    constants: dict[str, float],
    tariff: dict[str, Any],
    cal_result: dict[str, Any],
    solar_yield: dict[str, Any],
    warnings_list: list[str],
) -> None:
    """Page 7: Transparent formulas & editable constants + live module connection status."""
    st.subheader("7. Assumptions & Transparent Formulas")
    st.caption("No black-box AI. Every rupee saved is computed from these explicit formulas and editable constants.")

    st.markdown("#### Exact Formulas Used")
    st.code(
        "1) Appliance Energy (kWh/month):\n"
        "   daily_kwh   = (watts × qty × hours_per_day × duty_cycle) / 1000\n"
        "   monthly_kwh = daily_kwh × days_per_month\n"
        "   (Refrigeration uses refrigeration_duty_cycle; other loads use 1.0)\n\n"
        "2) Bill Calibration & Gap:\n"
        "   gap_kwh = actual_bill_kwh − Σ appliance_monthly_kwh\n"
        "   gap_pct = (gap_kwh / actual_bill_kwh) × 100\n\n"
        "3) Monthly Bill Cost (₹/month):\n"
        "   Flat: total = (Σ monthly_kwh × flat_rate) × (1 + duty%) + fixed_charge\n"
        "   ToD:  total = (offpeak_kwh × normal_rate + peak_kwh × peak_rate) × (1 + duty%) + fixed_charge\n\n"
        "4) Waste & Schedule Savings:\n"
        "   After-hours waste = after_hours_kwh × normal_rate × (1 + duty%)\n"
        "   Peak shift saving = shifted_peak_kwh × (peak_rate − normal_rate) × (1 + duty%)\n"
        "   Payback (months)  = upfront_cost_rs / monthly_savings_rs\n\n"
        "5) Solar Sizing & 15-Year Payback:\n"
        "   max_kwp           = (roof_area_sqm × roof_usable_factor) / roof_sqm_per_kwp\n"
        "   monthly_gen_kwh   = system_kwp × city_yield_kwh_per_kwp_day × days_per_month\n"
        "   Year t cashflow   = yr1_savings × (1 + escalation)^(t-1) × (1 − degradation)^(t-1) − capex × O&M%",
        language="text",
    )

    st.markdown(
        f"**Current Shop Snapshot:** Estimated `{cal_result.get('estimated_kwh', 0.0):.1f} kWh` vs "
        f"Billed `{cal_result.get('actual_kwh', 0.0):.1f} kWh` · "
        f"Tariff `{tariff.get('type')}` · "
        f"Solar Yield `{solar_yield.get('yield_kwh_per_kwp_day', 4.6):.2f} kWh/kWp/day`"
    )

    st.markdown("---")
    hdr, rst = st.columns([3, 1])
    with hdr:
        st.markdown("#### Editable Engineering & Financial Constants")
    with rst:
        st.button("Reset defaults", on_click=_reset_constants, **_stretch_kwargs(st.button))

    c1, c2 = st.columns(2)
    with c1:
        st.number_input("Days per month", min_value=20.0, max_value=31.0, step=1.0, key="const_days_per_month")
        st.number_input("Refrigeration compressor duty cycle (0–1)", min_value=0.3, max_value=1.0, step=0.05, key="const_refrigeration_duty_cycle")
        st.number_input("AC 24°C + filter cleaning savings (%)", min_value=5.0, max_value=35.0, step=1.0, key="const_ac_setpoint_savings_pct")
        st.number_input("BLDC ceiling fan wattage (W)", min_value=20.0, max_value=45.0, step=1.0, key="const_bldc_fan_watts")
        st.number_input("BLDC fan replacement cost (₹/fan)", min_value=1500.0, max_value=8000.0, step=100.0, key="const_bldc_fan_cost_rs")
        st.number_input("LED tube wattage (W)", min_value=10.0, max_value=24.0, step=1.0, key="const_led_tube_watts")
        st.number_input("LED tube cost (₹/tube)", min_value=100.0, max_value=1000.0, step=25.0, key="const_led_tube_cost_rs")
        st.number_input("Closing timer switch cost (₹)", min_value=0.0, max_value=3000.0, step=50.0, key="const_timer_switch_cost_rs")

    with c2:
        st.number_input("Usable roof fraction (0–1)", min_value=0.3, max_value=1.0, step=0.05, key="const_roof_usable_factor")
        st.number_input("Roof area required per kWp (m²)", min_value=6.0, max_value=15.0, step=0.5, key="const_roof_sqm_per_kwp")
        st.number_input("Solar capex (₹ per kWp)", min_value=35000.0, max_value=95000.0, step=1000.0, key="const_solar_cost_per_kwp_rs")
        st.number_input("LFP battery capex (₹ per kWh)", min_value=8000.0, max_value=35000.0, step=500.0, key="const_battery_cost_per_kwh_rs")
        st.number_input("Net-metering export credit ratio (0–1)", min_value=0.2, max_value=1.0, step=0.05, key="const_net_metering_credit_ratio")
        st.number_input("Annual grid tariff escalation (%)", min_value=0.0, max_value=15.0, step=0.5, key="const_tariff_escalation_pct")
        st.number_input("Annual solar degradation (%)", min_value=0.0, max_value=2.0, step=0.1, key="const_solar_degradation_pct")
        st.number_input("Annual solar O&M (% of capex)", min_value=0.0, max_value=5.0, step=0.25, key="const_solar_om_pct")

    st.markdown("---")
    st.markdown("#### Backend Module Integration Status")
    status_rows = [
        {"Module": name, "Mode": "Live team module" if ready else "Built-in mock fallback"}
        for name, ready in MODULE_STATUS.items()
    ]
    _render_dataframe(pd.DataFrame(status_rows))
    if warnings_list:
        for warn in warnings_list:
            st.warning(warn)


# ---------------------------------------------------------------------------
# Main application entrypoint
# ---------------------------------------------------------------------------

def main() -> None:
    st.set_page_config(
        page_title="WattWise — Cut Shop Electricity Bills",
        page_icon="⚡",
        layout="centered",
        initial_sidebar_state="collapsed",
    )
    init_session_state()
    inject_mobile_css()

    st.markdown(
        """
        <div class="ww-hero">
            <h1>⚡ WattWise — Shop Electricity Saver</h1>
            <p>Transparent bill breakdown, waste detection, schedule tweaks &amp; solar sizing for small shops in India (₹).</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    tabs = st.tabs(
        [
            "1. Setup",
            "2. Money Flow",
            "3. Waste Found",
            "4. Schedule",
            "5. Solar & Battery",
            "6. Action Plan",
            "7. Formulas",
        ]
    )

    # Render Setup tab first so live edits in st.data_editor feed tabs 2..7 on the exact same rerun
    with tabs[0]:
        appliances_df = render_setup_tab()

    constants = get_constants_from_state()
    tariff = get_tariff_from_state()
    operating_days = int(st.session_state.get("operating_days", constants["days_per_month"]))
    actual_bill_rs = float(st.session_state.get("bill_rs", 0.0))
    actual_kwh = float(st.session_state.get("bill_kwh", 0.0))
    city = str(st.session_state.get("city", "Bengaluru"))
    roof_area_sqft = float(st.session_state.get("roof_area_sqft", 300.0))
    operating_hours = {
        "open_hour": int(st.session_state.get("open_hour", 7)),
        "close_hour": int(st.session_state.get("close_hour", 22)),
        "operating_days": operating_days,
    }

    warnings_list: list[str] = []
    engine_df = _to_engine_df(appliances_df)
    engine_tariff = _to_engine_tariff(tariff)
    open_hr = int(st.session_state.get("open_hour", 7))
    close_hr = int(st.session_state.get("close_hour", 22))
    shop_open_hrs = float((close_hr - open_hr) if close_hr >= open_hr else (24 - open_hr + close_hr))

    # Pipeline: estimate_consumption -> calibrate -> monthly_cost -> detect_waste
    est_raw, _ = _call_compat(
        _EXT_ESTIMATE_CONSUMPTION,
        mock_estimate_consumption,
        {
            "df": engine_df,
            "appliances_df": appliances_df,
            "days_per_month": operating_days,
            "operating_days": operating_days,
            "days": operating_days,
            "constants": constants,
        },
        (appliances_df, operating_days, constants),
        warnings_list,
        "calc.consumption.estimate_consumption",
    )
    est_res = _normalize_estimate_result(est_raw, appliances_df, operating_days)
    est_df = est_res["df"]
    raw_est_kwh = float(est_df["monthly_kwh"].sum()) if "monthly_kwh" in est_df.columns and not est_df.empty else 0.0

    if raw_est_kwh <= 0.0 and actual_kwh > 0.0:
        cal_result = mock_calibrate(est_df, actual_kwh, actual_bill_rs)
    else:
        cal_raw, _ = _call_compat(
            _EXT_CALIBRATE,
            mock_calibrate,
            {
                "df": est_df,
                "consumption_df": est_df,
                "estimated_df": est_df,
                "actual_kwh": actual_kwh,
                "bill_kwh": actual_kwh,
                "days_per_month": operating_days,
                "actual_bill_rs": actual_bill_rs,
            },
            (est_df, actual_kwh, actual_bill_rs),
            warnings_list,
            "calc.consumption.calibrate",
        )
        cal_result = _normalize_calibrate_result(cal_raw, est_df, actual_kwh, actual_bill_rs, appliances_df, operating_days)

    cost_raw, _ = _call_compat(
        _EXT_MONTHLY_COST,
        mock_monthly_cost,
        {
            "df": cal_result["df"],
            "consumption_df": cal_result["df"],
            "tariff": engine_tariff if _EXT_MONTHLY_COST is not None else tariff,
            "days_per_month": operating_days,
            "constants": constants,
        },
        (cal_result["df"], tariff, constants),
        warnings_list,
        "calc.consumption.monthly_cost",
    )
    cost_result = _normalize_cost_result(cost_raw, cal_result["df"], tariff, constants, appliances_df, operating_days)

    waste_raw, _ = _call_compat(
        _EXT_DETECT_WASTE,
        mock_detect_waste,
        {
            "df": cost_result["df"],
            "consumption_df": cost_result["df"],
            "appliances_df": cost_result["df"],
            "tariff": engine_tariff if _EXT_DETECT_WASTE is not None else tariff,
            "days_per_month": operating_days,
            "operating_hours": shop_open_hrs if _EXT_DETECT_WASTE is not None else operating_hours,
            "constants": constants,
        },
        (cost_result["df"], tariff, operating_hours, constants),
        warnings_list,
        "calc.waste.detect_waste",
    )
    waste_items = _normalize_waste_result(waste_raw)

    with tabs[1]:
        render_money_tab(cost_result=cost_result, cal_result=cal_result, actual_bill_rs=actual_bill_rs)

    with tabs[2]:
        render_waste_tab(waste_items=waste_items, actual_bill_rs=actual_bill_rs)

    with tabs[3]:
        schedule_comp = render_schedule_tab(
            baseline_df=appliances_df,
            tariff=tariff,
            operating_days=operating_days,
            constants=constants,
            warnings_list=warnings_list,
        )

    with tabs[4]:
        solar_yield, solar_eval = render_solar_tab(
            consumption_df=cost_result["df"],
            tariff=tariff,
            city=city,
            roof_area_sqft=roof_area_sqft,
            actual_bill_rs=actual_bill_rs,
            actual_kwh=actual_kwh,
            constants=constants,
            warnings_list=warnings_list,
        )

    results_bundle = {
        "business_type": st.session_state.get("business_type", ""),
        "city": city,
        "actual_bill_rs": actual_bill_rs,
        "actual_kwh": actual_kwh,
        "tariff": tariff,
        "operating_hours": operating_hours,
        "calibration": cal_result,
        "cost": cost_result,
        "waste_items": waste_items,
        "schedule_comparison": schedule_comp,
        "solar_yield": solar_yield,
        "solar_eval": solar_eval,
        "constants": constants,
    }

    explain_raw, _ = _call_compat(
        _EXT_EXPLAIN,
        mock_explain,
        {"results": results_bundle},
        (results_bundle,),
        warnings_list,
        "ai.explain.explain",
    )
    explain_result = _normalize_explain_result(explain_raw, results_bundle)

    with tabs[5]:
        render_action_plan_tab(explain_result=explain_result)

    with tabs[6]:
        render_assumptions_tab(
            constants=constants,
            tariff=tariff,
            cal_result=cal_result,
            solar_yield=solar_yield,
            warnings_list=warnings_list,
        )


if __name__ == "__main__":
    main()
