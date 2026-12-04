"""Dynamic Dark (Jet Black) & Light (White) theme engine and safe HTML helpers for WattWise.

Palette: Jet Black (#09090B), Cerulean Blue (#0EA5E9 / #007BA7), Neon Rose (#FF2E93).
"""

from __future__ import annotations

import html
from typing import Any

import streamlit as st

SVG_ICONS: dict[str, str] = {
    "bolt": '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/></svg>',
    "money": '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="12" y1="1" x2="12" y2="23"/><path d="M17 5H9.5a3.5 3.5 0 0 0 0 7h5a3.5 3.5 0 0 1 0 7H6"/></svg>',
    "waste": '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>',
    "clock": '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/></svg>',
    "solar": '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="5"/><line x1="12" y1="1" x2="12" y2="3"/><line x1="12" y1="21" x2="12" y2="23"/><line x1="4.22" y1="4.22" x2="5.64" y2="5.64"/><line x1="18.36" y1="18.36" x2="19.78" y2="19.78"/><line x1="1" y1="12" x2="3" y2="12"/><line x1="21" y1="12" x2="23" y2="12"/></svg>',
    "check": '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="9 11 12 14 22 4"/><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/></svg>',
    "shop": '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 9l9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><polyline points="9 22 9 12 15 12 15 22"/></svg>',
    "chat": '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>',
    "grid": '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="3" width="7" height="7"/><rect x="14" y="3" width="7" height="7"/><rect x="14" y="14" width="7" height="7"/><rect x="3" y="14" width="7" height="7"/></svg>',
    "users": '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/></svg>',
    "settings": '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/></svg>',
}


def esc(value: Any) -> str:
    """HTML-escape untrusted text before placing it inside HTML templates."""
    return html.escape(str(value if value is not None else ""), quote=True)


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
    """Render a Dark / Light Mode toggle switch (single-pass, no double rerun)."""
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
            "cerulean": "#0EA5E9",     # Cerulean Blue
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
        "text": "#09090B",             # Jet Black Text
        "muted": "#475569",            # Slate Gray
        "cerulean": "#007BA7",         # Cerulean Blue
        "cerulean_deep": "#0EA5E9",
        "neon_rose": "#FF2E93",        # Neon Rose
        "rose_soft": "rgba(255, 46, 147, 0.10)",
        "cerulean_soft": "rgba(0, 123, 167, 0.10)",
        "positive": "#059669",
        "input_bg": "#FFFFFF",
        "plotly_template": "plotly_white",
    }


def section_header_html(icon_key: str, title: str, subtitle: str) -> str:
    """Build an HTML-escaped section header banner."""
    icon_svg = SVG_ICONS.get(icon_key, SVG_ICONS["bolt"])
    return (
        f'<div class="ww-section-header">'
        f'<div class="ww-section-icon">{icon_svg}</div>'
        f'<div><h2>{esc(title)}</h2><p>{esc(subtitle)}</p></div>'
        f'</div>'
    )


def kpi_card_html(
    label: str,
    value: str,
    delta: str = "",
    tone: str = "default",
    accent: str = "cerulean",
) -> str:
    """Build an HTML-escaped KPI card."""
    safe_tone = tone if tone in ("default", "positive", "warning") else "default"
    delta_html = f'<div class="ww-kpi-delta ww-tone-{safe_tone}">{esc(delta)}</div>' if delta else ""
    accent_cls = " ww-accent-rose" if accent == "rose" else ""
    return (
        f'<div class="ww-kpi-card{accent_cls}">'
        f'<div class="ww-kpi-label">{esc(label)}</div>'
        f'<div class="ww-kpi-value">{esc(value)}</div>'
        f'{delta_html}'
        f'</div>'
    )


def sidebar_profile_html(
    brand_title: str,
    display_name: str,
    meta_text: str,
    avatar_text: str | None = None,
) -> str:
    """Build an HTML-escaped sidebar brand & profile block."""
    p = get_palette()
    clean_name = str(display_name or "WW").strip()
    initials = esc((avatar_text or clean_name[:2] or "WW").upper()[:2])
    return (
        f'<div class="ww-sidebar-brand">'
        f'<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="{p["cerulean"]}" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round">'
        f'<polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"></polygon></svg>'
        f'<span>{esc(brand_title)}</span>'
        f'</div>'
        f'<div class="ww-sidebar-profile">'
        f'<div class="ww-avatar">{initials}</div>'
        f'<div><div class="ww-profile-name">{esc(clean_name)}</div>'
        f'<div class="ww-profile-meta">{esc(meta_text)}</div></div>'
        f'</div>'
    )


def inject_theme_css() -> None:
    """Inject full Dark/Light mode CSS with Jet Black, Cerulean Blue, and Neon Rose."""
    p = get_palette()
    st.markdown(
        f"""
        <style>
        #MainMenu {{visibility: hidden;}}
        footer {{visibility: hidden;}}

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

        h1, h2, h3, h4, h5, h6, p, label, .stMarkdown, [data-testid="stMarkdownContainer"] p {{
            color: {p['text']} !important;
        }}
        .stCaption, [data-testid="stCaptionContainer"] p {{
            color: {p['muted']} !important;
        }}

        .block-container {{
            padding-top: 3.4rem;
            padding-bottom: 2.5rem;
            max-width: 1340px;
        }}

        code, kbd {{
            background-color: {p['surface']} !important;
            color: {p['cerulean']} !important;
            border: 1px solid {p['border']} !important;
            border-radius: 6px !important;
            padding: 0.08rem 0.35rem !important;
        }}
        pre, [data-testid="stCode"] pre {{
            background-color: {p['surface']} !important;
            color: {p['text']} !important;
            border: 1px solid {p['border']} !important;
        }}

        div[data-baseweb="input"] > div,
        div[data-baseweb="select"] > div,
        textarea {{
            background-color: {p['input_bg']} !important;
            color: {p['text']} !important;
            border-color: {p['border']} !important;
            border-radius: 8px !important;
        }}
        input, textarea::placeholder {{
            color: {p['text']} !important;
        }}
        textarea::placeholder, input::placeholder {{
            color: {p['muted']} !important;
            opacity: 1 !important;
        }}

        [data-testid="stChatInput"],
        [data-testid="stChatInput"] > div,
        [data-testid="stBottom"],
        [data-testid="stBottom"] > div {{
            background-color: {p['bg']} !important;
            color: {p['text']} !important;
        }}
        [data-testid="stChatInput"] textarea {{
            background-color: {p['input_bg']} !important;
            color: {p['text']} !important;
            border-color: {p['border']} !important;
        }}
        [data-testid="stChatMessage"] {{
            background-color: {p['card']} !important;
            border: 1px solid {p['border']} !important;
            border-radius: 12px !important;
        }}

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
        [data-testid="stSidebar"] [data-testid="stMetric"] {{
            padding: 0.5rem 0.65rem !important;
        }}
        [data-testid="stSidebar"] [data-testid="stMetricValue"] {{
            font-size: 1.05rem !important;
            line-height: 1.25 !important;
        }}
        [data-testid="stSidebar"] [data-testid="stMetricValue"] > div {{
            overflow: visible !important;
            text-overflow: clip !important;
            white-space: nowrap !important;
        }}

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
            filter: brightness(1.08);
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

        .ww-hero {{
            background: linear-gradient(135deg, #09090B 0%, {p['cerulean_deep']} 68%, {p['neon_rose']} 145%);
            border: 1px solid {p['border']};
            color: #FFFFFF;
            padding: 1.1rem 1.3rem;
            border-radius: 14px;
            margin-bottom: 1rem;
        }}
        .ww-hero h1, .ww-hero p {{
            color: #FFFFFF !important;
            margin: 0;
        }}
        .ww-hero h1 {{ font-size: 1.45rem; margin-bottom: 0.25rem; }}
        .ww-hero p {{ font-size: 0.92rem; opacity: 0.92; }}

        .ww-card {{
            background: {p['card']};
            border: 1px solid {p['border']};
            border-left: 4px solid {p['cerulean']};
            border-radius: 12px;
            padding: 0.9rem 1.05rem;
            margin-bottom: 0.7rem;
        }}
        .ww-card-high {{ border-left-color: {p['neon_rose']}; }}
        .ww-card-medium {{ border-left-color: {p['cerulean']}; }}
        .ww-card-low {{ border-left-color: {p['cerulean_deep']}; }}
        .ww-badge {{
            display: inline-block;
            padding: 0.14rem 0.55rem;
            border-radius: 999px;
            font-size: 0.74rem;
            font-weight: 700;
            margin-right: 0.4rem;
        }}
        .ww-badge-high {{ background: {p['rose_soft']}; color: {p['neon_rose']}; }}
        .ww-badge-medium {{ background: {p['cerulean_soft']}; color: {p['cerulean']}; }}
        .ww-badge-low {{ background: {p['cerulean_soft']}; color: {p['cerulean']}; }}
        .ww-badge-teal {{ background: {p['cerulean_soft']}; color: {p['cerulean']}; }}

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

        div[data-testid="stRadio"] div[role="radiogroup"] {{
            display: flex;
            flex-wrap: wrap;
            gap: 6px;
            background: {p['card']};
            padding: 6px;
            border-radius: 12px;
            border: 1px solid {p['border']};
            margin-bottom: 0.75rem;
        }}
        div[data-testid="stRadio"] div[role="radiogroup"] > label {{
            background: {p['surface']};
            border-radius: 8px;
            padding: 6px 13px;
            margin: 0 !important;
            cursor: pointer;
            border: 1px solid {p['border']};
            transition: all 0.15s ease;
        }}
        div[data-testid="stRadio"] div[role="radiogroup"] > label:hover {{
            border-color: {p['cerulean']} !important;
        }}
        div[data-testid="stRadio"] div[role="radiogroup"] > label:has(input:checked) {{
            background: linear-gradient(135deg, {p['cerulean_deep']} 0%, {p['cerulean']} 100%) !important;
            border-color: {p['cerulean']} !important;
        }}
        div[data-testid="stRadio"] div[role="radiogroup"] > label:has(input:checked) p {{
            color: #FFFFFF !important;
            font-weight: 700 !important;
        }}
        div[data-testid="stRadio"] div[role="radiogroup"] > label > div:first-child {{
            display: none !important;
        }}

        div[data-baseweb="tab-list"] {{
            gap: 6px;
            background: {p['card']};
            padding: 6px;
            border-radius: 12px;
            border: 1px solid {p['border']};
            overflow-x: auto;
        }}
        button[data-baseweb="tab"] {{
            border-radius: 8px !important;
            padding: 6px 14px !important;
            font-weight: 600 !important;
            color: {p['muted']} !important;
            white-space: nowrap;
        }}
        button[data-baseweb="tab"][aria-selected="true"] {{
            background: {p['cerulean']} !important;
            color: #FFFFFF !important;
        }}
        div[data-baseweb="tab-highlight"] {{
            display: none !important;
        }}

        @media (max-width: 640px) {{
            .block-container {{
                padding-left: 0.75rem;
                padding-right: 0.75rem;
            }}
            .ww-auth-hero h1 {{
                font-size: 1.4rem;
            }}
            .ww-kpi-value {{
                font-size: 1.25rem;
            }}
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )
