"""Dynamic Dark (Jet Black) & White (Light) theme engine for WattWise.

Palette: Jet Black (#09090B), Cerulean Blue (#0EA5E9 / #007BA7), Neon Rose (#FF2E93).
"""

from __future__ import annotations

import streamlit as st


def get_theme_mode() -> str:
    """Return current theme mode ('dark' or 'light'). Defaults to 'dark'."""
    if "theme_mode" not in st.session_state:
        st.session_state["theme_mode"] = "dark"
    return str(st.session_state["theme_mode"])


def _sync_theme_from_widget(widget_key: str) -> None:
    """Sync toggle state into persistent theme_mode without an extra rerun."""
    is_dark = bool(st.session_state.get(widget_key, True))
    st.session_state["theme_mode"] = "dark" if is_dark else "light"


def render_theme_toggle(key: str = "theme_toggle_sidebar") -> None:
    """Render a Dark / White Mode toggle switch (single-pass, no double rerun)."""
    is_dark = get_theme_mode() == "dark"
    st.toggle(
        "Dark Mode",
        value=is_dark,
        key=key,
        on_change=_sync_theme_from_widget,
        args=(key,),
    )


def get_palette() -> dict[str, str]:
    """Return active color tokens for UI and Plotly charts."""
    if get_theme_mode() == "dark":
        return {
            "mode": "dark",
            "bg": "#09090B",           # Jet Black
            "surface": "#111116",      # Elevated Jet Black
            "card": "#16161E",         # Card surface
            "border": "#272732",       # Subtle slate-black border
            "text": "#F8FAFC",         # Crisp white text
            "muted": "#94A3B8",        # Muted slate
            "cerulean": "#0EA5E9",     # Bright Cerulean Blue
            "cerulean_deep": "#007BA7",
            "neon_rose": "#FF2E93",    # Neon Rose
            "rose_soft": "rgba(255, 46, 147, 0.14)",
            "cerulean_soft": "rgba(14, 165, 233, 0.15)",
            "positive": "#10B981",
            "input_bg": "#181822",
            "plotly_template": "plotly_dark",
        }
    return {
        "mode": "light",
        "bg": "#FFFFFF",               # Pure White
        "surface": "#F8FAFC",          # Soft Slate-White
        "card": "#FFFFFF",             # Crisp White Card
        "border": "#E2E8F0",           # Clean Slate Border
        "text": "#0A0A0F",             # Jet Black Text
        "muted": "#475569",            # Slate Gray
        "cerulean": "#007BA7",         # Cerulean Blue
        "cerulean_deep": "#0284C7",
        "neon_rose": "#FF2E93",        # Neon Rose
        "rose_soft": "rgba(255, 46, 147, 0.10)",
        "cerulean_soft": "rgba(0, 123, 167, 0.10)",
        "positive": "#059669",
        "input_bg": "#FFFFFF",
        "plotly_template": "plotly_white",
    }


def inject_theme_css() -> None:
    """Inject full Dark/White mode CSS with Jet Black, Cerulean Blue, and Neon Rose."""
    p = get_palette()
    st.markdown(
        f"""
        <style>
        /* Hide default Streamlit hamburger & footer clutter */
        #MainMenu {{visibility: hidden;}}
        footer {{visibility: hidden;}}

        /* Root App & Sidebar */
        .stApp, [data-testid="stAppViewContainer"] {{
            background-color: {p['bg']} !important;
            color: {p['text']} !important;
        }}
        [data-testid="stHeader"] {{
            background: transparent !important;
        }}
        [data-testid="stSidebar"] {{
            background-color: {p['surface']} !important;
            border-right: 1px solid {p['border']} !important;
        }}
        [data-testid="stSidebar"] * {{
            color: {p['text']};
        }}

        /* Global typography contrast */
        h1, h2, h3, h4, h5, h6, p, label, .stMarkdown, [data-testid="stMarkdownContainer"] p {{
            color: {p['text']} !important;
        }}
        .stCaption, [data-testid="stCaptionContainer"] p {{
            color: {p['muted']} !important;
        }}

        .block-container {{
            padding-top: 1.4rem;
            padding-bottom: 2.5rem;
            max-width: 1340px;
        }}

        /* Inputs & Selectboxes */
        div[data-baseweb="input"] > div,
        div[data-baseweb="select"] > div,
        textarea {{
            background-color: {p['input_bg']} !important;
            color: {p['text']} !important;
            border-color: {p['border']} !important;
            border-radius: 8px !important;
        }}
        input {{
            color: {p['text']} !important;
        }}

        /* Metrics & Containers */
        [data-testid="stMetric"] {{
            background-color: {p['card']};
            border: 1px solid {p['border']};
            border-radius: 10px;
            padding: 0.65rem 0.85rem;
        }}
        [data-testid="stMetricLabel"] p {{
            color: {p['muted']} !important;
            font-size: 0.78rem !important;
        }}
        [data-testid="stMetricValue"] {{
            color: {p['text']} !important;
        }}

        /* Primary & Secondary Buttons */
        .stButton > button, .stDownloadButton > button, .stFormSubmitButton > button {{
            border-radius: 9px !important;
            font-weight: 600 !important;
            border: 1px solid {p['border']} !important;
            transition: all 0.18s ease;
        }}
        .stButton > button[kind="primary"], .stFormSubmitButton > button[kind="primary"] {{
            background: linear-gradient(135deg, {p['cerulean_deep']} 0%, {p['cerulean']} 65%, {p['neon_rose']} 140%) !important;
            color: #FFFFFF !important;
            border: none !important;
        }}
        .stButton > button[kind="primary"]:hover, .stFormSubmitButton > button[kind="primary"]:hover {{
            filter: brightness(1.1);
            box-shadow: 0 4px 14px {p['cerulean_soft']};
        }}
        .stButton > button[kind="secondary"] {{
            background-color: {p['card']} !important;
            color: {p['text']} !important;
        }}
        .stButton > button[kind="secondary"]:hover {{
            border-color: {p['cerulean']} !important;
            color: {p['cerulean']} !important;
        }}

        /* Auth Hero */
        .ww-auth-hero {{
            text-align: center;
            padding: 1.25rem 1rem 0.75rem 1rem;
        }}
        .ww-brand-badge {{
            display: inline-flex;
            align-items: center;
            gap: 8px;
            background: {p['cerulean_soft']};
            border: 1px solid {p['cerulean']};
            color: {p['cerulean']};
            font-weight: 800;
            font-size: 1rem;
            padding: 6px 16px;
            border-radius: 999px;
            margin-bottom: 0.75rem;
        }}
        .ww-auth-hero h1 {{
            font-size: 1.95rem;
            font-weight: 800;
            color: {p['text']} !important;
            margin: 0.25rem 0;
        }}
        .ww-auth-hero p {{
            color: {p['muted']} !important;
            font-size: 0.96rem;
            margin: 0 auto;
            max-width: 540px;
        }}
        .ww-demo-card {{
            background: {p['card']};
            border: 1px solid {p['border']};
            border-left: 4px solid {p['neon_rose']};
            border-radius: 12px;
            padding: 1rem 1.25rem;
            box-shadow: 0 4px 20px rgba(0, 0, 0, 0.12);
        }}

        /* Sidebar Brand & Profile */
        .ww-sidebar-brand {{
            display: flex;
            align-items: center;
            gap: 8px;
            font-size: 1.25rem;
            font-weight: 800;
            color: {p['cerulean']} !important;
            margin-bottom: 0.85rem;
        }}
        .ww-sidebar-profile {{
            display: flex;
            align-items: center;
            gap: 10px;
            background: {p['card']};
            border: 1px solid {p['border']};
            border-radius: 10px;
            padding: 0.75rem;
            margin-bottom: 1rem;
        }}
        .ww-avatar {{
            width: 38px;
            height: 38px;
            border-radius: 9px;
            background: linear-gradient(135deg, {p['cerulean']} 0%, {p['neon_rose']} 100%);
            color: #FFFFFF !important;
            font-weight: 800;
            display: flex;
            align-items: center;
            justify-content: center;
            font-size: 0.9rem;
            flex-shrink: 0;
        }}
        .ww-profile-name {{
            font-weight: 700;
            font-size: 0.92rem;
            color: {p['text']} !important;
            line-height: 1.2;
        }}
        .ww-profile-meta {{
            font-size: 0.78rem;
            color: {p['muted']} !important;
            margin-top: 2px;
        }}

        /* Section Headers */
        .ww-section-header {{
            display: flex;
            align-items: center;
            gap: 12px;
            margin: 0.4rem 0 1rem 0;
        }}
        .ww-section-icon {{
            width: 42px;
            height: 42px;
            border-radius: 10px;
            background: {p['cerulean_soft']};
            border: 1px solid {p['cerulean']};
            color: {p['cerulean']};
            display: flex;
            align-items: center;
            justify-content: center;
            flex-shrink: 0;
        }}
        .ww-section-header h2 {{
            margin: 0;
            font-size: 1.35rem;
            font-weight: 700;
            color: {p['text']} !important;
        }}
        .ww-section-header p {{
            margin: 0;
            font-size: 0.88rem;
            color: {p['muted']} !important;
        }}

        /* KPI Cards */
        .ww-kpi-card {{
            background: {p['card']};
            border: 1px solid {p['border']};
            border-top: 3px solid {p['cerulean']};
            border-radius: 12px;
            padding: 1rem 1.1rem;
            box-shadow: 0 2px 10px rgba(0, 0, 0, 0.08);
        }}
        .ww-kpi-card.ww-accent-rose {{
            border-top-color: {p['neon_rose']};
        }}
        .ww-kpi-label {{
            font-size: 0.76rem;
            font-weight: 700;
            text-transform: uppercase;
            letter-spacing: 0.05em;
            color: {p['muted']} !important;
        }}
        .ww-kpi-value {{
            font-size: 1.55rem;
            font-weight: 800;
            color: {p['text']} !important;
            margin: 0.25rem 0;
        }}
        .ww-kpi-delta {{
            font-size: 0.8rem;
            font-weight: 500;
            color: {p['muted']} !important;
        }}
        .ww-tone-positive {{ color: {p['positive']} !important; font-weight: 700; }}
        .ww-tone-warning {{ color: {p['neon_rose']} !important; font-weight: 700; }}

        /* Horizontal Radio styled as Pill Navigation */
        div[data-testid="stRadio"] > div[role="radiogroup"] {{
            display: flex;
            flex-wrap: wrap;
            gap: 6px;
            background: {p['card']};
            padding: 6px;
            border-radius: 12px;
            border: 1px solid {p['border']};
            margin-bottom: 0.75rem;
        }}
        div[data-testid="stRadio"] > div[role="radiogroup"] > label {{
            background: transparent;
            border-radius: 8px;
            padding: 6px 14px;
            margin: 0 !important;
            cursor: pointer;
            border: 1px solid transparent;
        }}
        div[data-testid="stRadio"] > div[role="radiogroup"] > label:has(input:checked) {{
            background: linear-gradient(135deg, {p['cerulean_deep']} 0%, {p['cerulean']} 100%) !important;
            border-color: {p['cerulean']} !important;
        }}
        div[data-testid="stRadio"] > div[role="radiogroup"] > label:has(input:checked) p {{
            color: #FFFFFF !important;
            font-weight: 700 !important;
        }}
        div[data-testid="stRadio"] > div[role="radiogroup"] > label > div:first-child {{
            display: none !important;
        }}

        /* Tabs (used on Login/Register) */
        div[data-baseweb="tab-list"] {{
            gap: 6px;
            background: {p['card']};
            padding: 6px;
            border-radius: 12px;
            border: 1px solid {p['border']};
        }}
        button[data-baseweb="tab"] {{
            border-radius: 8px !important;
            padding: 6px 14px !important;
            font-weight: 600 !important;
            color: {p['muted']} !important;
        }}
        button[data-baseweb="tab"][aria-selected="true"] {{
            background: {p['cerulean']} !important;
            color: #FFFFFF !important;
        }}
        div[data-baseweb="tab-highlight"] {{
            display: none !important;
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )
