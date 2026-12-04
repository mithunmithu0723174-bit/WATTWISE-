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


def main() -> None:
    """Initialize SQLite DB, apply Dark/White theme, and route by auth role."""
    init_db()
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
