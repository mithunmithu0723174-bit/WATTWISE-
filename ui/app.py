"""WattWise — Simple, transparent electricity bill & solar advisor for Indian shops.

Run from repository root:
    streamlit run ui/app.py
"""

from __future__ import annotations

import html
import inspect
import json
import os
import sys
from pathlib import Path
from typing import Any, Callable

import pandas as pd
import streamlit as st

# Ensure repo root is importable regardless of whether Streamlit runs from root or ui/
_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from ai.explain import DEFAULT_GEMINI_MODEL, explain_with_metadata  # noqa: E402
from ai.ocr import extract_bill_data  # noqa: E402
from calc.consumption import (  # noqa: E402
    calibrate,
    estimate_consumption,
    monthly_cost,
    validate_appliance_df,
)
from calc.schedule import compare_schedule  # noqa: E402
from calc.schema import build_audit_result  # noqa: E402
from calc.solar import evaluate_solar, get_solar_yield, payback_curve, size_system  # noqa: E402
from calc.waste import detect_waste  # noqa: E402

try:
    from ui import charts  # noqa: E402
except ImportError:
    import charts  # type: ignore  # noqa: E402

# ---------------------------------------------------------------------------
# Shared paths, schemas & data loaders (backed by data/ and calc/)
# ---------------------------------------------------------------------------

DATA_DIR = _REPO_ROOT / "data"
MAX_UPLOAD_BYTES = 5 * 1024 * 1024  # 5 MB upload cap for untrusted bills/CSVs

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
    "Refrigeration",
    "Cooling",
    "Lighting",
    "Signage",
    "IT & Billing",
    "Utility",
    "Kitchen",
    "Salon",
    "Ventilation",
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

CITY_COORDS: dict[str, tuple[float, float]] = {
    "Bengaluru": (12.9716, 77.5946),
    "Mysuru": (12.2958, 76.6394),
    "Mangaluru": (12.9141, 74.8560),
    "Hubballi-Dharwad": (15.3647, 75.1240),
    "Kalaburagi": (17.3297, 76.8343),
    "Mumbai": (19.0760, 72.8777),
    "Pune": (18.5204, 73.8567),
    "Chennai": (13.0827, 80.2707),
    "Delhi": (28.6139, 77.2090),
    "Hyderabad": (17.3850, 78.4867),
    "Jaipur": (26.9124, 75.7873),
}

DEFAULT_CONSTANTS: dict[str, float] = {
    "days_per_month": 30.0,
    "roof_usable_factor": 0.75,
    "roof_sqm_per_kwp": 7.0,
    "solar_cost_per_kwp_rs": 55000.0,
    "battery_cost_per_kwh_rs": 15000.0,
    "battery_roundtrip_eff": 0.90,
    "net_metering_credit_ratio": 0.0,
    "tariff_escalation_pct": 0.0,
    "solar_degradation_pct": 0.5,
    "solar_om_pct": 0.0,
    "grid_co2_kg_per_kwh": 0.82,
}

_PRESET_SPECS: dict[str, dict[str, Any]] = {
    "Sample Grocery Shop": {
        "csv_file": "sample_shop.csv",
        "business_type": "Kirana / Grocery",
        "city": "Bengaluru",
        "state_key": "karnataka",
        "tariff_mode": "flat",
        "bill_rs": 12200.0,
        "bill_kwh": 1559.0,
        "duty_pct": 9.0,
        "open_hour": 7,
        "close_hour": 21,
        "operating_days": 30,
        "roof_area_sqft": 320.0,
    },
    "Sample Cafe": {
        "csv_file": "sample_cafe.csv",
        "business_type": "Bakery / Tea & Snacks Cafe",
        "city": "Pune",
        "state_key": "maharashtra",
        "tariff_mode": "tod",
        "bill_rs": 20500.0,
        "bill_kwh": 2165.0,
        "duty_pct": 16.0,
        "open_hour": 7,
        "close_hour": 22,
        "operating_days": 30,
        "roof_area_sqft": 400.0,
    },
    "Sample Salon": {
        "csv_file": "sample_salon.csv",
        "business_type": "Salon / Beauty Parlour",
        "city": "Chennai",
        "state_key": "tamil_nadu",
        "tariff_mode": "flat",
        "bill_rs": 17500.0,
        "bill_kwh": 1587.0,
        "duty_pct": 5.0,
        "open_hour": 10,
        "close_hour": 21,
        "operating_days": 30,
        "roof_area_sqft": 280.0,
    },
}


# ---------------------------------------------------------------------------
# Security & sanitization helpers
# ---------------------------------------------------------------------------

def _h(value: Any) -> str:
    """Escape untrusted strings before rendering inside HTML cards."""
    return html.escape(str(value if value is not None else ""), quote=True)


def _safe_text(value: Any) -> str:
    """Neutralize leading spreadsheet formula characters in untrusted strings."""
    text = str(value if value is not None else "").strip()
    if text and text[0] in ("=", "+", "-", "@"):
        return "'" + text
    return text


def load_tariffs_catalog() -> dict[str, Any]:
    """Load commercial tariff reference data from data/tariffs.json."""
    tariff_path = DATA_DIR / "tariffs.json"
    with tariff_path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict) or "states" not in data:
        raise ValueError("data/tariffs.json is missing required 'states' mapping")
    return data


def load_sample_presets() -> dict[str, dict[str, Any]]:
    """Load shop presets directly from data/sample_*.csv and data/tariffs.json."""
    catalog = load_tariffs_catalog()
    states = catalog.get("states", {})
    presets: dict[str, dict[str, Any]] = {}

    for label, spec in _PRESET_SPECS.items():
        csv_path = DATA_DIR / spec["csv_file"]
        raw_df = pd.read_csv(csv_path)
        valid_df = validate_appliance_df(raw_df)

        state_cfg = states.get(spec["state_key"], {})
        flat_cfg = state_cfg.get("flat", {})
        tod_cfg = state_cfg.get("tod", {})
        mode = spec["tariff_mode"]

        presets[label] = {
            **spec,
            "appliances_df": valid_df,
            "tariff_type": "Time-of-Day (ToD)" if mode == "tod" else "Flat",
            "flat_rate_rs": float(flat_cfg.get("energy_charge_inr_per_kwh", 8.0)),
            "normal_rate_rs": float(tod_cfg.get("off_peak_rate_inr_per_kwh", 7.0)),
            "peak_rate_rs": float(tod_cfg.get("peak_rate_inr_per_kwh", 9.0)),
            "fixed_charge_rs": float(
                (tod_cfg if mode == "tod" else flat_cfg).get("fixed_charge_inr", 250.0)
            ),
        }
    return presets


def run_bill_ocr(file_or_bytes: Any) -> dict[str, Any]:
    """Run bill photo OCR safely with size bounds and graceful fallback."""
    if file_or_bytes is None:
        return {"units_kwh": None, "amount_inr": None, "error": "No file provided.", "warnings": []}

    raw_bytes: bytes | None = None
    if isinstance(file_or_bytes, (bytes, bytearray)):
        raw_bytes = bytes(file_or_bytes)
    elif hasattr(file_or_bytes, "size") and isinstance(file_or_bytes.size, int):
        if file_or_bytes.size > MAX_UPLOAD_BYTES:
            return {
                "units_kwh": None,
                "amount_inr": None,
                "error": "Uploaded bill image exceeds 5 MB limit.",
                "warnings": [],
            }

    if raw_bytes is not None and len(raw_bytes) > MAX_UPLOAD_BYTES:
        return {
            "units_kwh": None,
            "amount_inr": None,
            "error": "Uploaded bill image exceeds 5 MB limit.",
            "warnings": [],
        }

    tesseract_cmd = os.getenv("TESSERACT_CMD") or None
    return extract_bill_data(file_or_bytes, tesseract_cmd=tesseract_cmd)


def sanitize_appliances_df(df: pd.DataFrame | None) -> pd.DataFrame:
    """Clean user-edited appliance DataFrame into the shared numeric-hours schema."""
    if df is None or len(df) == 0:
        return pd.DataFrame(columns=APPLIANCE_COLUMNS)

    work = df.copy()
    for col in APPLIANCE_COLUMNS:
        if col not in work.columns:
            work[col] = 0.0 if col in ("watts", "qty", "hours_per_day", "peak_hours", "after_hours") else ""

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

    work["peak_hours"] = work[["peak_hours", "hours_per_day"]].min(axis=1)
    work["after_hours"] = work[["after_hours", "hours_per_day"]].min(axis=1)
    work["category"] = work["category"].fillna("Other").astype(str).str.strip()
    work.loc[work["category"] == "", "category"] = "Other"

    return validate_appliance_df(work.reset_index(drop=True))


# ---------------------------------------------------------------------------
# UI display & card formatters (HTML-escaped)
# ---------------------------------------------------------------------------

def _stretch_kwargs(fn: Callable[..., Any]) -> dict[str, Any]:
    try:
        if "width" in inspect.signature(fn).parameters:
            return {"width": "stretch"}
    except Exception:
        pass
    return {"use_container_width": True}


def _render_chart(fig: Any, key: str | None = None) -> None:
    kwargs: dict[str, Any] = {"config": {"displayModeBar": False}, **_stretch_kwargs(st.plotly_chart)}
    if key:
        kwargs["key"] = key
    st.plotly_chart(fig, **kwargs)


def _render_dataframe(df: pd.DataFrame, hide_index: bool = True) -> None:
    st.dataframe(df, hide_index=hide_index, **_stretch_kwargs(st.dataframe))


def format_waste_card_html(idx: int, item: dict[str, Any]) -> str:
    """Format a waste finding card with all untrusted strings HTML-escaped."""
    sev = str(item.get("severity", "Medium"))
    sev_lower = sev.lower()
    tier = sev_lower if sev_lower in ("high", "medium", "low") else "medium"
    sav_mo = float(item.get("monthly_savings_rs", item.get("rupees_per_month", 0.0)) or 0.0)
    sav_yr = float(item.get("annual_savings_rs", sav_mo * 12.0) or 0.0)
    kwh_wasted = float(item.get("waste_kwh_month", item.get("kwh_wasted", 0.0)) or 0.0)
    title = _h(item.get("title") or f"{item.get('issue', 'Waste')}: {item.get('appliance', '')}")
    category = _h(item.get("category") or item.get("issue") or "Waste")
    fix_text = _h(item.get("fix_action") or item.get("fix") or "")

    return (
        f'<div class="ww-card ww-card-{tier}">'
        f'<div><span class="ww-badge ww-badge-{tier}">#{int(idx)} · {_h(sev)}</span>'
        f'<span class="ww-badge ww-badge-teal">{category}</span></div>'
        f'<div style="font-size:1.03rem;font-weight:700;margin:0.3rem 0 0.2rem 0;">{title}</div>'
        f'<div style="font-size:1.1rem;font-weight:700;color:#0F766E;">'
        f'Save {charts.format_inr(sav_mo)}/month '
        f'<span style="font-size:0.86rem;font-weight:500;color:#64748B;">'
        f'({charts.format_inr(sav_yr)}/yr · {kwh_wasted:.1f} kWh/mo)</span></div>'
        f'<div style="font-size:0.9rem;margin-top:0.35rem;"><b>Fix:</b> {fix_text}</div>'
        f'</div>'
    )


def format_solar_card_html(row: dict[str, Any]) -> str:
    """Format a 3-case solar summary card with HTML-escaped text."""
    pb_yrs = row.get("payback_years")
    capex = float(row.get("upfront_cost_inr", 0.0) or 0.0)
    sav_mo = float(row.get("annual_savings_inr", 0.0) or 0.0) / 12.0
    new_bill = float(row.get("annual_bill_inr", 0.0) or 0.0) / 12.0
    kwp = float(row.get("system_kwp", 0.0) or 0.0)
    batt = float(row.get("battery_kwh", 0.0) or 0.0)
    if capex <= 0.0:
        pb_disp = "—"
    elif pb_yrs is None:
        pb_disp = ">15 yrs"
    else:
        pb_disp = f"{float(pb_yrs):.1f} yrs ({float(pb_yrs) * 12:.0f} mo)"

    return (
        f'<div class="ww-card">'
        f'<div style="font-weight:700;font-size:0.98rem;">{_h(row.get("label", "Case"))}</div>'
        f'<div style="font-size:0.84rem;color:#64748B;">{kwp:.2f} kWp solar · {batt:.1f} kWh batt</div>'
        f'<div style="margin-top:0.4rem;"><b>New Bill:</b> {charts.format_inr(new_bill)}/mo</div>'
        f'<div style="color:#0F766E;"><b>Saves:</b> {charts.format_inr(sav_mo)}/mo</div>'
        f'<div><b>Upfront:</b> {charts.format_inr(capex)}</div>'
        f'<div><b>Payback:</b> {_h(pb_disp)}</div>'
        f'</div>'
    )


def format_action_card_html(act: dict[str, Any]) -> str:
    """Format a prioritized action card with HTML-escaped strings."""
    rank = int(act.get("rank", 1))
    sav_mo = float(act.get("savings_inr_per_month", act.get("monthly_savings_rs", 0.0)) or 0.0)
    sav_yr = float(act.get("annual_savings_inr", sav_mo * 12.0) or 0.0)
    raw_cost = act.get("cost_inr", act.get("upfront_cost_rs"))
    upfront = float(raw_cost) if isinstance(raw_cost, (int, float)) else None
    pb = act.get("payback_months")
    if upfront is None:
        pb_str = "depends on replacement quote"
        upfront_disp = "Varies by model (unverified)"
    elif upfront <= 0.0:
        pb_str = "0 months (Free / Immediate)"
        upfront_disp = charts.format_inr(0.0)
    elif pb is None:
        pb_str = "Long-term"
        upfront_disp = charts.format_inr(upfront)
    else:
        pb_str = f"{float(pb):.1f} months"
        upfront_disp = charts.format_inr(upfront)

    action_text = str(act.get("action") or act.get("title") or "Action").strip()
    headline = f"Do {action_text}, save {charts.format_inr(sav_mo)}/month, payback {pb_str}"

    return (
        f'<div class="ww-card">'
        f'<div><span class="ww-badge ww-badge-teal">Priority #{rank}</span>'
        f'<span class="ww-badge ww-badge-low">{_h(act.get("category", "Action"))}</span></div>'
        f'<div style="font-size:1.02rem;font-weight:700;margin:0.35rem 0;">{_h(headline)}</div>'
        f'<div style="font-size:0.89rem;color:#475569;">{_h(act.get("why", ""))}</div>'
        f'<div style="font-size:0.86rem;margin-top:0.3rem;">'
        f'<b>Annual impact:</b> {charts.format_inr(sav_yr)}/yr · '
        f'<b>Upfront:</b> {_h(upfront_disp)}</div>'
        f'</div>'
    )


# ---------------------------------------------------------------------------
# Engine adapter helpers (strictly wrapping calc/ without duplicate math)
# ---------------------------------------------------------------------------

def _to_engine_tariff(tariff: dict[str, Any]) -> dict[str, Any]:
    """Convert UI tariff controls into calc.consumption.parse_tariff format."""
    duty_mult = 1.0 + float(tariff.get("duty_pct", 0.0)) / 100.0
    fixed = float(tariff.get("fixed_charge_rs", 0.0))
    if tariff.get("type") == "Time-of-Day (ToD)":
        return {
            "type": "tod",
            "peak_rate": float(tariff.get("peak_rate_rs", 9.0)) * duty_mult,
            "off_peak_rate": float(tariff.get("normal_rate_rs", 7.0)) * duty_mult,
            "fixed_charge": fixed,
        }
    return {
        "type": "flat",
        "rate": float(tariff.get("flat_rate_rs", 8.0)) * duty_mult,
        "fixed_charge": fixed,
    }


def _to_chart_df(df: pd.DataFrame) -> pd.DataFrame:
    """Map calc/ column names to ui/charts.py display columns without altering values."""
    out = df.copy()
    if "kwh_month" in out.columns:
        out["monthly_kwh"] = pd.to_numeric(out["kwh_month"], errors="coerce").fillna(0.0)
    if "cost_month" in out.columns:
        out["monthly_cost_rs"] = pd.to_numeric(out["cost_month"], errors="coerce").fillna(0.0)
    if "off_peak_kwh" in out.columns:
        out["offpeak_kwh"] = pd.to_numeric(out["off_peak_kwh"], errors="coerce").fillna(0.0)
    if "monthly_kwh" in out.columns:
        tot = float(out["monthly_kwh"].sum())
        out["share_pct"] = (out["monthly_kwh"] / tot * 100.0) if tot > 0 else 0.0
    return out


# ---------------------------------------------------------------------------
# Session state management
# ---------------------------------------------------------------------------

def _apply_demo_shop(preset_name: str | None = None) -> None:
    presets = load_sample_presets()
    selected = preset_name or st.session_state.get("demo_choice", "Sample Grocery Shop")
    preset = presets[selected]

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
    st.session_state["base_appliances_df"] = preset["appliances_df"].copy()
    st.session_state["editor_version"] = st.session_state.get("editor_version", 0) + 1
    st.session_state["sched_days"] = int(preset["operating_days"])
    st.session_state.pop("solar_kwp_slider", None)
    st.session_state.pop("solar_batt_slider", None)


def _apply_reference_tariff() -> None:
    catalog = load_tariffs_catalog()
    choice = st.session_state.get("tariff_catalog_choice", "")
    if not choice or choice == "Custom (manual rates)":
        return
    state_key, mode = choice.split(":", 1)
    state_cfg = catalog["states"][state_key]
    block = state_cfg[mode]
    if mode == "flat":
        st.session_state["tariff_type"] = "Flat"
        st.session_state["flat_rate_rs"] = float(block["energy_charge_inr_per_kwh"])
    else:
        st.session_state["tariff_type"] = "Time-of-Day (ToD)"
        st.session_state["normal_rate_rs"] = float(block["off_peak_rate_inr_per_kwh"])
        st.session_state["peak_rate_rs"] = float(block["peak_rate_inr_per_kwh"])
    st.session_state["fixed_charge_rs"] = float(block.get("fixed_charge_inr", 0.0))


def _clear_appliances() -> None:
    st.session_state["base_appliances_df"] = pd.DataFrame(
        [["LED Tube Lights", 18.0, 4, 12.0, 3.0, 0.0, "Lighting"]],
        columns=APPLIANCE_COLUMNS,
    )
    st.session_state["editor_version"] = st.session_state.get("editor_version", 0) + 1


def _reset_constants() -> None:
    for key, val in DEFAULT_CONSTANTS.items():
        st.session_state[f"const_{key}"] = val


def init_session_state() -> None:
    if "initialized" in st.session_state:
        return
    st.session_state["demo_choice"] = "Sample Grocery Shop"
    st.session_state["editor_version"] = 0
    _apply_demo_shop("Sample Grocery Shop")
    _reset_constants()
    st.session_state["initialized"] = True


def get_constants_from_state() -> dict[str, float]:
    return {
        key: float(st.session_state.get(f"const_{key}", default_val))
        for key, default_val in DEFAULT_CONSTANTS.items()
    }


def get_tariff_from_state() -> dict[str, Any]:
    return {
        "type": st.session_state.get("tariff_type", "Flat"),
        "flat_rate_rs": float(st.session_state.get("flat_rate_rs", 7.1)),
        "normal_rate_rs": float(st.session_state.get("normal_rate_rs", 6.1)),
        "peak_rate_rs": float(st.session_state.get("peak_rate_rs", 8.35)),
        "fixed_charge_rs": float(st.session_state.get("fixed_charge_rs", 235.0)),
        "duty_pct": float(st.session_state.get("duty_pct", 9.0)),
    }


def inject_mobile_css() -> None:
    st.markdown(
        """
        <style>
        .block-container { padding-top: 1.2rem; padding-bottom: 2.5rem; max-width: 880px; }
        .ww-hero {
            background: linear-gradient(135deg, #0F766E 0%, #115E59 100%);
            color: #FFFFFF; padding: 1rem 1.2rem; border-radius: 14px; margin-bottom: 0.9rem;
        }
        .ww-hero h1 { font-size: 1.45rem; margin: 0 0 0.25rem 0; color: #FFFFFF; }
        .ww-hero p { font-size: 0.92rem; margin: 0; opacity: 0.92; }
        .ww-card {
            border: 1px solid rgba(148, 163, 184, 0.35); border-left: 5px solid #0F766E;
            border-radius: 10px; padding: 0.85rem 1rem; margin-bottom: 0.65rem;
            background: rgba(248, 250, 252, 0.04);
        }
        .ww-card-high { border-left-color: #DC2626; }
        .ww-card-medium { border-left-color: #D97706; }
        .ww-card-low { border-left-color: #0284C7; }
        .ww-badge {
            display: inline-block; padding: 0.12rem 0.55rem; border-radius: 999px;
            font-size: 0.74rem; font-weight: 600; margin-right: 0.4rem;
        }
        .ww-badge-high { background: rgba(220,38,38,0.14); color: #DC2626; }
        .ww-badge-medium { background: rgba(217,119,6,0.15); color: #B45309; }
        .ww-badge-low { background: rgba(2,132,199,0.15); color: #0369A1; }
        .ww-badge-teal { background: rgba(15,118,110,0.15); color: #0F766E; }
        div[data-baseweb="tab-list"] { gap: 0.25rem; overflow-x: auto; scrollbar-width: thin; }
        button[data-baseweb="tab"] { font-size: 0.88rem; padding: 0.45rem 0.75rem; white-space: nowrap; }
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
    """Page 1: Presets from data/, bill OCR upload, reference tariffs & appliance editor."""
    st.subheader("1. Shop Setup & Appliances")
    st.caption("Load a preset from data/sample_*.csv, upload a bill photo, or enter your appliances.")

    presets = load_sample_presets()
    demo_col1, demo_col2 = st.columns([2, 1])
    with demo_col1:
        st.selectbox("Preset shop", options=list(presets.keys()), key="demo_choice", label_visibility="collapsed")
    with demo_col2:
        st.button("Load preset shop", type="primary", on_click=_apply_demo_shop, **_stretch_kwargs(st.button))

    # Optional bill photo OCR (ai/ocr.py)
    with st.expander("Optional: Read units (kWh) & bill (₹) from a bill photo"):
        uploaded_bill = st.file_uploader(
            "Upload electricity bill photo (PNG/JPG, max 5 MB)",
            type=["png", "jpg", "jpeg", "webp"],
            key="bill_photo_uploader",
        )
        if uploaded_bill is not None:
            ocr_res = run_bill_ocr(uploaded_bill)
            if ocr_res.get("error"):
                st.warning(str(ocr_res["error"]))
            else:
                ext_kwh = ocr_res.get("units_kwh")
                ext_rs = ocr_res.get("amount_inr")
                st.info(
                    f"OCR detected (confidence: {ocr_res.get('confidence', 'none')}): "
                    f"Units = `{ext_kwh}` kWh, Bill = `₹{ext_rs}`"
                )
                for w in ocr_res.get("warnings", []):
                    st.caption(f"Note: {w}")
                if ext_kwh is not None or ext_rs is not None:
                    if st.button("Confirm & apply extracted bill values"):
                        if ext_kwh is not None:
                            st.session_state["bill_kwh"] = float(ext_kwh)
                        if ext_rs is not None:
                            st.session_state["bill_rs"] = float(ext_rs)
                        st.rerun()

    c1, c2 = st.columns(2)
    with c1:
        st.selectbox("Shop / Business Type", BUSINESS_TYPES, key="business_type")
        st.number_input("Monthly Electricity Bill (₹)", min_value=0.0, step=100.0, format="%.0f", key="bill_rs")
        st.selectbox("City (for Solar Yield)", list(CITY_COORDS.keys()), key="city")
    with c2:
        st.number_input("Monthly Units Billed (kWh / units)", min_value=0.0, step=10.0, format="%.0f", key="bill_kwh")
        st.number_input("Available Roof Area (sq.ft)", min_value=0.0, max_value=20000.0, step=25.0, format="%.0f", key="roof_area_sqft")
        st.number_input("Operating Days / Month", min_value=1, max_value=31, step=1, key="operating_days")

    h1, h2 = st.columns(2)
    with h1:
        open_hr = st.slider("Shop Opens (Hour)", 0, 23, key="open_hour", format="%d:00")
    with h2:
        close_hr = st.slider("Shop Closes (Hour)", 1, 24, key="close_hour", format="%d:00")
    shop_open_hrs = (close_hr - open_hr) if close_hr >= open_hr else (24 - open_hr + close_hr)

    # Reference tariffs from data/tariffs.json
    catalog = load_tariffs_catalog()
    tariff_options: dict[str, str] = {"Custom (manual rates)": "Custom (manual rates)"}
    for state_key, state_data in catalog.get("states", {}).items():
        s_name = state_data.get("state_name", state_key)
        util = state_data.get("utility", "")
        if "flat" in state_data:
            tariff_options[f"{state_key}:flat"] = f"{s_name} — {util} (Flat, approx.)"
        if "tod" in state_data:
            tariff_options[f"{state_key}:tod"] = f"{s_name} — {util} (ToD, approx.)"

    t_col1, t_col2 = st.columns([2, 1])
    with t_col1:
        st.selectbox(
            "Reference state tariff (data/tariffs.json — approximate)",
            options=list(tariff_options.keys()),
            format_func=lambda k: tariff_options[k],
            key="tariff_catalog_choice",
        )
    with t_col2:
        st.button("Apply tariff preset", on_click=_apply_reference_tariff, **_stretch_kwargs(st.button))

    selected_ref = st.session_state.get("tariff_catalog_choice", "")
    if ":" in selected_ref:
        st_key, _ = selected_ref.split(":", 1)
        st_info = catalog["states"].get(st_key, {})
        st.caption(
            f"Approximate reference tariff ({st_info.get('tariff_category', '')}). "
            f"{st_info.get('statutory_levies_note', '')}"
        )

    st.radio("Electricity Tariff Structure", options=["Flat", "Time-of-Day (ToD)"], horizontal=True, key="tariff_type")
    if st.session_state["tariff_type"] == "Flat":
        t1, t2, t3 = st.columns(3)
        with t1:
            st.number_input("Energy Rate (₹/kWh)", min_value=0.0, max_value=30.0, step=0.25, key="flat_rate_rs")
        with t2:
            st.number_input("Fixed Charge (₹/mo)", min_value=0.0, max_value=10000.0, step=50.0, key="fixed_charge_rs")
        with t3:
            st.number_input("Electricity Duty (%)", min_value=0.0, max_value=30.0, step=0.5, key="duty_pct")
    else:
        t1, t2, t3, t4 = st.columns(4)
        with t1:
            st.number_input("Normal Rate (₹/kWh)", min_value=0.0, max_value=30.0, step=0.25, key="normal_rate_rs")
        with t2:
            st.number_input("Peak ToD Rate (₹/kWh)", min_value=0.0, max_value=35.0, step=0.25, key="peak_rate_rs")
        with t3:
            st.number_input("Fixed Charge (₹/mo)", min_value=0.0, max_value=10000.0, step=50.0, key="fixed_charge_rs")
        with t4:
            st.number_input("Duty / Tax (%)", min_value=0.0, max_value=30.0, step=0.5, key="duty_pct")

    st.markdown("---")
    hdr_col, clr_col = st.columns([3, 1])
    with hdr_col:
        st.markdown("#### Shop Appliances & Daily Usage")
        st.caption("Edit watts, quantity, total hours/day, peak hours/day, and after-hours/day (hours run when closed).")
    with clr_col:
        st.button("Reset to 1 row", on_click=_clear_appliances, **_stretch_kwargs(st.button))

    uploaded_csv = st.file_uploader("Or upload appliance CSV (max 5 MB)", type=["csv"], key="csv_uploader")
    if uploaded_csv is not None:
        if uploaded_csv.size > MAX_UPLOAD_BYTES:
            st.error("Uploaded CSV exceeds 5 MB limit.")
        else:
            try:
                loaded_df = validate_appliance_df(pd.read_csv(uploaded_csv))
                loaded_df["name"] = loaded_df["name"].map(_safe_text)
                st.session_state["base_appliances_df"] = loaded_df[APPLIANCE_COLUMNS]
                st.session_state["editor_version"] = st.session_state.get("editor_version", 0) + 1
                st.success(f"Loaded {len(loaded_df)} appliances from CSV.")
            except Exception as exc:
                st.error(f"Invalid appliance CSV: {exc}")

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
    est_cost_result: dict[str, Any],
    cal_cost_result: dict[str, Any],
    cal_result: dict[str, Any],
    actual_bill_rs: float,
) -> None:
    """Page 2: Where your money goes (consistent uncalibrated estimate vs actual bill)."""
    st.subheader("2. Where Your Money Goes")
    chart_df = _to_chart_df(cal_cost_result["breakdown"])
    est_kwh = float(cal_result.get("estimated_kwh", 0.0))
    act_kwh = float(cal_result.get("actual_kwh", 0.0))
    gap_kwh = float(cal_result.get("gap_kwh", 0.0))
    gap_pct = float(cal_result.get("gap_pct", 0.0))
    if abs(gap_kwh) < 0.5:
        gap_kwh = 0.0
    if abs(gap_pct) < 0.05:
        gap_pct = 0.0
    est_rs = float(est_cost_result.get("total_cost", 0.0))

    k1, k2, k3 = st.columns(3)
    k1.metric("Your Actual Bill", charts.format_inr(actual_bill_rs), f"{act_kwh:.0f} kWh")
    k2.metric("Appliance Estimate", charts.format_inr(est_rs), f"{est_kwh:.0f} kWh")
    gap_label = f"+{gap_kwh:.0f} kWh" if gap_kwh > 0 else f"{gap_kwh:.0f} kWh"
    k3.metric("Bill vs Estimate Gap", gap_label, f"{gap_pct:+.1f}%", delta_color="inverse")

    c_opt1, c_opt2 = st.columns(2)
    with c_opt1:
        group_mode = st.radio("Group slice by", ["Category", "Appliance"], horizontal=True, key="pie_group")
    with c_opt2:
        metric_mode = st.radio("Show values in", ["₹ / month", "kWh / month"], horizontal=True, key="pie_metric")

    _render_chart(
        charts.consumption_pie_chart(
            chart_df,
            group_by="category" if group_mode == "Category" else "name",
            metric="cost" if metric_mode.startswith("₹") else "kwh",
        ),
        key="chart_money_pie",
    )
    _render_chart(
        charts.bill_gap_chart(estimated_kwh=est_kwh, actual_kwh=act_kwh, estimated_rs=est_rs, actual_rs=actual_bill_rs),
        key="chart_bill_gap",
    )
    _render_chart(charts.appliance_breakdown_bar(chart_df), key="chart_appliance_bar")

    with st.expander("See calibrated appliance table & formulas"):
        if not chart_df.empty:
            cols = [c for c in ("name", "category", "watts", "qty", "hours_per_day", "after_hours", "monthly_kwh", "monthly_cost_rs", "share_pct") if c in chart_df.columns]
            display_df = chart_df[cols].copy()
            for c in ("monthly_kwh", "share_pct"):
                if c in display_df.columns:
                    display_df[c] = display_df[c].round(1)
            if "monthly_cost_rs" in display_df.columns:
                display_df["monthly_cost_rs"] = display_df["monthly_cost_rs"].round(0)
            _render_dataframe(display_df)
        st.code(
            f"Calibration: {cal_result.get('formula', '')}\n"
            f"Costing: {cal_cost_result.get('formula', '')}",
            language="text",
        )


def render_waste_tab(waste_items: list[dict[str, Any]], actual_bill_rs: float) -> None:
    """Page 3: Ranked cards in ₹/month for detected electricity waste."""
    st.subheader("3. Waste Found")
    total_waste_rs = sum(float(w.get("rupees_per_month", 0.0) or 0.0) for w in waste_items)
    total_waste_kwh = sum(float(w.get("kwh_wasted", 0.0) or 0.0) for w in waste_items)
    bill_share = (total_waste_rs / actual_bill_rs * 100.0) if actual_bill_rs > 0 else 0.0

    k1, k2, k3 = st.columns(3)
    k1.metric("Total Recoverable Waste", f"{charts.format_inr(total_waste_rs)}/mo")
    k2.metric("Annual Savings Opportunity", f"{charts.format_inr(total_waste_rs * 12)}/yr")
    k3.metric("Share of Monthly Bill", f"{bill_share:.1f}%", f"{total_waste_kwh:.1f} kWh/mo")

    chart_items = [
        {
            "title": f"{w['issue']}: {w['appliance']}",
            "appliance": w["appliance"],
            "monthly_savings_rs": w["rupees_per_month"],
            "severity": "High" if w["rupees_per_month"] >= 400 else ("Medium" if w["rupees_per_month"] >= 150 else "Low"),
        }
        for w in waste_items
    ]
    _render_chart(charts.waste_ranking_chart(chart_items), key="chart_waste_rank")

    if not waste_items:
        st.success("No major electricity waste flags detected for the current appliance list.")
        return

    st.markdown("#### Ranked Waste Breakdown")
    for idx, item in enumerate(waste_items, start=1):
        sev = "High" if item["rupees_per_month"] >= 400 else ("Medium" if item["rupees_per_month"] >= 150 else "Low")
        card_payload = {
            **item,
            "severity": sev,
            "category": item["issue"],
            "title": f"{item['issue']}: {item['appliance']}",
        }
        st.markdown(format_waste_card_html(idx, card_payload), unsafe_allow_html=True)
        if item.get("formula"):
            with st.expander(f"Formula for #{idx} ({charts.format_inr(item['rupees_per_month'])}/mo)"):
                st.code(str(item["formula"]), language="text")


def render_schedule_tab(
    baseline_df: pd.DataFrame,
    engine_tariff: dict[str, Any],
    tariff: dict[str, Any],
    operating_days: int,
) -> dict[str, Any]:
    """Page 4: Interactive schedule what-if simulator powered directly by calc/."""
    st.subheader("4. Schedule What-If Simulator")
    if baseline_df.empty:
        st.info("Add appliances in Setup to simulate schedule changes.")
        return {}

    s1, s2 = st.columns(2)
    with s1:
        cut_after_pct = st.slider("Cut after-hours waste", 0, 100, 90, 10, format="%d%%", key="sched_cut_after_pct")
        ac_delta_hrs = st.slider("Adjust Cooling daily hours", -4.0, 2.0, -1.0, 0.5, format="%+.1f h/day", key="sched_ac_delta_hrs")
    with s2:
        is_tod = tariff.get("type") == "Time-of-Day (ToD)"
        shift_peak_pct = st.slider(
            "Shift Utility/Kitchen loads out of Peak ToD",
            0,
            100,
            80 if is_tod else 0,
            10,
            format="%d%%",
            key="sched_shift_peak_pct",
            disabled=not is_tod,
        )
        st.session_state["sched_days"] = max(1, min(31, int(st.session_state.get("sched_days", operating_days))))
        new_days = st.slider("Operating days per month", 1, 31, step=1, key="sched_days")

    proposed_df = baseline_df.copy()
    non_ref = proposed_df["category"].str.lower() != "refrigeration"
    after_cut = proposed_df.loc[non_ref, "after_hours"] * (cut_after_pct / 100.0)
    proposed_df.loc[non_ref, "after_hours"] = (proposed_df.loc[non_ref, "after_hours"] - after_cut).clip(lower=0.0)
    proposed_df.loc[non_ref, "hours_per_day"] = (proposed_df.loc[non_ref, "hours_per_day"] - after_cut).clip(lower=0.0)

    cool_mask = proposed_df["category"].str.lower().isin({"cooling", "cooling & ac"})
    if cool_mask.any() and ac_delta_hrs != 0.0:
        proposed_df.loc[cool_mask, "hours_per_day"] = (proposed_df.loc[cool_mask, "hours_per_day"] + ac_delta_hrs).clip(0.0, 24.0)
        if ac_delta_hrs < 0:
            proposed_df.loc[cool_mask, "peak_hours"] = (proposed_df.loc[cool_mask, "peak_hours"] + ac_delta_hrs * 0.5).clip(lower=0.0)

    if shift_peak_pct > 0:
        shift_mask = proposed_df["category"].str.lower().isin({"utility", "kitchen", "motors & appliances", "other"})
        proposed_df.loc[shift_mask, "peak_hours"] = (
            proposed_df.loc[shift_mask, "peak_hours"] * (1.0 - shift_peak_pct / 100.0)
        ).clip(lower=0.0)

    proposed_df["peak_hours"] = proposed_df[["peak_hours", "hours_per_day"]].min(axis=1)
    proposed_df["after_hours"] = proposed_df[["after_hours", "hours_per_day"]].min(axis=1)

    if new_days == operating_days:
        comp = compare_schedule(baseline_df, proposed_df, tariff=engine_tariff, days_per_month=operating_days)
        b_df = comp["before_breakdown"]["breakdown"]
        a_df = comp["after_breakdown"]["breakdown"]
    else:
        b_cost = monthly_cost(estimate_consumption(baseline_df, days_per_month=operating_days), engine_tariff, days_per_month=operating_days)
        a_cost = monthly_cost(estimate_consumption(proposed_df, days_per_month=new_days), engine_tariff, days_per_month=new_days)
        b_df = b_cost["breakdown"]
        a_df = a_cost["breakdown"]
        before_c = float(b_cost["total_cost"])
        after_c = float(a_cost["total_cost"])
        sav_c = before_c - after_c
        before_k = float(b_cost["total_kwh"])
        after_k = float(a_cost["total_kwh"])
        comp = {
            "before_cost": before_c,
            "after_cost": after_c,
            "savings": sav_c,
            "savings_pct": (sav_c / before_c * 100.0) if before_c > 0 else 0.0,
            "before_kwh": before_k,
            "after_kwh": after_k,
            "kwh_saved": before_k - after_k,
            "formula": f"savings = ₹{before_c:.2f} - ₹{after_c:.2f} = ₹{sav_c:.2f}/month",
        }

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

    m1, m2, m3 = st.columns(3)
    m1.metric("Before (Est. Bill)", charts.format_inr(comp["before_cost"]), f"{comp['before_kwh']:.0f} kWh")
    m2.metric("After (New Schedule)", charts.format_inr(comp["after_cost"]), f"{comp['after_kwh']:.0f} kWh")
    m3.metric("Schedule Savings", f"{charts.format_inr(comp['savings'])}/mo", f"{comp['savings_pct']:.1f}% cut")

    chart_metric = st.radio("Chart units", ["₹ / month", "kWh / month"], horizontal=True, key="sched_metric")
    _render_chart(
        charts.schedule_before_after_chart(breakdown, metric="cost" if chart_metric.startswith("₹") else "kwh"),
        key="chart_schedule_compare",
    )

    with st.expander("See appliance-level schedule impact & formula"):
        disp = breakdown.copy()
        for col in ("before_kwh", "after_kwh", "before_rs", "after_rs", "savings_rs"):
            disp[col] = disp[col].round(1 if "kwh" in col else 0)
        _render_dataframe(disp)
        st.code(str(comp.get("formula", "")), language="text")

    return comp


def render_solar_tab(
    est_df: pd.DataFrame,
    tariff: dict[str, Any],
    city: str,
    roof_area_sqft: float,
    actual_bill_rs: float,
    actual_kwh: float,
    constants: dict[str, float],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Page 5: Solar & battery 3-case comparison + payback curve via calc/solar.py."""
    st.subheader("5. Solar & Battery Advisor")
    roof_sqm = float(roof_area_sqft) * 0.092903
    usable_sqm = max(0.0, roof_sqm * float(constants["roof_usable_factor"]))
    lat, lon = CITY_COORDS.get(city, (12.9716, 77.5946))

    solar_yield = get_solar_yield(lat, lon, timeout_s=4.0)
    yield_day = float(solar_yield["yield_kwh_per_kwp_day"])
    est_kwh = float(est_df["kwh_month"].sum()) if "kwh_month" in est_df.columns and not est_df.empty else 0.0
    baseline_kwh = float(actual_kwh) if actual_kwh > 0 else est_kwh

    sizing = size_system(
        monthly_kwh=baseline_kwh,
        roof_area_m2=usable_sqm,
        area_per_kw_m2=float(constants["roof_sqm_per_kwp"]),
        daily_yield_kwh_per_kwp=yield_day,
        days_per_month=float(constants["days_per_month"]),
    )
    max_kwp = float(sizing["roof_cap_kwp"])

    y1, y2, y3 = st.columns(3)
    y1.metric(f"{city} Solar Yield ({solar_yield['source']})", f"{yield_day:.2f} kWh/kWp/d")
    y2.metric("Usable Roof Area", f"{usable_sqm:.1f} m²")
    y3.metric("Max Roof Capacity", f"{max_kwp:.2f} kWp")

    slider_max = max(1.0, max_kwp)
    default_kwp = max(0.5, min(slider_max, float(sizing["recommended_kwp"]) or 1.0))
    st.session_state["solar_kwp_slider"] = max(0.5, min(slider_max, float(st.session_state.get("solar_kwp_slider", default_kwp))))

    sc1, sc2 = st.columns(2)
    with sc1:
        custom_kwp = st.slider("Solar System Size (kWp)", 0.5, slider_max, step=0.5, key="solar_kwp_slider")
    with sc2:
        default_batt = min(20.0, max(1.0, round(custom_kwp * 2.0) * 1.0))
        st.session_state["solar_batt_slider"] = max(1.0, min(20.0, float(st.session_state.get("solar_batt_slider", default_batt))))
        custom_batt = st.slider("Battery Size for Case 3 (kWh)", 1.0, 20.0, step=0.5, key="solar_batt_slider")

    eng_t = _to_engine_tariff(tariff)
    base_rate = float(eng_t.get("rate", eng_t.get("off_peak_rate", 8.0)))
    eff_tariff_rs = (actual_bill_rs / actual_kwh) if (actual_bill_rs > 0 and actual_kwh > 0) else base_rate

    solar_eval = evaluate_solar(
        monthly_kwh=baseline_kwh,
        tariff=eff_tariff_rs,
        solar_yield=yield_day,
        cost_per_kw=float(constants["solar_cost_per_kwp_rs"]),
        battery_kwh=custom_batt,
        battery_cost_per_kwh=float(constants["battery_cost_per_kwh_rs"]),
        system_kwp=custom_kwp,
        roof_area_m2=usable_sqm,
        area_per_kw_m2=float(constants["roof_sqm_per_kwp"]),
        degradation_rate=float(constants["solar_degradation_pct"]) / 100.0,
        co2_factor_kg_per_kwh=float(constants["grid_co2_kg_per_kwh"]),
        lifetime_years=15,
        battery_efficiency=float(constants["battery_roundtrip_eff"]),
        export_tariff_inr_per_kwh=eff_tariff_rs * float(constants["net_metering_credit_ratio"]),
        tariff_escalation_rate=float(constants["tariff_escalation_pct"]) / 100.0,
        annual_om_cost_pct=float(constants["solar_om_pct"]) / 100.0,
    )

    cases = solar_eval["cases"]
    ordered_keys = ["no_solar", "solar_only", "solar_plus_battery"]
    cols = st.columns(3)
    chart_rows = []
    for idx, key in enumerate(ordered_keys):
        c = cases[key]
        with cols[idx]:
            st.markdown(format_solar_card_html(c), unsafe_allow_html=True)
        chart_rows.append(
            {
                "case_name": c["label"],
                "new_monthly_bill_rs": c["annual_bill_inr"] / 12.0,
                "monthly_savings_rs": c["annual_savings_inr"] / 12.0,
            }
        )

    _render_chart(charts.solar_three_case_chart(pd.DataFrame(chart_rows)), key="chart_solar_3case")

    curve = payback_curve(evaluation=solar_eval, years=15)
    curve_df = pd.DataFrame(curve["rows"]).rename(
        columns={"solar_only": "solar_only_net_rs", "solar_plus_battery": "solar_battery_net_rs"}
    )
    _render_chart(charts.solar_payback_curve_chart(curve_df), key="chart_solar_payback")

    with st.expander("Solar sizing & evaluation formulas"):
        st.code(
            f"{solar_yield['formula']}\n"
            f"{sizing['formula']}\n"
            f"{solar_eval['formula']}\n"
            f"{curve['formula']}",
            language="text",
        )

    return solar_yield, solar_eval


def render_action_plan_tab(audit_result: dict[str, Any], explain_meta: dict[str, Any]) -> None:
    """Page 6: Deterministic ranked actions from calc/schema + grounded AI summary."""
    st.subheader("6. Your Prioritized Action Plan")
    source_label = (
        f"Gemini ({explain_meta.get('model')})"
        if explain_meta.get("source") == "gemini"
        else "Deterministic Template"
    )
    st.caption(f"Explanation source: {source_label} · All figures come strictly from calc/")
    # Never allow raw HTML in AI/template markdown output
    st.markdown(str(explain_meta.get("text", "")), unsafe_allow_html=False)

    actions = list(audit_result.get("actions") or [])
    chart_actions = [
        {
            "rank": a["rank"],
            "short_label": a["short_label"],
            "action": a["action"],
            "monthly_savings_rs": a["savings_inr_per_month"],
            "payback_months": a.get("payback_months") or 0.0,
        }
        for a in actions
    ]
    _render_chart(charts.action_impact_chart(chart_actions), key="chart_action_impact")

    for act in actions:
        st.markdown(format_action_card_html(act), unsafe_allow_html=True)
        if act.get("formula"):
            with st.expander(f"Transparent formula for Priority #{act['rank']}"):
                st.code(str(act["formula"]), language="text")


def render_assumptions_tab(
    constants: dict[str, float],
    tariff: dict[str, Any],
    cal_result: dict[str, Any],
    solar_yield: dict[str, Any],
    explain_meta: dict[str, Any],
) -> None:
    """Page 7: Editable constants actually passed to calc/ + formulas & integration info."""
    st.subheader("7. Assumptions & Transparent Formulas")
    st.caption("All calculations are deterministic in calc/. Edit constants below to test sensitivity.")

    st.code(
        "1) Appliance Energy (kWh/month): watts * qty * hours_per_day * days_per_month / 1000\n"
        "2) Calibration: scaling_factor = actual_kwh / estimated_kwh; gap_pct = (actual - est) / actual * 100\n"
        "3) After-hours Waste: kwh_wasted = kwh_month * (after_hours / hours_per_day)\n"
        "4) Solar Sizing: recommended_kwp = min(roof_m2 / sqm_per_kwp, target_load_kwh / (yield * days))\n"
        "5) Solar Cashflow: Year t = -Capex + sum(Yr1_savings * (1 + esc)^(t-1) * (1 - deg)^(t-1) - O&M)",
        language="text",
    )

    st.markdown(
        f"**Snapshot:** Estimated `{cal_result.get('estimated_kwh', 0.0):.1f} kWh` vs "
        f"Billed `{cal_result.get('actual_kwh', 0.0):.1f} kWh` · "
        f"Tariff `{tariff.get('type')}` · "
        f"Solar Yield `{solar_yield.get('yield_kwh_per_kwp_day', 4.5):.2f} kWh/kWp/day` (`{solar_yield.get('source', 'fallback')}`)"
    )

    hdr, rst = st.columns([3, 1])
    with hdr:
        st.markdown("#### Editable Engineering & Solar Constants")
    with rst:
        st.button("Reset defaults", on_click=_reset_constants, **_stretch_kwargs(st.button))

    c1, c2 = st.columns(2)
    with c1:
        st.number_input("Days per month", 20.0, 31.0, step=1.0, key="const_days_per_month")
        st.number_input("Usable roof fraction (0–1)", 0.3, 1.0, step=0.05, key="const_roof_usable_factor")
        st.number_input("Roof area per kWp (m²)", 5.0, 15.0, step=0.5, key="const_roof_sqm_per_kwp")
        st.number_input("Solar capex (₹/kWp)", 30000.0, 95000.0, step=1000.0, key="const_solar_cost_per_kwp_rs")
        st.number_input("Battery capex (₹/kWh)", 8000.0, 35000.0, step=500.0, key="const_battery_cost_per_kwh_rs")
    with c2:
        st.number_input("Battery round-trip efficiency (0–1)", 0.7, 1.0, step=0.02, key="const_battery_roundtrip_eff")
        st.number_input("Export credit ratio (0–1)", 0.0, 1.0, step=0.05, key="const_net_metering_credit_ratio")
        st.number_input("Annual tariff escalation (%)", 0.0, 15.0, step=0.5, key="const_tariff_escalation_pct")
        st.number_input("Annual solar degradation (%)", 0.0, 2.0, step=0.1, key="const_solar_degradation_pct")
        st.number_input("Annual solar O&M (% of capex)", 0.0, 5.0, step=0.25, key="const_solar_om_pct")

    active_model = os.getenv("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL
    st.caption(
        f"AI Explainer: `google-genai` (configured model `{active_model}`, "
        f"current run source: `{explain_meta.get('source')}`"
        + (f", fallback reason: `{explain_meta.get('fallback_reason')}`" if explain_meta.get("fallback_reason") else "")
        + ")"
    )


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

    with tabs[0]:
        try:
            appliances_df = render_setup_tab()
        except Exception as exc:
            st.error(f"Setup error: {exc}")
            return

    constants = get_constants_from_state()
    tariff = get_tariff_from_state()
    engine_tariff = _to_engine_tariff(tariff)
    operating_days = int(st.session_state.get("operating_days", constants["days_per_month"]))
    actual_bill_rs = float(st.session_state.get("bill_rs", 0.0))
    actual_kwh = float(st.session_state.get("bill_kwh", 0.0))
    city = str(st.session_state.get("city", "Bengaluru"))
    roof_area_sqft = float(st.session_state.get("roof_area_sqft", 300.0))
    open_hr = int(st.session_state.get("open_hour", 7))
    close_hr = int(st.session_state.get("close_hour", 22))
    shop_open_hrs = float((close_hr - open_hr) if close_hr >= open_hr else (24 - open_hr + close_hr))

    try:
        est_res = estimate_consumption(appliances_df, days_per_month=operating_days)
        est_cost_res = monthly_cost(est_res, tariff=engine_tariff, days_per_month=operating_days)
        if est_res["total_kwh"] > 0.0:
            cal_res = calibrate(est_res, actual_kwh=actual_kwh, days_per_month=operating_days)
        else:
            cal_res = {
                "df": est_res["df"],
                "estimated_kwh": 0.0,
                "actual_kwh": actual_kwh,
                "gap_kwh": actual_kwh,
                "gap_pct": 100.0 if actual_kwh > 0.0 else 0.0,
                "scaling_factor": 1.0,
                "formula": "No active appliance kWh estimated; gap equals full billed kWh.",
            }
        cal_cost_res = monthly_cost(cal_res, tariff=engine_tariff, days_per_month=operating_days)
        waste_items = detect_waste(
            cal_res,
            tariff=engine_tariff,
            days_per_month=operating_days,
            operating_hours=shop_open_hrs,
        )
    except Exception as exc:
        st.error(f"Calculation error in calc/ engine: {exc}")
        return

    with tabs[1]:
        render_money_tab(
            est_cost_result=est_cost_res,
            cal_cost_result=cal_cost_res,
            cal_result=cal_res,
            actual_bill_rs=actual_bill_rs,
        )

    with tabs[2]:
        render_waste_tab(waste_items=waste_items, actual_bill_rs=actual_bill_rs)

    with tabs[3]:
        try:
            schedule_comp = render_schedule_tab(
                baseline_df=appliances_df,
                engine_tariff=engine_tariff,
                tariff=tariff,
                operating_days=operating_days,
            )
        except Exception as exc:
            st.error(f"Schedule calculation error: {exc}")
            schedule_comp = {}

    with tabs[4]:
        try:
            solar_yield, solar_eval = render_solar_tab(
                est_df=est_res["df"],
                tariff=tariff,
                city=city,
                roof_area_sqft=roof_area_sqft,
                actual_bill_rs=actual_bill_rs,
                actual_kwh=actual_kwh,
                constants=constants,
            )
        except Exception as exc:
            st.error(f"Solar calculation error: {exc}")
            solar_yield, solar_eval = {}, {}

    audit_result = build_audit_result(
        shop_name=st.session_state.get("demo_choice") or st.session_state.get("business_type", ""),
        business_type=st.session_state.get("business_type", ""),
        city=city,
        tariff_label=f"{tariff.get('type')} (incl. {tariff.get('duty_pct', 0):.1f}% duty)",
        actual_bill_inr=actual_bill_rs,
        est_result=est_res,
        cal_result=cal_res,
        cost_result=cal_cost_res,
        waste_items=waste_items,
        schedule_result=schedule_comp,
        solar_eval=solar_eval,
        days_per_month=float(operating_days),
    )
    explain_meta = explain_with_metadata(audit_result)

    with tabs[5]:
        render_action_plan_tab(audit_result=audit_result, explain_meta=explain_meta)

    with tabs[6]:
        render_assumptions_tab(
            constants=constants,
            tariff=tariff,
            cal_result=cal_res,
            solar_yield=solar_yield,
            explain_meta=explain_meta,
        )


if __name__ == "__main__":
    main()
