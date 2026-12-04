"""WattWise — Transparent electricity audit & solar advisor for Indian shops.

Run from repository root:
    streamlit run ui/app.py
"""

from __future__ import annotations

import html
import json
import sys
from pathlib import Path
from typing import Any, Callable
import inspect

import pandas as pd
import streamlit as st

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from ai.explain import explain_with_metadata
from ai.ocr import extract_bill_data
from calc.schema import build_audit_bundle
from calc.solar import get_solar_yield

try:
    from ui import charts
except ImportError:
    import charts

DATA_DIR = _REPO_ROOT / "data"
TARIFFS_PATH = DATA_DIR / "tariffs.json"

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
    "Ventilation",
    "Signage",
    "IT & Billing",
    "Utility",
    "Kitchen",
    "Salon",
    "Motors & Appliances",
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

SAMPLE_PRESETS: dict[str, dict[str, Any]] = {
    "Neighborhood Kirana / Grocery (sample_shop.csv)": {
        "csv": "sample_shop.csv",
        "business_type": "Kirana / Grocery",
        "city": "Bengaluru",
        "bill_rs": 12400.0,
        "bill_kwh": 1559.0,
        "open_hour": 7,
        "close_hour": 22,
        "operating_days": 30,
        "roof_area_sqft": 320.0,
    },
    "Neighborhood Cafe / Bakery (sample_cafe.csv)": {
        "csv": "sample_cafe.csv",
        "business_type": "Bakery / Tea & Snacks Cafe",
        "city": "Pune",
        "bill_rs": 18200.0,
        "bill_kwh": 2165.0,
        "open_hour": 7,
        "close_hour": 22,
        "operating_days": 30,
        "roof_area_sqft": 400.0,
    },
    "Unisex Salon & Parlour (sample_salon.csv)": {
        "csv": "sample_salon.csv",
        "business_type": "Salon / Beauty Parlour",
        "city": "Jaipur",
        "bill_rs": 13500.0,
        "bill_kwh": 1587.0,
        "open_hour": 10,
        "close_hour": 21,
        "operating_days": 30,
        "roof_area_sqft": 280.0,
    },
}

CITY_COORDS: dict[str, tuple[float, float]] = {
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

CITY_SOLAR_YIELD_KWH_PER_KWP_DAY: dict[str, float] = {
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

DEFAULT_CONSTANTS: dict[str, float] = {
    "days_per_month": 30.0,
    "bldc_fan_cost_rs": 3200.0,
    "led_tube_cost_rs": 250.0,
    "timer_switch_cost_rs": 450.0,
    "roof_usable_factor": 0.75,
    "roof_sqm_per_kwp": 10.0,
    "solar_cost_per_kwp_rs": 55000.0,
    "battery_cost_per_kwh_rs": 15000.0,
    "battery_roundtrip_eff": 0.90,
    "net_metering_credit_ratio": 0.85,
    "tariff_escalation_pct": 5.0,
    "solar_degradation_pct": 0.5,
    "solar_om_pct": 1.0,
    "grid_co2_kg_per_kwh": 0.82,
}


def _esc(value: Any) -> str:
    """HTML-escape untrusted user or model strings before unsafe_allow_html rendering."""
    return html.escape("" if value is None else str(value), quote=True)


def _stretch_kwargs(fn: Callable[..., Any]) -> dict[str, Any]:
    """Return width='stretch' on modern Streamlit or use_container_width=True on older versions."""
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


@st.cache_data(show_spinner=False)
def load_tariffs_catalog() -> dict[str, Any]:
    """Load data/tariffs.json safely."""
    if not TARIFFS_PATH.is_file():
        return {}
    return json.loads(TARIFFS_PATH.read_text(encoding="utf-8"))


@st.cache_data(show_spinner=False)
def load_sample_csv(csv_filename: str) -> pd.DataFrame:
    """Load a sample shop CSV from data/ into canonical APPLIANCE_COLUMNS."""
    csv_path = DATA_DIR / csv_filename
    if not csv_path.is_file():
        raise FileNotFoundError(f"Sample CSV not found: {csv_path}")
    df = pd.read_csv(csv_path)
    return sanitize_appliances_df(df)


def sanitize_appliances_df(df: pd.DataFrame | None) -> pd.DataFrame:
    """Clean user-edited or CSV appliance DataFrame with numeric after_hours in hours."""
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

    return work.reset_index(drop=True)


def _to_engine_tariff(tariff: dict[str, Any]) -> dict[str, Any]:
    """Convert UI tariff controls into calc.consumption.parse_tariff format."""
    fixed = float(tariff.get("fixed_charge_rs", 0.0))
    if tariff.get("type") == "Time-of-Day (ToD)":
        return {
            "type": "tod",
            "peak_rate": float(tariff.get("peak_rate_rs", 8.35)),
            "off_peak_rate": float(tariff.get("normal_rate_rs", 7.10)),
            "fixed_charge": fixed,
        }
    return {
        "type": "flat",
        "rate": float(tariff.get("flat_rate_rs", 7.10)),
        "fixed_charge": fixed,
    }


def _apply_sample_preset(preset_name: str | None = None) -> None:
    """Load selected CSV sample preset into session state."""
    selected = preset_name or st.session_state.get("preset_choice", next(iter(SAMPLE_PRESETS.keys())))
    meta = SAMPLE_PRESETS[selected]
    st.session_state["business_type"] = meta["business_type"]
    st.session_state["city"] = meta["city"]
    st.session_state["bill_rs"] = float(meta["bill_rs"])
    st.session_state["bill_kwh"] = float(meta["bill_kwh"])
    st.session_state["open_hour"] = int(meta["open_hour"])
    st.session_state["close_hour"] = int(meta["close_hour"])
    st.session_state["operating_days"] = int(meta["operating_days"])
    st.session_state["roof_area_sqft"] = float(meta["roof_area_sqft"])
    st.session_state["base_appliances_df"] = load_sample_csv(meta["csv"])
    st.session_state["editor_version"] = st.session_state.get("editor_version", 0) + 1
    st.session_state["sched_days"] = int(meta["operating_days"])
    st.session_state.pop("solar_kwp_slider", None)
    st.session_state.pop("solar_batt_slider", None)


def _apply_tariff_benchmark(state_key: str, mode_choice: str) -> None:
    """Load approximate tariff rates from data/tariffs.json into session state."""
    catalog = load_tariffs_catalog()
    state_obj = catalog.get("states", {}).get(state_key, {})
    if not state_obj:
        return

    st.session_state["tariff_state_name"] = state_obj.get("state_name", state_key.title())
    st.session_state["tariff_utility"] = state_obj.get("utility", "")
    if mode_choice == "Time-of-Day (ToD)" and "tod" in state_obj:
        tod = state_obj["tod"]
        st.session_state["tariff_type"] = "Time-of-Day (ToD)"
        st.session_state["normal_rate_rs"] = float(tod.get("normal_rate_inr_per_kwh", tod.get("base_energy_inr_per_kwh", 7.10)))
        st.session_state["peak_rate_rs"] = float(tod.get("peak_rate_inr_per_kwh", 8.35))
        st.session_state["fixed_charge_rs"] = float(tod.get("fixed_charge_inr", 235.0))
        st.session_state["tariff_label"] = str(tod.get("label", "ToD Reference"))
    elif "flat" in state_obj:
        flat = state_obj["flat"]
        st.session_state["tariff_type"] = "Flat"
        st.session_state["flat_rate_rs"] = float(flat.get("energy_charge_inr_per_kwh", 7.10))
        st.session_state["fixed_charge_rs"] = float(flat.get("fixed_charge_inr", 235.0))
        st.session_state["tariff_label"] = str(flat.get("label", "Flat Commercial"))


def _clear_appliances() -> None:
    st.session_state["base_appliances_df"] = pd.DataFrame(
        [["LED Tube Lights", 18, 4, 12.0, 3.0, 0.0, "Lighting"]],
        columns=APPLIANCE_COLUMNS,
    )
    st.session_state["editor_version"] = st.session_state.get("editor_version", 0) + 1


def _reset_constants() -> None:
    for key, val in DEFAULT_CONSTANTS.items():
        st.session_state[f"const_{key}"] = val


def init_session_state() -> None:
    if "initialized" in st.session_state:
        return
    first_preset = next(iter(SAMPLE_PRESETS.keys()))
    st.session_state["preset_choice"] = first_preset
    st.session_state["editor_version"] = 0
    _apply_sample_preset(first_preset)
    _apply_tariff_benchmark("karnataka", "Flat")
    st.session_state.setdefault("duty_pct", 9.0)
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
        "flat_rate_rs": float(st.session_state.get("flat_rate_rs", 7.10)),
        "normal_rate_rs": float(st.session_state.get("normal_rate_rs", 7.10)),
        "peak_rate_rs": float(st.session_state.get("peak_rate_rs", 8.35)),
        "fixed_charge_rs": float(st.session_state.get("fixed_charge_rs", 235.0)),
        "duty_pct": float(st.session_state.get("duty_pct", 9.0)),
    }


def inject_mobile_css() -> None:
    st.markdown(
        """
        <style>
        .block-container {
            padding-top: 1.2rem;
            padding-bottom: 2.5rem;
            max-width: 900px;
        }
        .ww-hero {
            background: linear-gradient(135deg, #0F766E 0%, #115E59 100%);
            color: #FFFFFF;
            padding: 1rem 1.2rem;
            border-radius: 14px;
            margin-bottom: 0.9rem;
        }
        .ww-hero h1 { font-size: 1.45rem; margin: 0 0 0.25rem 0; color: #FFFFFF; }
        .ww-hero p { font-size: 0.92rem; margin: 0; opacity: 0.92; }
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


def render_setup_tab() -> pd.DataFrame:
    """Page 1: Shop profile, CSV sample loader, bill OCR, tariff benchmarks & appliance editor."""
    st.subheader("1. Shop Setup & Appliances")
    st.caption("Enter your shop details and electricity bill, or load a verified sample shop CSV from data/.")

    p_col1, p_col2 = st.columns([2, 1])
    with p_col1:
        st.selectbox(
            "Sample shop preset (CSV)",
            options=list(SAMPLE_PRESETS.keys()),
            key="preset_choice",
            label_visibility="collapsed",
        )
    with p_col2:
        st.button(
            "Load sample CSV",
            type="primary",
            on_click=_apply_sample_preset,
            **_stretch_kwargs(st.button),
        )

    # Bill photo OCR via ai/ocr.py
    with st.expander("Upload Electricity Bill Photo (Optional OCR)", expanded=False):
        uploaded_bill = st.file_uploader(
            "Upload PNG / JPG / WebP image of your electricity bill",
            type=["png", "jpg", "jpeg", "webp"],
            key="setup_bill_ocr",
        )
        if uploaded_bill is not None:
            ocr_res = extract_bill_data(uploaded_bill.getvalue())
            if ocr_res.get("error"):
                st.warning(str(ocr_res["error"]))
            else:
                for warn in ocr_res.get("warnings") or []:
                    st.info(str(warn))
                u_val = ocr_res.get("units_kwh")
                a_val = ocr_res.get("amount_inr")
                if u_val is not None or a_val is not None:
                    st.write(
                        f"Detected from bill ({ocr_res.get('confidence', 'low')} confidence): "
                        f"**{u_val if u_val is not None else '—'} kWh**, "
                        f"**{charts.format_inr(a_val) if a_val is not None else '—'}**"
                    )
                    if st.button("Apply Detected Bill Values", key="apply_ocr_btn"):
                        if u_val is not None:
                            st.session_state["bill_kwh"] = float(u_val)
                        if a_val is not None:
                            st.session_state["bill_rs"] = float(a_val)
                        st.rerun()

    c1, c2 = st.columns(2)
    with c1:
        st.selectbox("Shop / Business Type", BUSINESS_TYPES, key="business_type")
        st.number_input("Monthly Electricity Bill (₹)", min_value=0.0, step=100.0, format="%.0f", key="bill_rs")
        st.selectbox("City (for Solar Yield)", list(CITY_SOLAR_YIELD_KWH_PER_KWP_DAY.keys()), key="city")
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

    # Commercial tariff catalog from data/tariffs.json
    catalog = load_tariffs_catalog()
    states_map = catalog.get("states", {})
    if states_map:
        with st.expander("Reference Commercial Tariff Catalog (data/tariffs.json)", expanded=False):
            st.warning(
                "Approximate illustrative reference values only (unverified against your latest monthly bill). "
                "Verify rates against your actual utility bill."
            )
            tc1, tc2, tc3 = st.columns([1.4, 1.2, 1])
            state_keys = list(states_map.keys())
            sel_state = tc1.selectbox(
                "State / DISCOM",
                options=state_keys,
                format_func=lambda k: f"{states_map[k]['state_name']} — {states_map[k]['utility']}",
                index=state_keys.index("karnataka") if "karnataka" in state_keys else 0,
            )
            sel_mode = tc2.selectbox("Benchmark Type", options=["Flat", "Time-of-Day (ToD)"])
            if tc3.button("Apply Benchmark", **_stretch_kwargs(st.button)):
                _apply_tariff_benchmark(sel_state, sel_mode)
                st.rerun()

            chosen_state_obj = states_map.get(sel_state, {})
            if chosen_state_obj.get("statutory_levies_note"):
                st.caption(chosen_state_obj["statutory_levies_note"])
            for src in chosen_state_obj.get("sources", []):
                st.markdown(f"- Source: [{src['title']}]({src['url']})")

    st.radio("Electricity Tariff Structure", options=["Flat", "Time-of-Day (ToD)"], horizontal=True, key="tariff_type")
    if st.session_state["tariff_type"] == "Flat":
        t1, t2, t3 = st.columns(3)
        with t1:
            st.number_input("Energy Rate (₹/kWh)", min_value=0.5, max_value=30.0, step=0.10, key="flat_rate_rs")
        with t2:
            st.number_input("Fixed Charge (₹/mo)", min_value=0.0, max_value=10000.0, step=25.0, key="fixed_charge_rs")
        with t3:
            st.number_input("Electricity Duty / Tax (%)", min_value=0.0, max_value=30.0, step=0.5, key="duty_pct")
    else:
        t1, t2, t3, t4 = st.columns(4)
        with t1:
            st.number_input("Normal Rate (₹/kWh)", min_value=0.5, max_value=30.0, step=0.10, key="normal_rate_rs")
        with t2:
            st.number_input("Peak ToD Rate (₹/kWh)", min_value=0.5, max_value=35.0, step=0.10, key="peak_rate_rs")
        with t3:
            st.number_input("Fixed Charge (₹/mo)", min_value=0.0, max_value=10000.0, step=25.0, key="fixed_charge_rs")
        with t4:
            st.number_input("Duty / Tax (%)", min_value=0.0, max_value=30.0, step=0.5, key="duty_pct")

    st.markdown("---")
    hdr_col, clr_col = st.columns([3, 1])
    with hdr_col:
        st.markdown("#### Shop Appliances & Daily Usage")
        st.caption("Edit watts, quantity, total hours/day, peak hours, and after-hours (hours left on after closing).")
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


def render_money_tab(audit: dict[str, Any], df: pd.DataFrame, actual_bill_rs: float) -> None:
    st.subheader("2. Where Your Money Goes")
    est_kwh = float(audit.get("estimated_kwh", 0.0))
    act_kwh = float(audit.get("monthly_kwh", 0.0))
    gap_kwh = float(audit.get("gap_kwh", 0.0))
    gap_pct = float(audit.get("gap_pct", 0.0))
    est_rs = float(audit.get("estimated_bill_inr", 0.0))

    k1, k2, k3 = st.columns(3)
    k1.metric("Your Actual Bill", charts.format_inr(actual_bill_rs), f"{act_kwh:.0f} kWh")
    k2.metric("Tariff Model Estimate", charts.format_inr(est_rs), f"{est_kwh:.0f} kWh uncalibrated")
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
        charts.bill_gap_chart(estimated_kwh=est_kwh, actual_kwh=act_kwh, estimated_rs=est_rs, actual_rs=actual_bill_rs),
        key="chart_bill_gap",
    )
    _render_chart(charts.appliance_breakdown_bar(df), key="chart_appliance_bar")

    with st.expander("See appliance-by-appliance table"):
        if not df.empty:
            cols = [c for c in ("name", "category", "watts", "qty", "hours_per_day", "after_hours", "monthly_kwh", "monthly_cost_rs", "share_pct") if c in df.columns]
            display_df = df[cols].copy()
            for rnd_col, dec in (("monthly_kwh", 1), ("monthly_cost_rs", 0), ("share_pct", 1)):
                if rnd_col in display_df.columns:
                    display_df[rnd_col] = display_df[rnd_col].round(dec)
            _render_dataframe(display_df)
        else:
            st.write("No appliances entered yet.")


def render_waste_tab(waste_items: list[dict[str, Any]], actual_bill_rs: float) -> None:
    st.subheader("3. Waste Found")
    total_waste_rs = sum(float(w.get("monthly_savings_rs", 0.0) or 0.0) for w in waste_items)
    total_waste_kwh = sum(float(w.get("waste_kwh_month", 0.0) or 0.0) for w in waste_items)
    bill_share = (total_waste_rs / actual_bill_rs * 100.0) if actual_bill_rs > 0 else 0.0

    k1, k2, k3 = st.columns(3)
    k1.metric("Total Recoverable Waste", f"{charts.format_inr(total_waste_rs)}/mo")
    k2.metric("Annual Savings Opportunity", f"{charts.format_inr(total_waste_rs * 12)}/yr")
    k3.metric("Share of Monthly Bill", f"{bill_share:.1f}%", f"{total_waste_kwh:.1f} kWh/mo")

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
                    <span class="{badge_cls}">#{idx} · {_esc(sev)}</span>
                    <span class="ww-badge ww-badge-teal">{_esc(item.get("category", "Waste"))}</span>
                </div>
                <div style="font-size:1.03rem;font-weight:700;margin:0.3rem 0 0.2rem 0;">
                    {_esc(item.get("title", "Electricity waste"))}
                </div>
                <div style="font-size:1.1rem;font-weight:700;color:#0F766E;">
                    Save {charts.format_inr(sav_mo)}/month <span style="font-size:0.86rem;font-weight:500;color:#64748B;">({charts.format_inr(sav_yr)}/yr · {_esc(pb_text)})</span>
                </div>
                <div style="font-size:0.9rem;margin-top:0.35rem;">
                    <b>Fix:</b> {_esc(item.get("fix_action", item.get("fix", "")))}
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        formula = str(item.get("formula", "")).strip()
        if formula:
            with st.expander(f"Formula for #{idx} ({charts.format_inr(sav_mo)}/mo)"):
                st.code(formula, language="text")


def render_schedule_controls(baseline_df: pd.DataFrame, tariff: dict[str, Any], operating_days: int) -> tuple[pd.DataFrame | None, int]:
    """Render schedule sliders and build proposed_df without running duplicate engines."""
    if baseline_df.empty:
        return None, operating_days

    s1, s2 = st.columns(2)
    with s1:
        cut_after_pct = st.slider(
            "Cut after-hours waste (lights, signage, fans, AC left on after closing)",
            0, 100, 90, 10, format="%d%%", key="sched_cut_after_pct",
        )
        ac_delta_hrs = st.slider(
            "Adjust Cooling / AC daily hours",
            -4.0, 2.0, -1.0, 0.5, format="%+.1f h/day", key="sched_ac_delta_hrs",
        )
    with s2:
        shift_peak_pct = st.slider(
            "Shift heavy motor/batch loads out of Peak ToD hours",
            0, 100, 80 if tariff.get("type") == "Time-of-Day (ToD)" else 0, 10,
            format="%d%%", key="sched_shift_peak_pct",
            disabled=(tariff.get("type") != "Time-of-Day (ToD)"),
        )
        st.session_state["sched_days"] = max(1, min(31, int(st.session_state.get("sched_days", operating_days))))
        new_days = st.slider("Operating days per month", 1, 31, step=1, key="sched_days")

    proposed_df = baseline_df.copy()
    cat_lower = proposed_df["category"].astype(str).str.lower()
    non_ref = cat_lower != "refrigeration"
    after_cut = proposed_df.loc[non_ref, "after_hours"] * (cut_after_pct / 100.0)
    proposed_df.loc[non_ref, "after_hours"] = (proposed_df.loc[non_ref, "after_hours"] - after_cut).clip(lower=0.0)
    proposed_df.loc[non_ref, "hours_per_day"] = (proposed_df.loc[non_ref, "hours_per_day"] - after_cut).clip(lower=0.0)

    ac_mask = cat_lower.str.contains("cool") | cat_lower.eq("ac")
    if ac_mask.any() and ac_delta_hrs != 0.0:
        proposed_df.loc[ac_mask, "hours_per_day"] = (proposed_df.loc[ac_mask, "hours_per_day"] + ac_delta_hrs).clip(0.0, 24.0)
        if ac_delta_hrs < 0:
            proposed_df.loc[ac_mask, "peak_hours"] = (proposed_df.loc[ac_mask, "peak_hours"] + ac_delta_hrs * 0.5).clip(lower=0.0)

    if shift_peak_pct > 0:
        shift_mask = cat_lower.isin(["motors & appliances", "utility", "motor", "other"])
        proposed_df.loc[shift_mask, "peak_hours"] = (
            proposed_df.loc[shift_mask, "peak_hours"] * (1.0 - shift_peak_pct / 100.0)
        ).clip(lower=0.0)

    proposed_df["peak_hours"] = proposed_df[["peak_hours", "hours_per_day"]].min(axis=1)
    proposed_df["after_hours"] = proposed_df[["after_hours", "hours_per_day"]].min(axis=1)
    return proposed_df, int(new_days)


def render_schedule_results(comp: dict[str, Any], breakdown: pd.DataFrame) -> None:
    if not comp:
        st.info("Add appliances in Setup to simulate schedule changes.")
        return

    m1, m2, m3 = st.columns(3)
    m1.metric("Before (Est. Bill)", charts.format_inr(comp.get("current_cost_inr", 0)), f"{comp.get('before_kwh', 0):.0f} kWh")
    m2.metric("After (New Schedule)", charts.format_inr(comp.get("optimized_cost_inr", 0)), f"{comp.get('after_kwh', 0):.0f} kWh")
    m3.metric("Schedule Savings", f"{charts.format_inr(comp.get('monthly_savings_inr', 0))}/mo", f"{comp.get('savings_pct', 0):.1f}% cut")

    chart_metric = st.radio("Chart units", ["₹ / month", "kWh / month"], horizontal=True, key="sched_metric")
    _render_chart(
        charts.schedule_before_after_chart(breakdown, metric="cost" if chart_metric.startswith("₹") else "kwh"),
        key="chart_schedule_compare",
    )
    with st.expander("See appliance-level schedule impact & formula"):
        if not breakdown.empty:
            disp = breakdown.copy()
            for col in ("before_kwh", "after_kwh", "before_rs", "after_rs", "savings_rs"):
                if col in disp.columns:
                    disp[col] = disp[col].round(1 if "kwh" in col else 0)
            _render_dataframe(disp)
        st.code(str(comp.get("formula", "")), language="text")


def render_solar_results(audit: dict[str, Any], cases_df: pd.DataFrame, curve_df: pd.DataFrame, city: str, roof_area_sqft: float, constants: dict[str, float]) -> None:
    sol = audit.get("solar", {})
    yield_day = float(sol.get("solar_yield_kwh_per_kwp_day", 4.6))
    max_kwp = float(sol.get("roof_cap_kwp", 0.0))
    usable_sqm = float(roof_area_sqft) * 0.092903 * float(constants["roof_usable_factor"])

    y1, y2, y3 = st.columns(3)
    y1.metric(f"{city} Solar Yield", f"{yield_day:.2f} kWh/kWp/d", str(sol.get("yield_source", "")))
    y2.metric("Usable Roof Area", f"{usable_sqm:.1f} m²")
    y3.metric("Max Roof Capacity", f"{max_kwp:.1f} kWp")

    if isinstance(cases_df, pd.DataFrame) and not cases_df.empty:
        cols = st.columns(min(3, len(cases_df)))
        for idx, (_, row) in enumerate(cases_df.iterrows()):
            with cols[idx % len(cols)]:
                pb_yrs = float(row.get("payback_years", 0.0) or 0.0)
                capex = float(row.get("capex_rs", 0.0) or 0.0)
                sav = float(row.get("monthly_savings_rs", 0.0) or 0.0)
                new_bill = float(row.get("new_monthly_bill_rs", 0.0) or 0.0)
                pb_disp = "—" if capex <= 0 else (">15 yrs" if pb_yrs <= 0 else f"{pb_yrs:.1f} yrs ({pb_yrs * 12:.0f} mo)")
                st.markdown(
                    f"""
                    <div class="ww-card">
                        <div style="font-weight:700;font-size:0.98rem;">{_esc(row.get("case_name", "Case"))}</div>
                        <div style="font-size:0.84rem;color:#64748B;">
                            {float(row.get("system_kwp", 0.0)):.1f} kWp solar · {float(row.get("battery_kwh", 0.0)):.1f} kWh batt
                        </div>
                        <div style="margin-top:0.4rem;"><b>New Bill:</b> {charts.format_inr(new_bill)}/mo</div>
                        <div style="color:#0F766E;"><b>Saves:</b> {charts.format_inr(sav)}/mo</div>
                        <div><b>Cost:</b> {charts.format_inr(capex)}</div>
                        <div><b>Payback:</b> {_esc(pb_disp)}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

    _render_chart(charts.solar_three_case_chart(cases_df), key="chart_solar_3case")
    _render_chart(charts.solar_payback_curve_chart(curve_df), key="chart_solar_payback")
    with st.expander("Solar sizing & payback formulas"):
        st.code(str(audit.get("formulas", {}).get("solar_sizing", "")) + "\n\n" + str(sol.get("formula", "")), language="text")


def render_action_plan_tab(audit: dict[str, Any], explain_meta: dict[str, Any]) -> None:
    st.subheader("6. Your Prioritized Action Plan")
    source_tag = (
        f"Gemini AI ({explain_meta.get('model')})"
        if explain_meta.get("source") == "gemini"
        else f"Deterministic Template ({explain_meta.get('fallback_reason') or 'offline'})"
    )
    st.caption(f"Explanation source: `{source_tag}` — strictly grounded in `calc/` outputs.")
    st.success(str(explain_meta.get("text", "")))

    actions = list(audit.get("actions") or [])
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
        action_text = str(act.get("action", act.get("title", "Action"))).strip()
        headline = f"Do {action_text}, save {charts.format_inr(sav_mo)}/month, payback {pb_str}"
        whatsapp_lines.append(f"{rank}. {headline}")

        st.markdown(
            f"""
            <div class="ww-card">
                <div>
                    <span class="ww-badge ww-badge-teal">Priority #{rank}</span>
                    <span class="ww-badge ww-badge-low">{_esc(act.get("category", "Action"))}</span>
                </div>
                <div style="font-size:1.02rem;font-weight:700;margin:0.35rem 0;">
                    {_esc(headline)}
                </div>
                <div style="font-size:0.89rem;color:#475569;">
                    {_esc(act.get("why", ""))}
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


def render_assumptions_tab(audit: dict[str, Any]) -> None:
    st.subheader("7. Assumptions & Transparent Formulas")
    st.caption("Single deterministic engine (`calc/`). Every ₹ and kWh value uses these explicit formulas.")

    formulas = audit.get("formulas", {})
    for label, text in formulas.items():
        st.markdown(f"**{label.replace('_', ' ').title()}**")
        st.code(str(text), language="text")

    st.markdown("---")
    hdr, rst = st.columns([3, 1])
    with hdr:
        st.markdown("#### Editable Engineering & Financial Constants")
    with rst:
        st.button("Reset defaults", on_click=_reset_constants, **_stretch_kwargs(st.button))

    c1, c2 = st.columns(2)
    with c1:
        st.number_input("Days per month", min_value=20.0, max_value=31.0, step=1.0, key="const_days_per_month")
        st.number_input("BLDC fan replacement cost (₹/fan)", min_value=1500.0, max_value=8000.0, step=100.0, key="const_bldc_fan_cost_rs")
        st.number_input("LED tube cost (₹/tube)", min_value=100.0, max_value=1000.0, step=25.0, key="const_led_tube_cost_rs")
        st.number_input("Closing timer switch cost (₹)", min_value=0.0, max_value=3000.0, step=50.0, key="const_timer_switch_cost_rs")
        st.number_input("Usable roof fraction (0–1)", min_value=0.3, max_value=1.0, step=0.05, key="const_roof_usable_factor")
        st.number_input("Roof area required per kWp (m²)", min_value=6.0, max_value=15.0, step=0.5, key="const_roof_sqm_per_kwp")
    with c2:
        st.number_input("Solar capex (₹ per kWp)", min_value=35000.0, max_value=95000.0, step=1000.0, key="const_solar_cost_per_kwp_rs")
        st.number_input("LFP battery capex (₹ per kWh)", min_value=8000.0, max_value=35000.0, step=500.0, key="const_battery_cost_per_kwh_rs")
        st.number_input("Net-metering export credit ratio (0–1)", min_value=0.2, max_value=1.0, step=0.05, key="const_net_metering_credit_ratio")
        st.number_input("Annual grid tariff escalation (%)", min_value=0.0, max_value=15.0, step=0.5, key="const_tariff_escalation_pct")
        st.number_input("Annual solar degradation (%)", min_value=0.0, max_value=2.0, step=0.1, key="const_solar_degradation_pct")
        st.number_input("Annual solar O&M (% of capex)", min_value=0.0, max_value=5.0, step=0.25, key="const_solar_om_pct")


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

    tabs = st.tabs([
        "1. Setup",
        "2. Money Flow",
        "3. Waste Found",
        "4. Schedule",
        "5. Solar & Battery",
        "6. Action Plan",
        "7. Formulas",
    ])

    with tabs[0]:
        appliances_df = render_setup_tab()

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

    with tabs[3]:
        st.subheader("4. Schedule What-If Simulator")
        st.caption("Test changing shop hours, cutting closed-hours waste, and shifting heavy work off peak tariff.")
        proposed_df, sched_days = render_schedule_controls(appliances_df, tariff, operating_days)

    with tabs[4]:
        st.subheader("5. Solar & Battery Advisor")
        lat, lon = CITY_COORDS.get(city, (12.9716, 77.5946))
        fallback_city_yield = float(CITY_SOLAR_YIELD_KWH_PER_KWP_DAY.get(city, 4.6))
        yield_info = get_solar_yield(
            lat,
            lon,
            fallback_yield_kwh_per_kwp_day=fallback_city_yield,
            timeout_s=3.0,
        )
        yield_day = float(yield_info["yield_kwh_per_kwp_day"])
        yield_source = str(yield_info["source"])

        usable_sqm = max(0.0, float(roof_area_sqft) * 0.092903 * float(constants["roof_usable_factor"]))
        slider_max_kwp = max(1.0, round(usable_sqm / float(constants["roof_sqm_per_kwp"]), 1))
        sc1, sc2 = st.columns(2)
        with sc1:
            st.session_state["solar_kwp_slider"] = max(
                0.5, min(slider_max_kwp, float(st.session_state.get("solar_kwp_slider", min(3.0, slider_max_kwp))))
            )
            custom_kwp = st.slider("Solar System Size (kWp)", 0.5, slider_max_kwp, step=0.5, key="solar_kwp_slider")
        with sc2:
            st.session_state["solar_batt_slider"] = max(
                1.0, min(20.0, float(st.session_state.get("solar_batt_slider", round(custom_kwp * 2.0, 1))))
            )
            custom_batt = st.slider("Battery Size for Case 3 (kWh)", 1.0, 20.0, step=0.5, key="solar_batt_slider")

    try:
        bundle = build_audit_bundle(
            appliances_df=appliances_df,
            actual_bill_inr=actual_bill_rs,
            actual_kwh=actual_kwh,
            tariff=engine_tariff,
            days_per_month=operating_days,
            operating_hours=shop_open_hrs,
            duty_pct=float(tariff.get("duty_pct", 0.0)),
            city=city,
            state=str(st.session_state.get("tariff_state_name", "")),
            tariff_label=str(st.session_state.get("tariff_label", tariff.get("type", "Flat"))),
            shop_name=str(st.session_state.get("business_type", "My Shop")),
            roof_area_sqft=roof_area_sqft,
            solar_yield_kwh_per_kwp_day=yield_day,
            solar_yield_source=yield_source,
            solar_kwp_override=custom_kwp,
            battery_kwh_override=custom_batt,
            solar_cost_per_kw=float(constants["solar_cost_per_kwp_rs"]),
            battery_cost_per_kwh=float(constants["battery_cost_per_kwh_rs"]),
            area_per_kw_m2=float(constants["roof_sqm_per_kwp"]),
            roof_usable_factor=float(constants["roof_usable_factor"]),
            degradation_rate=float(constants["solar_degradation_pct"]) / 100.0,
            co2_factor_kg_per_kwh=float(constants["grid_co2_kg_per_kwh"]),
            battery_efficiency=float(constants["battery_roundtrip_eff"]),
            export_credit_ratio=float(constants["net_metering_credit_ratio"]),
            tariff_escalation_rate=float(constants["tariff_escalation_pct"]) / 100.0,
            annual_om_cost_pct=float(constants["solar_om_pct"]) / 100.0,
            action_costs=constants,
            schedule_proposed_df=proposed_df,
            schedule_days_per_month=sched_days,
        )
    except Exception as exc:
        st.error(f"Calculation error in WattWise engine: {exc}")
        return

    audit = bundle["audit"]
    frames = bundle["frames"]

    with tabs[1]:
        render_money_tab(audit=audit, df=frames["appliances_df"], actual_bill_rs=actual_bill_rs)
    with tabs[2]:
        render_waste_tab(waste_items=audit["waste_items"], actual_bill_rs=actual_bill_rs)
    with tabs[3]:
        render_schedule_results(comp=audit["schedule_comparison"], breakdown=frames["schedule_breakdown_df"])
    with tabs[4]:
        render_solar_results(
            audit=audit,
            cases_df=frames["solar_cases_df"],
            curve_df=frames["solar_curve_df"],
            city=city,
            roof_area_sqft=roof_area_sqft,
            constants=constants,
        )
    with tabs[5]:
        explain_meta = explain_with_metadata(audit)
        render_action_plan_tab(audit=audit, explain_meta=explain_meta)
    with tabs[6]:
        render_assumptions_tab(audit=audit)


if __name__ == "__main__":
    main()
