"""Admin Portal view for WattWise SaaS (visible only to role == 'admin')."""

from __future__ import annotations

from typing import Any

import pandas as pd
import plotly.express as px
import streamlit as st

from auth import logout_user
from calculations import compute_shop_analytics
from database import (
    delete_appliance_preset,
    delete_city_solar_yield,
    get_all_shops_with_details,
    get_appliance_presets,
    get_city_solar_yields,
    upsert_appliance_preset,
    upsert_city_solar_yield,
)
from theme import get_palette, render_theme_toggle


def _bump_cache() -> None:
    st.session_state["cache_epoch"] = int(st.session_state.get("cache_epoch", 0)) + 1


@st.cache_data(ttl=120, show_spinner=False)
def _load_admin_bundle(cache_epoch: int) -> dict[str, Any]:
    """Load all registered shops, platform metrics, cities, and presets once per epoch."""
    _ = cache_epoch
    cities_list = get_city_solar_yields()
    presets = get_appliance_presets()
    city_yield_map = {c["city"]: c for c in cities_list}
    shops_raw = get_all_shops_with_details()

    shop_rows: list[dict[str, Any]] = []
    for user, profile, appliances in shops_raw:
        if profile is None:
            continue
        analytics = compute_shop_analytics(user, profile, appliances, city_yield_map)
        shop_rows.append({
            "Shop Name": user.shop_name,
            "Username": user.username,
            "City": user.city,
            "Business Type": profile.business_type,
            "Connected Load (kW)": round(analytics["connected_load_kw"], 2),
            "Monthly Units (kWh)": round(profile.monthly_units, 1),
            "Monthly Bill (₹)": round(profile.monthly_bill, 0),
            "Savings Identified (₹/mo)": round(analytics["total_waste_rs"], 0),
            "Solar Potential (kWp)": round(analytics["solar_sizing"]["recommended_kwp"], 2),
            "Appliances": len(appliances),
        })

    shops_df = pd.DataFrame(shop_rows)
    return {
        "cities_list": cities_list,
        "presets": presets,
        "shops_df": shops_df,
    }


def _svg_header(icon_svg: str, title: str, subtitle: str) -> None:
    st.markdown(
        f"""
        <div class="ww-section-header">
            <div class="ww-section-icon">{icon_svg}</div>
            <div>
                <h2>{title}</h2>
                <p>{subtitle}</p>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _kpi_card(label: str, value: str, delta: str = "", tone: str = "default", accent: str = "cerulean") -> str:
    delta_html = f'<div class="ww-kpi-delta ww-tone-{tone}">{delta}</div>' if delta else ""
    accent_cls = " ww-accent-rose" if accent == "rose" else ""
    return (
        f'<div class="ww-kpi-card{accent_cls}">'
        f'<div class="ww-kpi-label">{label}</div>'
        f'<div class="ww-kpi-value">{value}</div>'
        f'{delta_html}'
        f'</div>'
    )


def render_admin_portal(auth_user: dict[str, Any]) -> None:
    """Render the Admin Portal with Platform Overview, Shops Directory, and Master Config."""
    if auth_user.get("role") != "admin":
        st.error("Access denied. Administrator privileges required.")
        return

    p = get_palette()
    epoch = int(st.session_state.get("cache_epoch", 0))
    bundle = _load_admin_bundle(epoch)
    cities_list = bundle["cities_list"]
    presets = bundle["presets"]
    shops_df = bundle["shops_df"]

    total_shops = len(shops_df)
    total_kwh = float(shops_df["Monthly Units (kWh)"].sum()) if not shops_df.empty else 0.0
    total_savings = float(shops_df["Savings Identified (₹/mo)"].sum()) if not shops_df.empty else 0.0
    total_solar_kwp = float(shops_df["Solar Potential (kWp)"].sum()) if not shops_df.empty else 0.0

    with st.sidebar:
        st.markdown(
            f"""
            <div class="ww-sidebar-brand">
                <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="{p['cerulean']}" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round">
                    <polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"></polygon>
                </svg>
                <span>WattWise Admin</span>
            </div>
            <div class="ww-sidebar-profile">
                <div class="ww-avatar">AD</div>
                <div>
                    <div class="ww-profile-name">Platform Administrator</div>
                    <div class="ww-profile-meta">{auth_user.get('city', 'HQ')} &bull; Master Control</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        render_theme_toggle(key="theme_toggle_admin")
        st.write("")

        st.markdown("##### Platform Telemetry")
        a1, a2 = st.columns(2)
        a1.metric("Registered Shops", f"{total_shops}")
        a2.metric("kWh Analyzed", f"{total_kwh:,.0f}")
        st.metric("Aggregate Savings", f"₹{total_savings:,.0f}/mo")
        st.divider()
        st.caption(f"Signed in as `{auth_user['username']}` (`admin`)")
        if st.button("Logout", use_container_width=True):
            logout_user()
            st.rerun()

    pages = [
        "Platform Overview",
        "Registered Shops Directory",
        "Tariff & Solar Master Config",
    ]
    active_page = st.radio(
        "Admin Navigation",
        options=pages,
        horizontal=True,
        label_visibility="collapsed",
        key="admin_nav_page",
    )

    if active_page == "Platform Overview":
        _render_platform_overview(shops_df, total_shops, total_kwh, total_savings, total_solar_kwp, p)
    elif active_page == "Registered Shops Directory":
        _render_shops_directory(shops_df)
    elif active_page == "Tariff & Solar Master Config":
        _render_master_config(cities_list, presets)


def _render_platform_overview(
    shops_df: pd.DataFrame,
    total_shops: int,
    total_kwh: float,
    total_savings: float,
    total_solar_kwp: float,
    p: dict[str, str],
) -> None:
    _svg_header(
        '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="3" width="7" height="7"/><rect x="14" y="3" width="7" height="7"/><rect x="14" y="14" width="7" height="7"/><rect x="3" y="14" width="7" height="7"/></svg>',
        "Platform Overview",
        "Aggregate electricity analytics and savings identified across all registered retail shops.",
    )

    k1, k2, k3, k4 = st.columns(4)
    k1.markdown(_kpi_card("Registered Shops", f"{total_shops}", "Active commercial accounts"), unsafe_allow_html=True)
    k2.markdown(_kpi_card("Total kWh Analyzed", f"{total_kwh:,.0f} kWh", "Monthly metered load"), unsafe_allow_html=True)
    k3.markdown(_kpi_card("Aggregate Savings Found", f"₹{total_savings:,.0f}/mo", f"₹{total_savings*12:,.0f}/yr platform-wide", "positive", accent="rose"), unsafe_allow_html=True)
    k4.markdown(_kpi_card("Solar Capacity Identified", f"{total_solar_kwp:.2f} kWp", "Rooftop PV pipeline"), unsafe_allow_html=True)

    st.write("")
    if shops_df.empty:
        st.info("No shop owner accounts registered yet.")
        return

    chart_colors = [p["cerulean"], p["neon_rose"], "#38BDF8", "#FB7185", "#10B981"]
    c1, c2 = st.columns(2)
    with c1:
        city_agg = shops_df.groupby("City", as_index=False)[["Monthly Units (kWh)", "Savings Identified (₹/mo)"]].sum()
        fig_city = px.bar(
            city_agg,
            x="City",
            y="Savings Identified (₹/mo)",
            title="Monthly Savings Identified by City (₹)",
            template=p["plotly_template"],
            color_discrete_sequence=[p["cerulean"]],
        )
        fig_city.update_layout(
            plot_bgcolor="rgba(0,0,0,0)",
            paper_bgcolor="rgba(0,0,0,0)",
            font=dict(color=p["text"]),
            height=330,
        )
        st.plotly_chart(fig_city, use_container_width=True)

    with c2:
        btype_agg = shops_df.groupby("Business Type", as_index=False)["Monthly Bill (₹)"].sum()
        fig_btype = px.pie(
            btype_agg,
            names="Business Type",
            values="Monthly Bill (₹)",
            hole=0.5,
            title="Monthly Electricity Spend by Segment",
            template=p["plotly_template"],
            color_discrete_sequence=chart_colors,
        )
        fig_btype.update_layout(
            plot_bgcolor="rgba(0,0,0,0)",
            paper_bgcolor="rgba(0,0,0,0)",
            font=dict(color=p["text"]),
            height=330,
        )
        st.plotly_chart(fig_btype, use_container_width=True)


def _render_shops_directory(shops_df: pd.DataFrame) -> None:
    _svg_header(
        '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/></svg>',
        "Registered Shops Directory",
        "Search and filter all onboarded shops, connected loads, monthly bills, and waste findings.",
    )

    if shops_df.empty:
        st.info("No registered shops found.")
        return

    f1, f2, f3 = st.columns([2, 1, 1])
    search_q = f1.text_input("Search shop name or username", placeholder="e.g. Sharma or kirana_demo")
    city_filter = f2.multiselect("Filter by City", options=sorted(shops_df["City"].unique()))
    btype_filter = f3.multiselect("Filter by Business Type", options=sorted(shops_df["Business Type"].unique()))

    filtered = shops_df.copy()
    if search_q.strip():
        q = search_q.strip().lower()
        filtered = filtered[
            filtered["Shop Name"].str.lower().str.contains(q)
            | filtered["Username"].str.lower().str.contains(q)
        ]
    if city_filter:
        filtered = filtered[filtered["City"].isin(city_filter)]
    if btype_filter:
        filtered = filtered[filtered["Business Type"].isin(btype_filter)]

    st.dataframe(
        filtered,
        use_container_width=True,
        hide_index=True,
        column_config={
            "Connected Load (kW)": st.column_config.NumberColumn("Connected Load (kW)", format="%.2f"),
            "Monthly Units (kWh)": st.column_config.NumberColumn("Monthly Units (kWh)", format="%,.1f"),
            "Monthly Bill (₹)": st.column_config.NumberColumn("Monthly Bill (₹)", format="₹%,.0f"),
            "Savings Identified (₹/mo)": st.column_config.NumberColumn("Savings Identified (₹/mo)", format="₹%,.0f"),
            "Solar Potential (kWp)": st.column_config.NumberColumn("Solar Potential (kWp)", format="%.2f"),
        },
    )


def _render_master_config(cities_list: list[dict[str, Any]], presets: list[dict[str, Any]]) -> None:
    _svg_header(
        '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/></svg>',
        "Tariff & Solar Master Configuration",
        "Manage city solar yield multipliers, policy notes, and default appliance templates used across the platform.",
    )

    col_city, col_preset = st.columns(2)

    with col_city:
        st.subheader("City Solar Yields")
        if cities_list:
            st.dataframe(
                pd.DataFrame(cities_list)[["city", "peak_sun_hours", "subsidy_info"]],
                use_container_width=True,
                hide_index=True,
                column_config={
                    "city": "City",
                    "peak_sun_hours": st.column_config.NumberColumn("Yield (kWh/kWp/d)", format="%.2f"),
                    "subsidy_info": "Subsidy / Net-Metering Info",
                },
            )

        with st.form("city_config_form"):
            st.markdown("**Add or Update City Yield**")
            c_name = st.text_input("City Name", placeholder="e.g. Surat")
            c_yield = st.number_input("Peak Sun Hours / Yield (kWh/kWp/day)", min_value=1.0, max_value=8.0, value=5.0, step=0.1)
            c_sub = st.text_input("Subsidy / Policy Note", placeholder="e.g. State net-metering supported")
            if st.form_submit_button("Save City Config", type="primary"):
                try:
                    upsert_city_solar_yield(c_name, c_yield, c_sub)
                    _bump_cache()
                    st.success(f"Saved solar config for '{c_name}'.")
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))

        if cities_list:
            del_city_name = st.selectbox("Remove City", options=[c["city"] for c in cities_list], key="del_city_sel")
            if st.button("Delete Selected City"):
                target = next((c for c in cities_list if c["city"] == del_city_name), None)
                if target:
                    delete_city_solar_yield(target["id"])
                    _bump_cache()
                    st.success(f"Deleted '{del_city_name}'.")
                    st.rerun()

    with col_preset:
        st.subheader("Default Appliance Presets")
        if presets:
            st.dataframe(
                pd.DataFrame(presets)[["name", "watts", "quantity", "daily_hours", "after_hours", "category"]],
                use_container_width=True,
                hide_index=True,
                column_config={
                    "name": "Template Name",
                    "watts": st.column_config.NumberColumn("Watts", format="%.0f W"),
                    "quantity": "Qty",
                    "daily_hours": st.column_config.NumberColumn("Hrs/Day", format="%.1f h"),
                    "after_hours": st.column_config.NumberColumn("After-Hrs/Day", format="%.1f h"),
                    "category": "Category",
                },
            )

        with st.form("preset_config_form"):
            st.markdown("**Add or Update Appliance Preset**")
            p_name = st.text_input("Preset Name", placeholder="e.g. LED Panel Light (24W)")
            p1, p2, p3 = st.columns(3)
            p_watts = p1.number_input("Watts", min_value=1.0, value=40.0, step=5.0)
            p_qty = p2.number_input("Default Qty", min_value=1, value=1, step=1)
            p_cat = p3.selectbox("Category", options=["refrigeration", "cooling", "lighting", "ventilation", "motor", "other"])
            p4, p5, p6 = st.columns(3)
            p_hrs = p4.number_input("Daily Hours", min_value=0.0, max_value=24.0, value=10.0, step=0.5)
            p_peak = p5.number_input("Peak Hours", min_value=0.0, max_value=24.0, value=4.0, step=0.5)
            p_ah = p6.number_input("After-Hours/Day", min_value=0.0, max_value=24.0, value=0.0, step=0.5)
            if st.form_submit_button("Save Appliance Preset", type="primary"):
                try:
                    upsert_appliance_preset(p_name, p_watts, int(p_qty), p_hrs, min(p_peak, p_hrs), min(p_ah, p_hrs), p_cat)
                    _bump_cache()
                    st.success(f"Saved preset '{p_name}'.")
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))

        if presets:
            del_preset_name = st.selectbox("Remove Preset", options=[pr["name"] for pr in presets], key="del_preset_sel")
            if st.button("Delete Selected Preset"):
                target_p = next((pr for pr in presets if pr["name"] == del_preset_name), None)
                if target_p:
                    delete_appliance_preset(target_p["id"])
                    _bump_cache()
                    st.success(f"Deleted preset '{del_preset_name}'.")
                    st.rerun()
