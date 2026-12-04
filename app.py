"""WattWise — Multi-Role SaaS Electricity & Solar Intelligence Platform."""

from __future__ import annotations

import streamlit as st

from auth import get_current_user, render_auth_screen
from database import init_db
from views.admin_portal import render_admin_portal
from views.shop_portal import render_shop_portal

st.set_page_config(
    page_title="WattWise — Shop Electricity & Solar SaaS",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded",
)


def _inject_saas_css() -> None:
    """Inject clean, modern slate/teal enterprise SaaS styling."""
    st.markdown(
        """
        <style>
        /* Hide default Streamlit hamburger & footer clutter */
        #MainMenu {visibility: hidden;}
        footer {visibility: hidden;}
        header[data-testid="stHeader"] {background: rgba(248, 250, 252, 0.85); backdrop-filter: blur(8px);}

        /* Page & Typography */
        .stApp {
            background-color: #F8FAFC;
            color: #0F172A;
        }
        .block-container {
            padding-top: 1.5rem;
            padding-bottom: 2.5rem;
            max-width: 1320px;
        }

        /* Auth Hero */
        .ww-auth-hero {
            text-align: center;
            padding: 1.5rem 1rem 1rem 1rem;
        }
        .ww-brand-badge {
            display: inline-flex;
            align-items: center;
            gap: 8px;
            background: #CCFBF1;
            color: #0F766E;
            font-weight: 700;
            font-size: 1rem;
            padding: 6px 14px;
            border-radius: 999px;
            margin-bottom: 0.75rem;
        }
        .ww-auth-hero h1 {
            font-size: 1.85rem;
            font-weight: 800;
            color: #0F172A;
            margin: 0.25rem 0;
        }
        .ww-auth-hero p {
            color: #475569;
            font-size: 0.96rem;
            margin: 0 auto;
            max-width: 520px;
        }
        .ww-demo-card {
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-radius: 12px;
            padding: 1rem 1.25rem;
            box-shadow: 0 1px 3px rgba(15, 23, 42, 0.05);
        }

        /* Sidebar Brand & Profile */
        .ww-sidebar-brand {
            display: flex;
            align-items: center;
            gap: 8px;
            font-size: 1.2rem;
            font-weight: 800;
            color: #0F766E;
            margin-bottom: 1rem;
        }
        .ww-sidebar-profile {
            display: flex;
            align-items: center;
            gap: 10px;
            background: #F1F5F9;
            border: 1px solid #E2E8F0;
            border-radius: 10px;
            padding: 0.75rem;
            margin-bottom: 1rem;
        }
        .ww-avatar {
            width: 38px;
            height: 38px;
            border-radius: 9px;
            background: #0F766E;
            color: #FFFFFF;
            font-weight: 700;
            display: flex;
            align-items: center;
            justify-content: center;
            font-size: 0.9rem;
            flex-shrink: 0;
        }
        .ww-profile-name {
            font-weight: 700;
            font-size: 0.92rem;
            color: #0F172A;
            line-height: 1.2;
        }
        .ww-profile-meta {
            font-size: 0.78rem;
            color: #64748B;
            margin-top: 2px;
        }

        /* Section Headers */
        .ww-section-header {
            display: flex;
            align-items: center;
            gap: 12px;
            margin: 0.5rem 0 1.1rem 0;
        }
        .ww-section-icon {
            width: 40px;
            height: 40px;
            border-radius: 10px;
            background: #CCFBF1;
            color: #0F766E;
            display: flex;
            align-items: center;
            justify-content: center;
            flex-shrink: 0;
        }
        .ww-section-header h2 {
            margin: 0;
            font-size: 1.35rem;
            font-weight: 700;
            color: #0F172A;
        }
        .ww-section-header p {
            margin: 0;
            font-size: 0.88rem;
            color: #64748B;
        }

        /* KPI Cards */
        .ww-kpi-card {
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-radius: 12px;
            padding: 1rem 1.1rem;
            box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04);
        }
        .ww-kpi-label {
            font-size: 0.78rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.04em;
            color: #64748B;
        }
        .ww-kpi-value {
            font-size: 1.55rem;
            font-weight: 800;
            color: #0F172A;
            margin: 0.25rem 0;
        }
        .ww-kpi-delta {
            font-size: 0.8rem;
            font-weight: 500;
            color: #64748B;
        }
        .ww-tone-positive { color: #0F766E; font-weight: 600; }
        .ww-tone-warning { color: #D97706; font-weight: 600; }

        /* Pill Navigation Tabs */
        div[data-baseweb="tab-list"] {
            gap: 6px;
            background: #FFFFFF;
            padding: 6px;
            border-radius: 12px;
            border: 1px solid #E2E8F0;
            margin-bottom: 1rem;
        }
        button[data-baseweb="tab"] {
            border-radius: 8px !important;
            padding: 6px 14px !important;
            font-weight: 600 !important;
            font-size: 0.88rem !important;
            color: #475569 !important;
        }
        button[data-baseweb="tab"][aria-selected="true"] {
            background-color: #0F766E !important;
            color: #FFFFFF !important;
        }
        div[data-baseweb="tab-highlight"] {
            display: none !important;
        }

        /* Rounded Buttons */
        .stButton > button, .stDownloadButton > button, .stFormSubmitButton > button {
            border-radius: 8px;
            font-weight: 600;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def main() -> None:
    """Initialize SQLite DB, apply SaaS theme, and route by auth role."""
    init_db()
    _inject_saas_css()

    auth_user = get_current_user()
    if auth_user is None:
        render_auth_screen()
        return

    if auth_user.get("role") == "admin":
        render_admin_portal(auth_user)
    else:
        render_shop_portal(auth_user)


if __name__ == "__main__":
    main()
