"""Role-based authentication & Login/Register UI for WattWise (real accounts only)."""

from __future__ import annotations

from typing import Any

import streamlit as st

from calc.catalog import load_sample_presets
from database import (
    User,
    authenticate_user as db_authenticate_user,
    create_shop_user,
    get_city_solar_yields,
    has_admin_account,
)
from theme import get_palette, render_theme_toggle


def _user_to_dict(user: User) -> dict[str, Any]:
    return {
        "id": user.id,
        "username": user.username,
        "role": user.role,
        "shop_name": user.shop_name,
        "city": user.city,
    }


def authenticate_user(username: str, password: str) -> dict[str, Any] | None:
    """Validate credentials against SQLite and return user dict if valid."""
    user = db_authenticate_user(username, password)
    if user is None:
        return None
    return _user_to_dict(user)


def login_user(user_dict: dict[str, Any]) -> None:
    """Store authenticated user in Streamlit session state."""
    st.session_state["auth_user"] = user_dict
    st.session_state["cache_epoch"] = int(st.session_state.get("cache_epoch", 0)) + 1
    st.session_state.pop("chat_history", None)


def logout_user() -> None:
    """Clear authenticated user and session state."""
    st.session_state.pop("auth_user", None)
    st.session_state.pop("chat_history", None)


def get_current_user() -> dict[str, Any] | None:
    """Return the currently logged-in user dict or None."""
    return st.session_state.get("auth_user")


def render_auth_screen() -> None:
    """Render real-world Login & Shop Registration screen (no demo accounts)."""
    p = get_palette()
    _, top_right = st.columns([5, 1.2])
    with top_right:
        render_theme_toggle(key="theme_toggle_auth")

    _, col_center, _ = st.columns([1, 1.55, 1])
    with col_center:
        st.markdown(
            f"""
            <div class="ww-auth-hero">
                <div class="ww-brand-badge">
                    <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="{p['cerulean']}" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round">
                        <polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"></polygon>
                    </svg>
                    <span>WattWise</span>
                </div>
                <h1>Shop Electricity &amp; Solar Intelligence</h1>
                <p>Track monthly electricity bills, uncover appliance waste, and evaluate rooftop solar with transparent formulas.</p>
            </div>
            """,
            unsafe_allow_html=True,
        )

        st.write("")
        tab_login, tab_register = st.tabs(["Sign In", "Create Shop Account"])

        with tab_login:
            with st.form("login_form", clear_on_submit=False):
                username = st.text_input("Username", placeholder="Enter your username")
                password = st.text_input("Password", type="password", placeholder="Enter your password")
                submitted = st.form_submit_button("Sign In", use_container_width=True, type="primary")
                if submitted:
                    if not username.strip() or not password:
                        st.error("Please enter both username and password.")
                    else:
                        user_dict = authenticate_user(username, password)
                        if user_dict is None:
                            st.error("Invalid username or password.")
                        else:
                            login_user(user_dict)
                            st.rerun()

            if not has_admin_account():
                st.caption(
                    "First-time platform administrator setup: run `python create_admin.py` "
                    "from the server terminal to create an admin account."
                )

        with tab_register:
            cities = [c["city"] for c in get_city_solar_yields()] or [
                "Bengaluru",
                "Mysuru",
                "Mangaluru",
                "Hubballi-Dharwad",
                "Kalaburagi",
            ]
            business_types = [
                "Kirana & General Store",
                "Medical / Pharmacy",
                "Bakery & Cafe",
                "Salon & Parlour",
                "Electronics & Mobile Shop",
                "Clothing & Retail Showroom",
                "Cold Storage / Dairy",
            ]
            template_names = ["Start Blank", *load_sample_presets().keys()]
            with st.form("register_form", clear_on_submit=False):
                new_shop_name = st.text_input("Shop Name", placeholder="e.g. Sri Lakshmi Provision Store")
                r1, r2 = st.columns(2)
                with r1:
                    new_city = st.selectbox("City", options=cities)
                with r2:
                    new_btype = st.selectbox("Business Type", options=business_types)
                template_choice = st.selectbox(
                    "Optional Starter Appliance Template (from data/sample_*.csv)",
                    options=template_names,
                    help="Start blank to enter your own bill & appliances, or pre-fill from a shop category template.",
                )
                new_username = st.text_input("Username", placeholder="Choose a unique username (min 3 chars)")
                new_password = st.text_input("Password", type="password", placeholder="Minimum 6 characters")
                reg_submit = st.form_submit_button("Create Shop Account", use_container_width=True, type="primary")

                if reg_submit:
                    if len(new_username.strip()) < 3 or len(new_password) < 6:
                        st.error("Please provide a username (at least 3 characters) and password (at least 6 characters).")
                    else:
                        try:
                            created = create_shop_user(
                                username=new_username,
                                password=new_password,
                                shop_name=new_shop_name,
                                city=new_city,
                                business_type=new_btype,
                                template_name=None if template_choice == "Start Blank" else template_choice,
                            )
                            login_user(_user_to_dict(created))
                            st.success("Account created! Opening your Shop Portal...")
                            st.rerun()
                        except ValueError as exc:
                            st.error(str(exc))
