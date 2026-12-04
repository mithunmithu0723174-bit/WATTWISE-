"""WattWise — Multi-Role SaaS Electricity & Solar Intelligence Platform."""

from __future__ import annotations

import streamlit as st

from auth import get_current_user, render_auth_screen
from database import init_db
from theme import inject_theme_css
from views.admin_portal import render_admin_portal
from views.shop_portal import render_shop_portal

st.set_page_config(
    page_title="WattWise — Shop Electricity & Solar SaaS",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded",
)


@st.cache_resource(show_spinner=False)
def _ensure_db_initialized() -> bool:
    """Run schema creation & seeding once per server process."""
    init_db()
    return True


def main() -> None:
    """Initialize SQLite DB once, apply Dark/White theme, and route by auth role."""
    _ensure_db_initialized()
    inject_theme_css()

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
