"""Shop Owner Portal view for WattWise."""

from __future__ import annotations

import hashlib
import html
import json
import os
from types import SimpleNamespace
from typing import Any

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from ai.explain import explain_with_metadata
from ai.ocr import extract_bill_data
from auth import logout_user
from calc.catalog import (
    MAX_UPLOAD_BYTES,
    load_sample_presets,
    load_tariffs_catalog,
    sanitize_spreadsheet_text,
)
from calc.consumption import validate_appliance_df
from calc.tariffs import list_karnataka_districts, resolve_escom_for_district
from calculations import compute_shop_analytics, run_schedule_comparison
from chatbot import ask_energy_advisor_with_metadata, get_ai_provider_label
from database import (
    get_appliance_presets,
    get_city_solar_yields,
    get_shop_data,
    replace_appliances,
    save_shop_profile,
)
from theme import (
    esc,
    get_palette,
    kpi_card_html,
    render_theme_toggle,
    section_header_html,
    sidebar_profile_html,
)


def _bump_cache() -> None:
    st.session_state["cache_epoch"] = int(st.session_state.get("cache_epoch", 0)) + 1


def run_bill_ocr(file_or_bytes: Any) -> dict[str, Any]:
    """Run bill photo OCR safely with size bounds and optional Gemini Vision fallback."""
    if file_or_bytes is None:
        return {"units_kwh": None, "amount_inr": None, "error": "No file provided.", "warnings": []}

    raw_bytes: bytes | None = None
    if isinstance(file_or_bytes, (bytes, bytearray)):
        raw_bytes = bytes(file_or_bytes)
    elif hasattr(file_or_bytes, "size") and isinstance(file_or_bytes.size, int):
        if file_or_bytes.size > MAX_UPLOAD_BYTES:
            return {"units_kwh": None, "amount_inr": None, "error": "Uploaded bill image exceeds 5 MB limit.", "warnings": []}

    if raw_bytes is not None and len(raw_bytes) > MAX_UPLOAD_BYTES:
        return {"units_kwh": None, "amount_inr": None, "error": "Uploaded bill image exceeds 5 MB limit.", "warnings": []}

    tesseract_cmd = os.getenv("TESSERACT_CMD") or None
    return extract_bill_data(file_or_bytes, tesseract_cmd=tesseract_cmd, allow_gemini_fallback=True)


def _section_header_html(icon_key: str, title: str, subtitle: str) -> str:
    return section_header_html(icon_key, title, subtitle)


def _kpi_card(label: str, value: str, delta: str = "", tone: str = "default", accent: str = "cerulean") -> str:
    return kpi_card_html(label, value, delta=delta, tone=tone, accent=accent)


def _sidebar_profile_html(display_name: str, meta_text: str) -> str:
    return sidebar_profile_html("WattWise", display_name, meta_text)


@st.cache_data(ttl=120, show_spinner=False)
def _load_shop_bundle(user_id: int, cache_epoch: int) -> dict[str, Any] | None:
    """Load DB state and compute analytics once per edit/epoch."""
    _ = cache_epoch
    user, profile, appliances = get_shop_data(user_id)
    if user is None or profile is None:
        return None

    cities_list = get_city_solar_yields()
    presets = get_appliance_presets()
    city_yield_map = {c["city"]: c for c in cities_list}
    analytics = compute_shop_analytics(user, profile, appliances, city_yield_map)

    user_snap = SimpleNamespace(
        id=user.id,
        username=user.username,
        role=user.role,
        shop_name=user.shop_name,
        city=user.city,
    )
    profile_snap = SimpleNamespace(
        user_id=profile.user_id,
        business_type=profile.business_type,
        monthly_bill=float(profile.monthly_bill),
        monthly_units=float(profile.monthly_units),
        roof_area_sqft=float(profile.roof_area_sqft),
        operating_days=int(profile.operating_days),
        open_hour=int(profile.open_hour),
        close_hour=int(profile.close_hour),
        tariff_type=profile.tariff_type,
        normal_rate=float(profile.normal_rate),
        peak_rate=float(profile.peak_rate),
        fixed_charge=float(profile.fixed_charge),
        duty_tax_pct=float(profile.duty_tax_pct),
        district=str(getattr(profile, "district", "Bengaluru Urban") or "Bengaluru Urban"),
        escom=str(getattr(profile, "escom", "BESCOM") or "BESCOM"),
        sanctioned_load_kw=float(getattr(profile, "sanctioned_load_kw", 5.0) or 5.0),
        billing_month=str(getattr(profile, "billing_month", "2026-11") or "2026-11"),
        fppca_rate=float(getattr(profile, "fppca_rate", 0.0) or 0.0),
        other_adjustments_rs=float(getattr(profile, "other_adjustments_rs", 0.0) or 0.0),
    )
    app_list = [
        SimpleNamespace(
            name=a.name,
            watts=float(a.watts),
            quantity=int(a.quantity),
            daily_hours=float(a.daily_hours),
            peak_hours=float(a.peak_hours),
            after_hours=0.0 if isinstance(a.after_hours, bool) else float(a.after_hours or 0.0),
            category=a.category or "other",
        )
        for a in appliances
    ]
    return {
        "user": user_snap,
        "profile": profile_snap,
        "appliances": app_list,
        "cities_list": cities_list,
        "presets": presets,
        "analytics": analytics,
    }


def _svg_header(icon_key: str, title: str, subtitle: str) -> None:
    st.markdown(_section_header_html(icon_key, title, subtitle), unsafe_allow_html=True)


def render_shop_portal(auth_user: dict[str, Any]) -> None:
    """Render the full Shop Owner Portal with sidebar, pill navigation, and AI Advisor."""
    epoch = int(st.session_state.get("cache_epoch", 0))
    try:
        bundle = _load_shop_bundle(int(auth_user["id"]), epoch)
    except Exception as exc:
        st.error(f"Calculation or data validation error: {exc}")
        bundle = None

    if bundle is None:
        st.error("Unable to load shop profile from database.")
        if st.button("Return to Login"):
            logout_user()
            st.rerun()
        return

    user = bundle["user"]
    profile = bundle["profile"]
    appliances = bundle["appliances"]
    cities_list = bundle["cities_list"]
    presets = bundle["presets"]
    analytics = bundle["analytics"]
    p = get_palette()

    with st.sidebar:
        st.markdown(
            _sidebar_profile_html(user.shop_name, f"{profile.business_type} • {user.city}"),
            unsafe_allow_html=True,
        )

        render_theme_toggle(key="theme_toggle_shop")
        st.write("")

        st.markdown("##### Live Shop Snapshot")
        s1, s2 = st.columns(2)
        s1.metric("Monthly Bill", f"₹{profile.monthly_bill:,.0f}")
        s2.metric("Units", f"{profile.monthly_units:,.0f} kWh")
        s3, s4 = st.columns(2)
        s3.metric("Connected Load", f"{analytics['connected_load_kw']:.2f} kW")
        s4.metric("Waste Found", f"₹{analytics['total_waste_rs']:,.0f}/mo")

        st.divider()
        st.caption(f"Signed in as `{user.username}` (`{user.role}`)")
        if st.button("Logout", use_container_width=True):
            logout_user()
            st.rerun()

    pages = [
        "Money Flow",
        "Waste Found",
        "Schedule Tweaks",
        "Solar & Battery",
        "Action Plan",
        "My Shop & Appliances",
        "AI Energy Advisor",
    ]
    active_page = st.radio(
        "Shop Navigation",
        options=pages,
        horizontal=True,
        label_visibility="collapsed",
        key="shop_nav_page",
    )

    if active_page == "Money Flow":
        _render_money_flow(profile, analytics, p)
    elif active_page == "Waste Found":
        _render_waste_found(profile, analytics)
    elif active_page == "Schedule Tweaks":
        _render_schedule_tweaks(analytics, p)
    elif active_page == "Solar & Battery":
        _render_solar_battery(user, analytics, p)
    elif active_page == "Action Plan":
        _render_action_plan(analytics)
    elif active_page == "My Shop & Appliances":
        _render_shop_editor(user, profile, appliances, cities_list, presets)
    elif active_page == "AI Energy Advisor":
        _render_ai_advisor(auth_user, profile, analytics)


def _render_money_flow(profile: Any, analytics: dict[str, Any], p: dict[str, str]) -> None:
    _svg_header(
        "money",
        "Money Flow & Consumption Breakdown",
        "Calibrated appliance-level energy & rupee cost matched to your actual utility bill.",
    )

    cost_res = analytics["cost_res"]
    k1, k2, k3, k4 = st.columns(4)
    k1.markdown(_kpi_card("Actual Monthly Bill", f"₹{profile.monthly_bill:,.0f}", f"{profile.monthly_units:,.0f} kWh billed"), unsafe_allow_html=True)
    k2.markdown(_kpi_card("Effective Rate", f"₹{analytics['effective_rate']:.2f}/kWh", f"Tariff: {profile.tariff_type.upper()}"), unsafe_allow_html=True)
    k3.markdown(_kpi_card("Calibration Factor", f"{analytics['scaling_factor']:.2f}x", f"Bill gap: {analytics['gap_pct']:+.1f}%", accent="rose"), unsafe_allow_html=True)
    k4.markdown(_kpi_card("Duty & Fixed Charges", f"₹{cost_res['fixed_charge'] + analytics['duty_tax_inr']:,.0f}", f"Fixed ₹{cost_res['fixed_charge']:.0f} + {profile.duty_tax_pct:.1f}% tax"), unsafe_allow_html=True)

    st.write("")
    ka_bill = analytics.get("karnataka_bill")
    if ka_bill is not None:
        st.markdown(
            f"**{ka_bill['escom']} LT-3(a) Commercial ({ka_bill['district']}, {ka_bill['billing_month']}, {ka_bill['financial_year']})** · "
            "No ToD for LT-3(a) · No Gruha Jyothi for shops"
        )
        ka_rows = [
            {
                "Bill Component": item["label"],
                "Rate / Basis": item["rate_display"],
                "Amount (₹)": item["amount_rs"],
                "Verification": item["verification_status"].upper(),
                "Formula": item["formula"],
            }
            for item in ka_bill["line_items"]
        ]
        st.dataframe(pd.DataFrame(ka_rows), use_container_width=True, hide_index=True)

    cal_df = analytics["calibrated_df"]
    if cal_df.empty:
        st.info("Add appliances or load a CSV template in **My Shop & Appliances** to view your consumption breakdown.")
        return

    chart_colors = [p["cerulean"], p["neon_rose"], "#38BDF8", "#FB7185", "#10B981", "#A855F7"]
    c1, c2 = st.columns([1.2, 1])
    with c1:
        sorted_df = cal_df.sort_values(by="cost_month", ascending=True)
        fig_bar = px.bar(
            sorted_df,
            x="cost_month",
            y="name",
            orientation="h",
            color="category",
            title="Monthly Cost by Appliance (₹)",
            labels={"cost_month": "Monthly Cost (₹)", "name": ""},
            template=p["plotly_template"],
            color_discrete_sequence=chart_colors,
        )
        fig_bar.update_layout(
            plot_bgcolor="rgba(0,0,0,0)",
            paper_bgcolor="rgba(0,0,0,0)",
            font=dict(color=p["text"]),
            margin=dict(l=10, r=10, t=42, b=10),
            legend_title_text="Category",
            height=350,
        )
        st.plotly_chart(fig_bar, use_container_width=True)

    with c2:
        cat_df = cal_df.groupby("category", as_index=False)["cost_month"].sum()
        fig_pie = px.pie(
            cat_df,
            names="category",
            values="cost_month",
            hole=0.52,
            title="Share of Energy Spend by Category",
            template=p["plotly_template"],
            color_discrete_sequence=chart_colors,
        )
        fig_pie.update_layout(
            plot_bgcolor="rgba(0,0,0,0)",
            paper_bgcolor="rgba(0,0,0,0)",
            font=dict(color=p["text"]),
            margin=dict(l=10, r=10, t=42, b=10),
            height=350,
        )
        st.plotly_chart(fig_pie, use_container_width=True)

    display_cols = ["name", "category", "watts", "qty", "hours_per_day", "after_hours", "kwh_month", "peak_kwh", "cost_month"]
    st.dataframe(
        cal_df[display_cols],
        use_container_width=True,
        hide_index=True,
        column_config={
            "name": "Appliance",
            "category": "Category",
            "watts": st.column_config.NumberColumn("Watts", format="%.0f W"),
            "qty": st.column_config.NumberColumn("Qty", format="%d"),
            "hours_per_day": st.column_config.NumberColumn("Hrs/Day", format="%.1f h"),
            "after_hours": st.column_config.NumberColumn("After-Hrs/Day", format="%.1f h"),
            "kwh_month": st.column_config.NumberColumn("Calibrated kWh/Mo", format="%.1f"),
            "peak_kwh": st.column_config.NumberColumn("Peak kWh/Mo", format="%.1f"),
            "cost_month": st.column_config.NumberColumn("Est. Cost (₹/Mo)", format="₹%,.0f"),
        },
    )

    with st.expander("Formula & Calibration Transparency"):
        st.code(cost_res["formula"], language="text")


def _render_waste_found(profile: Any, analytics: dict[str, Any]) -> None:
    _svg_header(
        "waste",
        "Energy Waste & Leakages Detected",
        "Automated audit of after-hours usage, peak-tariff exposure, and legacy equipment inefficiency.",
    )

    waste_items = analytics["waste_items"]
    bill_pct = (analytics["total_waste_rs"] / max(1.0, profile.monthly_bill)) * 100.0 if profile.monthly_bill > 0 else 0.0
    k1, k2, k3 = st.columns(3)
    k1.markdown(_kpi_card("Monthly Waste Found", f"₹{analytics['total_waste_rs']:,.0f}/mo", f"{bill_pct:.1f}% of monthly bill", "warning", accent="rose"), unsafe_allow_html=True)
    k2.markdown(_kpi_card("Wasted Energy", f"{analytics['total_waste_kwh']:.1f} kWh/mo", f"₹{analytics['total_waste_rs']*12:,.0f}/year potential savings", "positive"), unsafe_allow_html=True)
    k3.markdown(_kpi_card("After-Hours Leakage", f"₹{analytics['after_hours_waste_rs']:,.0f}/mo", f"Outside {profile.open_hour:02d}:00–{profile.close_hour:02d}:00", "warning", accent="rose"), unsafe_allow_html=True)

    st.write("")
    if not waste_items:
        st.success("No major energy waste rules triggered for your current appliance schedule.")
        return

    for idx, item in enumerate(waste_items, start=1):
        with st.container(border=True):
            c1, c2, c3 = st.columns([2.2, 1.5, 1])
            with c1:
                st.markdown(f"**{idx}. {item['appliance']}** — `{item['issue']}`")
                st.write(item["fix"])
            with c2:
                st.metric("Monthly Loss", f"₹{item['rupees_per_month']:,.0f}/mo", f"{item['kwh_wasted']:.1f} kWh")
            with c3:
                st.metric("Annual Impact", f"₹{item['rupees_per_month']*12:,.0f}/yr")
            with st.expander("View exact calculation"):
                st.code(item["formula"], language="text")


@st.fragment
def _render_schedule_tweaks(analytics: dict[str, Any], p: dict[str, str]) -> None:
    _svg_header(
        "clock",
        "Schedule Optimization Simulator",
        "Test shifting peak-hour loads or reducing after-hours runtime without altering your saved inventory.",
    )

    raw_df = analytics["raw_df"]
    if raw_df.empty:
        st.info("Add appliances in **My Shop & Appliances** to simulate schedule changes.")
        return

    st.caption("Adjust `hours_per_day`, `peak_hours`, or `after_hours` below to preview instant monthly savings:")
    edited_df = st.data_editor(
        raw_df[["name", "watts", "qty", "hours_per_day", "peak_hours", "after_hours", "category"]],
        disabled=["name", "watts", "qty", "category"],
        use_container_width=True,
        hide_index=True,
        key="schedule_sim_editor",
    )

    safe_after = edited_df.copy()
    safe_after["hours_per_day"] = pd.to_numeric(safe_after["hours_per_day"], errors="coerce").fillna(0.0).clip(lower=0.0, upper=24.0)
    safe_after["peak_hours"] = pd.to_numeric(safe_after["peak_hours"], errors="coerce").fillna(0.0)
    safe_after["peak_hours"] = safe_after[["peak_hours", "hours_per_day"]].min(axis=1).clip(lower=0.0)
    safe_after["after_hours"] = pd.to_numeric(safe_after["after_hours"], errors="coerce").fillna(0.0)
    safe_after["after_hours"] = safe_after[["after_hours", "hours_per_day"]].min(axis=1).clip(lower=0.0)

    try:
        sim = run_schedule_comparison(
            raw_df,
            safe_after,
            analytics["tariff_spec"],
            days_per_month=analytics["days_per_month"],
        )
    except Exception as exc:
        st.error(f"Schedule calculation error: {exc}")
        return

    m1, m2, m3, m4 = st.columns(4)
    m1.markdown(_kpi_card("Current Schedule Cost", f"₹{sim['before_cost']:,.0f}/mo", f"{sim['before_kwh']:.1f} kWh"), unsafe_allow_html=True)
    m2.markdown(_kpi_card("Proposed Schedule Cost", f"₹{sim['after_cost']:,.0f}/mo", f"{sim['after_kwh']:.1f} kWh"), unsafe_allow_html=True)
    m3.markdown(_kpi_card("Monthly Savings", f"₹{sim['savings']:,.0f}/mo", f"{sim['savings_pct']:.1f}% reduction", "positive", accent="rose"), unsafe_allow_html=True)
    m4.markdown(_kpi_card("Annualized Savings", f"₹{sim['savings']*12:,.0f}/yr", f"{sim['kwh_saved']:.1f} kWh/mo saved"), unsafe_allow_html=True)

    fig = go.Figure(
        data=[
            go.Bar(name="Before (Current)", x=["Monthly Cost (₹)", "Monthly Energy (kWh)"], y=[sim["before_cost"], sim["before_kwh"]], marker_color=p["neon_rose"]),
            go.Bar(name="After (Optimized)", x=["Monthly Cost (₹)", "Monthly Energy (kWh)"], y=[sim["after_cost"], sim["after_kwh"]], marker_color=p["cerulean"]),
        ]
    )
    fig.update_layout(
        barmode="group",
        template=p["plotly_template"],
        plot_bgcolor="rgba(0,0,0,0)",
        paper_bgcolor="rgba(0,0,0,0)",
        font=dict(color=p["text"]),
        height=300,
        margin=dict(l=10, r=10, t=30, b=10),
    )
    st.plotly_chart(fig, use_container_width=True)
    with st.expander("Schedule Comparison Formula"):
        st.code(sim["formula"], language="text")


def _render_solar_battery(user: Any, analytics: dict[str, Any], p: dict[str, str]) -> None:
    _svg_header(
        "solar",
        f"Rooftop Solar & Battery Sizing ({user.city})",
        f"City Solar Yield: {analytics['solar_yield']:.2f} kWh/kWp/day • {analytics['subsidy_info']}",
    )

    sizing = analytics["solar_sizing"]
    ev = analytics["solar_eval"]
    so = ev["cases"]["solar_only"]
    sb = ev["cases"]["solar_plus_battery"]

    k1, k2, k3, k4 = st.columns(4)
    k1.markdown(_kpi_card("Recommended System", f"{sizing['recommended_kwp']:.2f} kWp", f"~{sizing['estimated_panels_count']} panels (550W)"), unsafe_allow_html=True)
    k2.markdown(_kpi_card("Solar-Only Savings", f"₹{so['annual_savings_inr']:,.0f}/yr", f"Payback: {so['payback_years']:.1f} yrs" if so["payback_years"] else "Payback >25 yrs", "positive"), unsafe_allow_html=True)
    k3.markdown(_kpi_card("25-Yr Net Profit", f"₹{so['net_25yr_profit_inr']:,.0f}", f"ROI: {so['roi_25yr_pct']:.0f}%" if so["roi_25yr_pct"] else "", accent="rose"), unsafe_allow_html=True)
    k4.markdown(_kpi_card("CO₂ Offset", f"{so['co2_avoided_kg_yr']/1000:.1f} t/yr", f"Limiting factor: {sizing['limiting_factor']}"), unsafe_allow_html=True)

    st.write("")
    comp_df = pd.DataFrame([
        {
            "Option": "Grid Only (Status Quo)",
            "Upfront Cost (₹)": 0.0,
            "Annual Savings (₹)": 0.0,
            "Payback (Years)": "—",
            "25-Yr Net Profit (₹)": ev["cases"]["no_solar"]["net_25yr_profit_inr"],
        },
        {
            "Option": f"Solar Only ({ev['system_kwp']:.2f} kWp)",
            "Upfront Cost (₹)": so["upfront_cost_inr"],
            "Annual Savings (₹)": so["annual_savings_inr"],
            "Payback (Years)": f"{so['payback_years']:.1f}" if so["payback_years"] else ">25",
            "25-Yr Net Profit (₹)": so["net_25yr_profit_inr"],
        },
        {
            "Option": f"Solar + Battery ({ev['battery_kwh']:.1f} kWh)",
            "Upfront Cost (₹)": sb["upfront_cost_inr"],
            "Annual Savings (₹)": sb["annual_savings_inr"],
            "Payback (Years)": f"{sb['payback_years']:.1f}" if sb["payback_years"] else ">25",
            "25-Yr Net Profit (₹)": sb["net_25yr_profit_inr"],
        },
    ])
    st.dataframe(
        comp_df,
        use_container_width=True,
        hide_index=True,
        column_config={
            "Upfront Cost (₹)": st.column_config.NumberColumn("Upfront Cost (₹)", format="₹%,.0f"),
            "Annual Savings (₹)": st.column_config.NumberColumn("Annual Savings (₹)", format="₹%,.0f"),
            "25-Yr Net Profit (₹)": st.column_config.NumberColumn("25-Yr Net Profit (₹)", format="₹%,.0f"),
        },
    )

    pb = analytics["solar_payback"]
    years = pb["years"]
    series = pb.get("series") or pb.get("cumulative_cash_flows") or {}
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=years, y=series["solar_only"], mode="lines+markers", name="Solar Only", line=dict(color=p["cerulean"], width=3)))
    fig.add_trace(go.Scatter(x=years, y=series["solar_plus_battery"], mode="lines", name="Solar + Battery", line=dict(color=p["neon_rose"], width=2.5)))
    fig.add_hline(y=0, line_dash="dash", line_color=p["muted"])
    fig.update_layout(
        title="25-Year Cumulative Net Cash Flow (₹)",
        xaxis_title="Year",
        yaxis_title="Cumulative Cash Flow (₹)",
        template=p["plotly_template"],
        plot_bgcolor="rgba(0,0,0,0)",
        paper_bgcolor="rgba(0,0,0,0)",
        font=dict(color=p["text"]),
        height=330,
        margin=dict(l=10, r=10, t=42, b=10),
    )
    st.plotly_chart(fig, use_container_width=True)

    with st.expander("Solar Sizing & Financial Formulas"):
        st.code(sizing["formula"] + "\n\n" + ev["formula"], language="text")


def _get_cached_explanation(audit_result: dict[str, Any]) -> dict[str, Any]:
    digest = hashlib.sha256(json.dumps(audit_result, sort_keys=True, default=str).encode("utf-8")).hexdigest()
    cache_key = f"explain_cache::{digest}"
    cached = st.session_state.get(cache_key)
    if isinstance(cached, dict):
        return cached
    meta = explain_with_metadata(audit_result)
    st.session_state[cache_key] = meta
    return meta


def _render_action_plan(analytics: dict[str, Any]) -> None:
    _svg_header(
        "check",
        "Prioritized Energy Action Plan",
        "Step-by-step roadmap ranked by monthly rupee savings and plain-language summary from calc/schema.",
    )

    plan = analytics["action_plan"]
    audit_result = analytics["audit_result"]
    if not plan:
        st.info("No action items generated yet. Add appliances or load a template in **My Shop & Appliances**.")
        return

    plan_df = pd.DataFrame(plan)
    total_mo = plan_df["monthly_savings_rs"].sum()
    total_yr = plan_df["annual_savings_rs"].sum()

    c1, c2 = st.columns(2)
    c1.markdown(_kpi_card("Total Actionable Monthly Savings", f"₹{total_mo:,.0f}/mo", f"{len(plan)} prioritized actions", "positive"), unsafe_allow_html=True)
    c2.markdown(_kpi_card("Total Annual Savings Potential", f"₹{total_yr:,.0f}/yr", "Combined efficiency + solar", accent="rose"), unsafe_allow_html=True)
    st.write("")

    explain_meta = _get_cached_explanation(audit_result)
    src_label = (
        f"Google Gemini ({explain_meta.get('model')})"
        if explain_meta.get("source") == "gemini"
        else "Deterministic Template (calc/schema)"
    )
    with st.container(border=True):
        st.caption(f"Plain-Language Summary · Source: {src_label}")
        if explain_meta.get("fallback_reason") and explain_meta.get("fallback_reason") != "missing_api_key":
            st.warning(f"Gemini fallback active: {explain_meta['fallback_reason']}")
        st.markdown(str(explain_meta.get("text", "")), unsafe_allow_html=False)

    st.dataframe(
        plan_df[["priority", "tier", "timeline", "appliance", "action", "monthly_savings_rs", "annual_savings_rs"]],
        use_container_width=True,
        hide_index=True,
        column_config={
            "priority": "#",
            "tier": "Category",
            "timeline": "Timeline",
            "appliance": "Target",
            "action": "Recommended Action",
            "monthly_savings_rs": st.column_config.NumberColumn("Monthly Savings (₹)", format="₹%,.0f"),
            "annual_savings_rs": st.column_config.NumberColumn("Annual Savings (₹)", format="₹%,.0f"),
        },
    )

    csv_bytes = plan_df.to_csv(index=False).encode("utf-8")
    st.download_button(
        "Download Action Plan (CSV)",
        data=csv_bytes,
        file_name="wattwise_action_plan.csv",
        mime="text/csv",
    )


def _render_shop_editor(
    user: Any,
    profile: Any,
    appliances: list[Any],
    cities_list: list[dict[str, Any]],
    presets: list[dict[str, Any]],
) -> None:
    _svg_header(
        "shop",
        "My Shop & Appliances (Saved to Database)",
        "Upload a bill photo, select an approximate reference tariff or CSV template, and save your shop data.",
    )

    # 1. Optional Bill Photo OCR (ai/ocr.py)
    with st.expander("Optional: Extract Units (kWh) & Amount (₹) from Bill Photo"):
        uploaded_bill = st.file_uploader(
            "Upload electricity bill photo (PNG/JPG/WEBP, max 5 MB)",
            type=["png", "jpg", "jpeg", "webp"],
            key="portal_bill_ocr_uploader",
        )
        if uploaded_bill is not None:
            ocr_res = run_bill_ocr(uploaded_bill)
            if ocr_res.get("error"):
                st.warning(str(ocr_res["error"]))
            else:
                ext_kwh = ocr_res.get("units_kwh")
                ext_rs = ocr_res.get("amount_inr")
                st.info(
                    f"Extracted via {ocr_res.get('source', 'ocr')} (confidence: {ocr_res.get('confidence', 'none')}): "
                    f"Units = `{ext_kwh}` kWh, Bill = `₹{ext_rs}`"
                )
                for w in ocr_res.get("warnings", []):
                    st.caption(f"Note: {w}")
                if ext_kwh is not None or ext_rs is not None:
                    if st.button("Confirm & Apply Extracted Bill Values", key="apply_portal_ocr"):
                        save_shop_profile(
                            user.id,
                            shop_name=user.shop_name,
                            city=user.city,
                            business_type=profile.business_type,
                            monthly_bill=float(ext_rs) if ext_rs is not None else float(profile.monthly_bill),
                            monthly_units=float(ext_kwh) if ext_kwh is not None else float(profile.monthly_units),
                            roof_area_sqft=float(profile.roof_area_sqft),
                            operating_days=int(profile.operating_days),
                            open_hour=int(profile.open_hour),
                            close_hour=int(profile.close_hour),
                            tariff_type=profile.tariff_type,
                            normal_rate=float(profile.normal_rate),
                            peak_rate=float(profile.peak_rate),
                            fixed_charge=float(profile.fixed_charge),
                            duty_tax_pct=float(profile.duty_tax_pct),
                        )
                        _bump_cache()
                        st.success("Confirmed OCR values saved to your shop profile!")
                        st.rerun()

    # 2. Reference Commercial Tariffs (data/tariffs.json)
    catalog = load_tariffs_catalog()
    tariff_options: dict[str, str] = {"": "Select state reference tariff (approximate)..."}
    for state_key, state_data in catalog.get("states", {}).items():
        s_name = state_data.get("state_name", state_key)
        util = state_data.get("utility", "")
        if "flat" in state_data:
            tariff_options[f"{state_key}:flat"] = f"{s_name} — {util} (Flat, approx.)"
        if "tod" in state_data:
            tariff_options[f"{state_key}:tod"] = f"{s_name} — {util} (ToD, approx.)"

    t_ref_col1, t_ref_col2 = st.columns([3, 1])
    chosen_ref = t_ref_col1.selectbox(
        "Reference State Commercial Tariffs (`data/tariffs.json`)",
        options=list(tariff_options.keys()),
        format_func=lambda k: tariff_options[k],
        key="portal_tariff_ref_choice",
    )
    if t_ref_col2.button("Apply Reference Tariff", use_container_width=True, disabled=not chosen_ref):
        st_key, mode = chosen_ref.split(":", 1)
        block = catalog["states"][st_key][mode]
        if mode == "flat":
            new_type = "flat"
            new_norm = float(block["energy_charge_inr_per_kwh"])
            new_peak = new_norm
        else:
            new_type = "tod"
            new_norm = float(block["off_peak_rate_inr_per_kwh"])
            new_peak = float(block["peak_rate_inr_per_kwh"])
        new_fixed = float(block.get("fixed_charge_inr", 0.0))
        save_shop_profile(
            user.id,
            shop_name=user.shop_name,
            city=user.city,
            business_type=profile.business_type,
            monthly_bill=float(profile.monthly_bill),
            monthly_units=float(profile.monthly_units),
            roof_area_sqft=float(profile.roof_area_sqft),
            operating_days=int(profile.operating_days),
            open_hour=int(profile.open_hour),
            close_hour=int(profile.close_hour),
            tariff_type=new_type,
            normal_rate=new_norm,
            peak_rate=new_peak,
            fixed_charge=new_fixed,
            duty_tax_pct=float(profile.duty_tax_pct),
        )
        _bump_cache()
        st.success("Applied approximate reference tariff from data/tariffs.json.")
        st.rerun()

    if chosen_ref and ":" in chosen_ref:
        st_key, _ = chosen_ref.split(":", 1)
        st_info = catalog["states"].get(st_key, {})
        st.caption(
            f"Approximate benchmark ({st_info.get('tariff_category', '')}). {st_info.get('statutory_levies_note', '')}"
        )

    city_names = [c["city"] for c in cities_list] or ["Bengaluru", "Mysuru", "Mangaluru", "Hubballi-Dharwad", "Kalaburagi"]
    if user.city not in city_names:
        city_names.append(user.city)

    business_types = [
        "Kirana & General Store",
        "Medical / Pharmacy",
        "Bakery & Cafe",
        "Salon & Parlour",
        "Electronics & Mobile Shop",
        "Clothing & Retail Showroom",
        "Cold Storage / Dairy",
    ]
    if profile.business_type not in business_types:
        business_types.append(profile.business_type)

    ka_districts = list_karnataka_districts()
    with st.form("shop_profile_form"):
        st.subheader("1. Shop & Tariff Configuration")
        c1, c2, c3 = st.columns(3)
        shop_name = c1.text_input("Shop Name", value=user.shop_name)
        city = c2.selectbox("City", options=city_names, index=city_names.index(user.city))
        business_type = c3.selectbox("Business Type", options=business_types, index=business_types.index(profile.business_type))

        k1, k2, k3 = st.columns(3)
        cur_dist = profile.district if profile.district in ka_districts else "Bengaluru Urban"
        district = k1.selectbox("Karnataka District (auto ESCOM)", options=ka_districts, index=ka_districts.index(cur_dist))
        sanctioned_load_kw = k2.number_input("Sanctioned Load (kW)", min_value=1.0, max_value=149.0, value=float(profile.sanctioned_load_kw), step=0.5)
        month_opts = [
            "2026-12", "2026-11", "2026-10", "2026-09", "2026-08",
            "2026-07", "2026-06", "2026-05", "2026-04",
            "2026-03", "2026-02", "2026-01", "2025-12",
        ]
        cur_m = profile.billing_month if profile.billing_month in month_opts else "2026-11"
        billing_month = k3.selectbox("Billing Month", options=month_opts, index=month_opts.index(cur_m))

        b1, b2, b3, b4 = st.columns(4)
        monthly_bill = b1.number_input("Monthly Bill (₹)", min_value=0.0, value=float(profile.monthly_bill), step=100.0)
        monthly_units = b2.number_input("Monthly Units (kWh)", min_value=0.0, value=float(profile.monthly_units), step=10.0)
        roof_area_sqft = b3.number_input("Roof Area (sq.ft)", min_value=0.0, value=float(profile.roof_area_sqft), step=25.0)
        operating_days = b4.number_input("Operating Days/Mo", min_value=1, max_value=31, value=int(profile.operating_days))

        t1, t2, t3, t4, t5, t6 = st.columns(6)
        open_hour = t1.number_input("Open Hour (0-23)", min_value=0, max_value=23, value=int(profile.open_hour))
        close_hour = t2.number_input("Close Hour (1-24)", min_value=1, max_value=24, value=int(profile.close_hour))
        tariff_type = t3.selectbox("Tariff Type", options=["flat", "tod"], index=0 if profile.tariff_type == "flat" else 1)
        normal_rate = t4.number_input("Normal Rate (₹/kWh)", min_value=0.0, value=float(profile.normal_rate), step=0.25)
        peak_rate = t5.number_input("Peak Rate (₹/kWh)", min_value=0.0, value=float(profile.peak_rate), step=0.25)
        fixed_charge = t6.number_input("Fixed Charge (₹)", min_value=0.0, value=float(profile.fixed_charge), step=25.0)
        a1, a2, a3 = st.columns(3)
        duty_tax_pct = a1.number_input("Electricity Duty / Tax (%)", min_value=0.0, max_value=30.0, value=float(profile.duty_tax_pct), step=0.5)
        fppca_rate = a2.number_input("Bill FPPCA (₹/kWh, 0 if unverified)", min_value=-5.0, max_value=5.0, value=float(profile.fppca_rate), step=0.05)
        other_adjustments_rs = a3.number_input("Other Adjustments (₹)", min_value=-10000.0, max_value=25000.0, value=float(profile.other_adjustments_rs), step=10.0)

        if st.form_submit_button("Save Shop & Tariff Settings", type="primary"):
            escom_resolved = resolve_escom_for_district(district)["escom"]
            save_shop_profile(
                user.id,
                shop_name=sanitize_spreadsheet_text(shop_name) or user.shop_name,
                city=city,
                business_type=business_type,
                monthly_bill=monthly_bill,
                monthly_units=monthly_units,
                roof_area_sqft=roof_area_sqft,
                operating_days=int(operating_days),
                open_hour=int(open_hour),
                close_hour=int(close_hour),
                tariff_type=tariff_type,
                normal_rate=normal_rate,
                peak_rate=peak_rate,
                fixed_charge=fixed_charge,
                duty_tax_pct=duty_tax_pct,
                district=district,
                escom=escom_resolved,
                sanctioned_load_kw=sanctioned_load_kw,
                billing_month=billing_month,
                fppca_rate=fppca_rate,
                other_adjustments_rs=other_adjustments_rs,
            )
            st.session_state["auth_user"]["shop_name"] = sanitize_spreadsheet_text(shop_name) or user.shop_name
            st.session_state["auth_user"]["city"] = city
            _bump_cache()
            st.success("Shop profile saved to database!")
            st.rerun()

    st.divider()
    st.subheader("2. Appliance Inventory")

    # 3. Load Shop Template from data/sample_*.csv or Upload CSV
    sample_presets = load_sample_presets()
    scol1, scol2 = st.columns([3, 1])
    chosen_sample = scol1.selectbox("Replace inventory from Shop Template (`data/sample_*.csv`)", options=list(sample_presets.keys()), key="portal_sample_csv_sel")
    if scol2.button("Load Shop Template", use_container_width=True):
        df_sample = sample_presets[chosen_sample]["appliances_df"]
        records = [
            {
                "name": sanitize_spreadsheet_text(row["name"]),
                "watts": float(row["watts"]),
                "quantity": int(row["qty"]),
                "daily_hours": float(row["hours_per_day"]),
                "peak_hours": float(row["peak_hours"]),
                "after_hours": float(row["after_hours"]),
                "category": str(row["category"]),
            }
            for _, row in df_sample.iterrows()
        ]
        replace_appliances(user.id, records)
        _bump_cache()
        st.success(f"Loaded {len(records)} appliances from {chosen_sample}.")
        st.rerun()

    uploaded_csv = st.file_uploader("Or upload your appliance CSV (max 5 MB)", type=["csv"], key="portal_csv_uploader")
    if uploaded_csv is not None:
        if uploaded_csv.size > MAX_UPLOAD_BYTES:
            st.error("Uploaded CSV exceeds 5 MB limit.")
        else:
            try:
                loaded_df = validate_appliance_df(pd.read_csv(uploaded_csv))
                records = [
                    {
                        "name": sanitize_spreadsheet_text(row["name"]),
                        "watts": float(row["watts"]),
                        "quantity": int(row["qty"]),
                        "daily_hours": float(row["hours_per_day"]),
                        "peak_hours": float(row["peak_hours"]),
                        "after_hours": float(row["after_hours"]),
                        "category": str(row["category"]),
                    }
                    for _, row in loaded_df.iterrows()
                ]
                replace_appliances(user.id, records)
                _bump_cache()
                st.success(f"Imported {len(records)} appliances from CSV.")
                st.rerun()
            except Exception as exc:
                st.error(f"Invalid appliance CSV: {exc}")

    if presets:
        pcol1, pcol2 = st.columns([3, 1])
        preset_names = [pr["name"] for pr in presets]
        chosen_preset = pcol1.selectbox("Quick-Add Single Appliance Preset", options=preset_names)
        if pcol2.button("Add Preset", use_container_width=True):
            match = next((pr for pr in presets if pr["name"] == chosen_preset), None)
            if match:
                current_items = [
                    {
                        "name": a.name,
                        "watts": a.watts,
                        "quantity": a.quantity,
                        "daily_hours": a.daily_hours,
                        "peak_hours": a.peak_hours,
                        "after_hours": a.after_hours,
                        "category": a.category,
                    }
                    for a in appliances
                ]
                current_items.append(match)
                replace_appliances(user.id, current_items)
                _bump_cache()
                st.success(f"Added '{chosen_preset}' to your inventory!")
                st.rerun()

    app_df = pd.DataFrame([
        {
            "name": a.name,
            "watts": float(a.watts),
            "quantity": int(a.quantity),
            "daily_hours": float(a.daily_hours),
            "peak_hours": float(a.peak_hours),
            "after_hours": 0.0 if isinstance(a.after_hours, bool) else float(a.after_hours),
            "category": a.category or "Other",
        }
        for a in appliances
    ])
    if app_df.empty:
        app_df = pd.DataFrame(columns=["name", "watts", "quantity", "daily_hours", "peak_hours", "after_hours", "category"])

    cat_options = ["Refrigeration", "Cooling", "Lighting", "Signage", "IT & Billing", "Utility", "Kitchen", "Salon", "Ventilation", "Other"]
    existing_cats = [str(c) for c in app_df["category"].dropna().unique() if str(c) not in cat_options]
    cat_options.extend(existing_cats)

    edited_apps = st.data_editor(
        app_df,
        num_rows="dynamic",
        use_container_width=True,
        column_config={
            "name": st.column_config.TextColumn("Appliance Name", required=True),
            "watts": st.column_config.NumberColumn("Watts", min_value=0.0, step=10.0, default=100.0, required=True),
            "quantity": st.column_config.NumberColumn("Qty", min_value=0, step=1, default=1, required=True),
            "daily_hours": st.column_config.NumberColumn("Daily Hrs", min_value=0.0, max_value=24.0, step=0.5, default=8.0, required=True),
            "peak_hours": st.column_config.NumberColumn("Peak Hrs", min_value=0.0, max_value=24.0, step=0.5, default=2.0, required=True),
            "after_hours": st.column_config.NumberColumn("After-Hrs/Day", min_value=0.0, max_value=24.0, step=0.5, default=0.0, required=True),
            "category": st.column_config.SelectboxColumn(
                "Category",
                options=cat_options,
                default="Other",
                required=True,
            ),
        },
        key="db_appliance_editor",
    )

    if st.button("Save Appliance Inventory to Database", type="primary"):
        clean_apps = edited_apps.copy()
        clean_apps["name"] = clean_apps["name"].astype(str).map(sanitize_spreadsheet_text)
        clean_apps = clean_apps[(clean_apps["name"] != "") & (clean_apps["name"].str.lower() != "none") & (clean_apps["name"].str.lower() != "nan")]
        try:
            validation_df = pd.DataFrame({
                "name": clean_apps["name"],
                "watts": pd.to_numeric(clean_apps["watts"], errors="raise"),
                "qty": pd.to_numeric(clean_apps["quantity"], errors="raise"),
                "hours_per_day": pd.to_numeric(clean_apps["daily_hours"], errors="raise"),
                "peak_hours": pd.to_numeric(clean_apps["peak_hours"], errors="raise"),
                "after_hours": pd.to_numeric(clean_apps["after_hours"], errors="raise"),
                "category": clean_apps["category"].fillna("Other").astype(str),
            })
            validated = validate_appliance_df(validation_df)
        except Exception as exc:
            st.error(f"Appliance table validation failed: {exc}")
            return

        records = [
            {
                "name": str(row["name"]),
                "watts": float(row["watts"]),
                "quantity": int(round(float(row["qty"]))),
                "daily_hours": float(row["hours_per_day"]),
                "peak_hours": float(row["peak_hours"]),
                "after_hours": float(row["after_hours"]),
                "category": str(row["category"]),
            }
            for _, row in validated.iterrows()
        ]
        replace_appliances(user.id, records)
        _bump_cache()
        st.success(f"Saved {len(records)} appliances to database!")
        st.rerun()


@st.fragment
def _render_ai_advisor(auth_user: dict[str, Any], profile: Any, analytics: dict[str, Any]) -> None:
    provider_label = get_ai_provider_label()
    _svg_header(
        "chat",
        "WattWise AI Energy Advisor",
        f"Grounded in your live shop metrics • Engine: {provider_label}",
    )

    if "chat_history" not in st.session_state:
        st.session_state["chat_history"] = [
            {
                "role": "assistant",
                "content": (
                    f"Hello **{auth_user['shop_name']}**! I'm connected to your live energy profile "
                    f"(₹{profile.monthly_bill:,.0f}/mo bill, {profile.monthly_units:,.0f} kWh, "
                    f"₹{analytics['total_waste_rs']:,.0f}/mo waste detected). Ask me anything about reducing your bill or sizing solar!"
                ),
            }
        ]

    q1, q2, q3 = st.columns(3)
    quick_prompt = None
    if q1.button("Top waste & savings", use_container_width=True):
        quick_prompt = "Where am I wasting money and what are my top energy consumers?"
    if q2.button("Should I add solar?", use_container_width=True):
        quick_prompt = "Should I install rooftop solar or solar with battery? What is the payback?"
    if q3.button("After-hours & tariff", use_container_width=True):
        quick_prompt = "Analyze my after-hours waste and peak tariff exposure."

    user_input = st.chat_input("Ask about your electricity bill, appliances, or solar ROI...")
    prompt_to_run = quick_prompt or user_input

    if prompt_to_run:
        st.session_state["chat_history"].append({"role": "user", "content": prompt_to_run})
        reply_meta = ask_energy_advisor_with_metadata(
            prompt_to_run,
            st.session_state["chat_history"],
            auth_user,
            profile,
            analytics,
        )
        if reply_meta.get("fallback_reason") and reply_meta.get("fallback_reason") != "missing_api_key":
            st.warning(f"Gemini fallback active: {reply_meta['fallback_reason']}")
        st.session_state["chat_history"].append({"role": "assistant", "content": reply_meta["text"]})

    for msg in st.session_state["chat_history"]:
        with st.chat_message(msg["role"]):
            st.markdown(str(msg["content"]), unsafe_allow_html=False)
