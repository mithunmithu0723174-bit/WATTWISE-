"""Role-based authentication & SaaS Login/Register UI for WattWise."""

from __future__ import annotations

from typing import Any

import streamlit as st

from database import (
    User,
    create_shop_user,
    get_city_solar_yields,
    get_user_by_username,
    verify_password,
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
    user = get_user_by_username(username)
    if user is None:
        return None
    if not verify_password(password, user.password_hash):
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
    """Render the enterprise Login / Register / One-Click Demo entry screen."""
    p = get_palette()
    _, top_right = st.columns([5, 1.2])
    with top_right:
        render_theme_toggle(key="theme_toggle_auth")

    col_left, col_center, col_right = st.columns([1, 1.5, 1])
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
                <p>Identify hidden energy waste, optimize Time-of-Day tariffs, and size rooftop solar for Indian retail businesses.</p>
            </div>
            """,
            unsafe_allow_html=True,
        )

        # Quick One-Click Demo Login for Hackathon Judges
        st.markdown('<div class="ww-demo-card">', unsafe_allow_html=True)
        st.markdown("**Quick Demo Access** — Explore immediately with pre-seeded data:")
        d1, d2 = st.columns(2)
        with d1:
            if st.button("Demo Shop Owner (Kirana)", use_container_width=True, type="primary"):
                user = get_user_by_username("kirana_demo")
                if user is not None:
                    login_user(_user_to_dict(user))
                    st.rerun()
        with d2:
            if st.button("Demo Platform Admin", use_container_width=True):
                user = get_user_by_username("admin")
                if user is not None:
                    login_user(_user_to_dict(user))
                    st.rerun()
        st.markdown("</div>", unsafe_allow_html=True)

        st.write("")
        tab_login, tab_register = st.tabs(["Sign In", "Create Shop Account"])

        with tab_login:
            with st.form("login_form", clear_on_submit=False):
                username = st.text_input("Username", placeholder="e.g. kirana_demo or admin")
                password = st.text_input("Password", type="password", placeholder="Enter password")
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

        with tab_register:
            cities = [c["city"] for c in get_city_solar_yields()] or ["Jaipur", "Delhi", "Mumbai", "Bengaluru"]
            business_types = [
                "Kirana & General Store",
                "Medical / Pharmacy",
                "Bakery & Cafe",
                "Salon & Parlour",
                "Electronics & Mobile Shop",
                "Clothing & Retail Showroom",
                "Cold Storage / Dairy",
            ]
            with st.form("register_form", clear_on_submit=False):
                new_shop_name = st.text_input("Shop Name", placeholder="e.g. Patel Supermart")
                r1, r2 = st.columns(2)
                with r1:
                    new_city = st.selectbox("City", options=cities)
                with r2:
                    new_btype = st.selectbox("Business Type", options=business_types)
                new_username = st.text_input("Username", placeholder="Choose a unique username")
                new_password = st.text_input("Password", type="password", placeholder="Minimum 6 characters")
                reg_submit = st.form_submit_button("Create Account & Launch", use_container_width=True, type="primary")

                if reg_submit:
                    if not new_username.strip() or len(new_password) < 4:
                        st.error("Please provide a valid username and password (at least 4 characters).")
                    else:
                        try:
                            created = create_shop_user(
                                username=new_username,
                                password=new_password,
                                shop_name=new_shop_name,
                                city=new_city,
                                business_type=new_btype,
                            )
                            login_user(_user_to_dict(created))
                            st.success("Account created! Redirecting to your Shop Portal...")
                            st.rerun()
                        except ValueError as exc:
                            st.error(str(exc))
