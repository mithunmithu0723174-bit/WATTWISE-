"""SQLite + SQLAlchemy persistence layer for WattWise SaaS.

Manages users, shop profiles, appliance inventories, and admin-controlled
system configurations (city solar yields & default appliance presets).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Generator

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    create_engine,
    event,
    select,
)
from sqlalchemy.orm import DeclarativeBase, Session, relationship, sessionmaker

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "wattwise.db")
DATABASE_URL = f"sqlite:///{DB_PATH}"

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
    echo=False,
    future=True,
)


@event.listens_for(engine, "connect")
def _set_sqlite_pragmas(dbapi_connection: Any, _connection_record: Any) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL;")
    cursor.execute("PRAGMA synchronous=NORMAL;")
    cursor.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


class Base(DeclarativeBase):
    """Base declarative class for WattWise ORM models."""


class User(Base):
    """Registered user account (shop_owner or admin)."""

    __tablename__ = "users"

    id = Column(Integer, primary_key=True, autoincrement=True)
    username = Column(String(80), unique=True, nullable=False, index=True)
    password_hash = Column(String(256), nullable=False)
    role = Column(String(32), nullable=False, default="shop_owner")  # "shop_owner" | "admin"
    shop_name = Column(String(160), nullable=False, default="My Shop")
    city = Column(String(80), nullable=False, default="Bengaluru")
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))

    profile = relationship(
        "ShopProfile",
        back_populates="user",
        uselist=False,
        cascade="all, delete-orphan",
    )
    appliances = relationship(
        "Appliance",
        back_populates="user",
        cascade="all, delete-orphan",
        order_by="Appliance.id",
    )


class ShopProfile(Base):
    """Shop tariff, billing, operating hours, and rooftop configuration."""

    __tablename__ = "shop_profiles"

    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    business_type = Column(String(100), nullable=False, default="Kirana & General Store")
    monthly_bill = Column(Float, nullable=False, default=0.0)
    monthly_units = Column(Float, nullable=False, default=0.0)
    roof_area_sqft = Column(Float, nullable=False, default=300.0)
    operating_days = Column(Integer, nullable=False, default=30)
    open_hour = Column(Integer, nullable=False, default=8)
    close_hour = Column(Integer, nullable=False, default=22)
    tariff_type = Column(String(20), nullable=False, default="flat")  # "flat" | "tod"
    normal_rate = Column(Float, nullable=False, default=6.8)
    peak_rate = Column(Float, nullable=False, default=6.8)
    fixed_charge = Column(Float, nullable=False, default=1075.0)
    duty_tax_pct = Column(Float, nullable=False, default=9.0)
    district = Column(String(80), nullable=False, default="Bengaluru Urban")
    escom = Column(String(20), nullable=False, default="BESCOM")
    sanctioned_load_kw = Column(Float, nullable=False, default=5.0)
    billing_month = Column(String(10), nullable=False, default="2026-11")
    fppca_rate = Column(Float, nullable=False, default=0.0)
    other_adjustments_rs = Column(Float, nullable=False, default=0.0)

    user = relationship("User", back_populates="profile")


class Appliance(Base):
    """Individual appliance entry belonging to a shop owner."""

    __tablename__ = "appliances"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(140), nullable=False)
    watts = Column(Float, nullable=False, default=100.0)
    quantity = Column(Integer, nullable=False, default=1)
    daily_hours = Column(Float, nullable=False, default=8.0)
    peak_hours = Column(Float, nullable=False, default=2.0)
    after_hours = Column(Float, nullable=False, default=0.0)
    category = Column(String(60), nullable=False, default="other")

    user = relationship("User", back_populates="appliances")


class SystemConfig(Base):
    """Admin-controlled platform configurations (city solar yields & appliance presets)."""

    __tablename__ = "system_configs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    config_type = Column(String(40), nullable=False, index=True)  # "city_solar_yield" | "appliance_preset"
    name = Column(String(120), nullable=False)
    peak_sun_hours = Column(Float, nullable=True)
    subsidy_info = Column(Text, nullable=True)
    data_json = Column(Text, nullable=True)
    updated_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


# ---------------------------------------------------------------------------
# Password hashing helpers (PBKDF2-HMAC-SHA256, stdlib)
# ---------------------------------------------------------------------------
def hash_password(password: str) -> str:
    """Hash a plaintext password using PBKDF2-HMAC-SHA256 with a random salt."""
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000).hex()
    return f"pbkdf2_sha256${salt}${digest}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored PBKDF2-HMAC-SHA256 hash."""
    try:
        scheme, salt, expected = stored_hash.split("$", 2)
        if scheme != "pbkdf2_sha256":
            return False
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000).hex()
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


@contextmanager
def get_session() -> Generator[Session, None, None]:
    """Yield a transactional SQLAlchemy session."""
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


# ---------------------------------------------------------------------------
# Reference configuration catalogs (non-user platform metadata only)
# ---------------------------------------------------------------------------
DEFAULT_CITIES: list[dict[str, Any]] = [
    {"name": "Bengaluru", "peak_sun_hours": 4.9, "subsidy_info": "BESCOM commercial rooftop net-metering (unverified rate cap — check Phase 1)."},
    {"name": "Mysuru", "peak_sun_hours": 5.0, "subsidy_info": "CESC commercial rooftop net-metering (check Phase 1)."},
    {"name": "Mangaluru", "peak_sun_hours": 4.6, "subsidy_info": "MESCOM commercial rooftop net-metering (check Phase 1)."},
    {"name": "Hubballi-Dharwad", "peak_sun_hours": 5.1, "subsidy_info": "HESCOM commercial rooftop net-metering (check Phase 1)."},
    {"name": "Kalaburagi", "peak_sun_hours": 5.3, "subsidy_info": "GESCOM commercial rooftop net-metering (check Phase 1)."},
    {"name": "Jaipur", "peak_sun_hours": 5.2, "subsidy_info": "Commercial accelerated depreciation reference."},
    {"name": "Delhi", "peak_sun_hours": 4.8, "subsidy_info": "Delhi Solar Policy commercial net-metering reference."},
    {"name": "Mumbai", "peak_sun_hours": 4.6, "subsidy_info": "MSEDCL / Tata Power commercial net-metering reference."},
    {"name": "Chennai", "peak_sun_hours": 5.0, "subsidy_info": "TNPDCL commercial solar reference."},
    {"name": "Pune", "peak_sun_hours": 5.1, "subsidy_info": "MSEDCL commercial rooftop net-metering reference."},
    {"name": "Hyderabad", "peak_sun_hours": 5.0, "subsidy_info": "TSSPDCL commercial net-metering reference."},
]

DEFAULT_PRESETS: list[dict[str, Any]] = [
    {"name": "Visi-Cooler (240W)", "watts": 240.0, "quantity": 1, "daily_hours": 24.0, "peak_hours": 4.0, "after_hours": 10.0, "category": "Refrigeration"},
    {"name": "Deep Freezer (220W)", "watts": 220.0, "quantity": 1, "daily_hours": 24.0, "peak_hours": 4.0, "after_hours": 10.0, "category": "Refrigeration"},
    {"name": "1.5-Ton Split AC (Non-Inverter, 1650W)", "watts": 1650.0, "quantity": 1, "daily_hours": 9.0, "peak_hours": 3.5, "after_hours": 0.5, "category": "Cooling"},
    {"name": "5-Star Inverter AC (1250W)", "watts": 1250.0, "quantity": 1, "daily_hours": 9.0, "peak_hours": 3.5, "after_hours": 0.0, "category": "Cooling"},
    {"name": "Fluorescent Tube Light (40W)", "watts": 40.0, "quantity": 4, "daily_hours": 14.0, "peak_hours": 4.0, "after_hours": 0.0, "category": "Lighting"},
    {"name": "LED Panel Light (18W)", "watts": 18.0, "quantity": 8, "daily_hours": 14.0, "peak_hours": 4.0, "after_hours": 0.0, "category": "Lighting"},
    {"name": "Ceiling Fan (75W)", "watts": 75.0, "quantity": 4, "daily_hours": 13.0, "peak_hours": 4.0, "after_hours": 0.0, "category": "Ventilation"},
    {"name": "BLDC Ceiling Fan (32W)", "watts": 32.0, "quantity": 4, "daily_hours": 13.0, "peak_hours": 4.0, "after_hours": 0.0, "category": "Ventilation"},
    {"name": "Illuminated Glow-Sign Board (180W)", "watts": 180.0, "quantity": 1, "daily_hours": 12.0, "peak_hours": 4.0, "after_hours": 6.0, "category": "Signage"},
    {"name": "Billing POS & Printer (160W)", "watts": 160.0, "quantity": 1, "daily_hours": 14.0, "peak_hours": 4.0, "after_hours": 0.0, "category": "IT & Billing"},
]


def _ensure_shop_profile_columns() -> None:
    """Add Phase 1 Karnataka tariff columns cleanly to existing SQLite tables."""
    migrations = [
        ("district", "VARCHAR(80) NOT NULL DEFAULT 'Bengaluru Urban'"),
        ("escom", "VARCHAR(20) NOT NULL DEFAULT 'BESCOM'"),
        ("sanctioned_load_kw", "FLOAT NOT NULL DEFAULT 5.0"),
        ("billing_month", "VARCHAR(10) NOT NULL DEFAULT '2026-11'"),
        ("fppca_rate", "FLOAT NOT NULL DEFAULT 0.0"),
        ("other_adjustments_rs", "FLOAT NOT NULL DEFAULT 0.0"),
    ]
    with engine.begin() as conn:
        cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(shop_profiles)").fetchall()}
        for col_name, ddl in migrations:
            if col_name not in cols:
                conn.exec_driver_sql(f"ALTER TABLE shop_profiles ADD COLUMN {col_name} {ddl}")


def init_db() -> None:
    """Create tables if missing and seed platform reference catalogs (never demo users)."""
    Base.metadata.create_all(bind=engine)
    _ensure_shop_profile_columns()
    with get_session() as session:
        existing_cities = session.execute(
            select(SystemConfig).where(SystemConfig.config_type == "city_solar_yield")
        ).scalars().all()
        if not existing_cities:
            for c in DEFAULT_CITIES:
                session.add(
                    SystemConfig(
                        config_type="city_solar_yield",
                        name=c["name"],
                        peak_sun_hours=c["peak_sun_hours"],
                        subsidy_info=c["subsidy_info"],
                    )
                )

        existing_presets = session.execute(
            select(SystemConfig).where(SystemConfig.config_type == "appliance_preset")
        ).scalars().all()
        if not existing_presets:
            for p in DEFAULT_PRESETS:
                session.add(
                    SystemConfig(
                        config_type="appliance_preset",
                        name=p["name"],
                        data_json=json.dumps({
                            "watts": p["watts"],
                            "quantity": p["quantity"],
                            "daily_hours": p["daily_hours"],
                            "peak_hours": p["peak_hours"],
                            "after_hours": p["after_hours"],
                            "category": p["category"],
                        }),
                    )
                )


# ---------------------------------------------------------------------------
# CRUD Helpers
# ---------------------------------------------------------------------------
def get_user_by_username(username: str) -> User | None:
    """Fetch a user by username."""
    with get_session() as session:
        return session.execute(select(User).where(User.username == username.strip().lower())).scalar_one_or_none()


def get_user_by_id(user_id: int) -> User | None:
    """Fetch a user by ID."""
    with get_session() as session:
        return session.execute(select(User).where(User.id == user_id)).scalar_one_or_none()


def has_admin_account() -> bool:
    """Return True if at least one administrator account exists."""
    with get_session() as session:
        row = session.execute(select(User.id).where(User.role == "admin").limit(1)).scalar_one_or_none()
        return row is not None


def authenticate_user(username: str, password: str) -> User | None:
    """Validate credentials against the database and return User or None."""
    user = get_user_by_username(username)
    if user is None or not verify_password(password, user.password_hash):
        return None
    return user


def create_admin_user(username: str, password: str, city: str = "Bengaluru") -> User:
    """Create a real administrator account from an explicit non-default password."""
    clean_username = username.strip().lower()
    if len(clean_username) < 3:
        raise ValueError("Admin username must be at least 3 characters.")
    if len(password) < 8:
        raise ValueError("Admin password must be at least 8 characters.")

    with get_session() as session:
        existing = session.execute(select(User).where(User.username == clean_username)).scalar_one_or_none()
        if existing is not None:
            raise ValueError(f"Username '{clean_username}' is already taken.")
        user = User(
            username=clean_username,
            password_hash=hash_password(password),
            role="admin",
            shop_name="WattWise Administrator",
            city=city.strip() or "Bengaluru",
        )
        session.add(user)
        session.flush()
        return user


def create_shop_user(
    username: str,
    password: str,
    shop_name: str,
    city: str,
    business_type: str = "Kirana & General Store",
    template_name: str | None = None,
) -> User:
    """Register a real shop_owner account, optionally initialized from a data/sample_*.csv template."""
    clean_username = username.strip().lower()
    if len(clean_username) < 3:
        raise ValueError("Username must be at least 3 characters.")
    if len(password) < 6:
        raise ValueError("Password must be at least 6 characters.")

    template_data: dict[str, Any] | None = None
    if template_name and template_name != "Start Blank":
        from calc.catalog import load_sample_presets

        presets = load_sample_presets()
        if template_name not in presets:
            raise ValueError(f"Unknown shop template: {template_name!r}")
        template_data = presets[template_name]

    with get_session() as session:
        existing = session.execute(select(User).where(User.username == clean_username)).scalar_one_or_none()
        if existing is not None:
            raise ValueError(f"Username '{clean_username}' is already taken.")

        user = User(
            username=clean_username,
            password_hash=hash_password(password),
            role="shop_owner",
            shop_name=shop_name.strip() or "My Shop",
            city=city.strip() or "Bengaluru",
        )
        session.add(user)
        session.flush()

        if template_data is not None:
            is_tod = template_data["tariff_mode"] == "tod"
            session.add(
                ShopProfile(
                    user_id=user.id,
                    business_type=business_type or template_data["business_type"],
                    monthly_bill=float(template_data["bill_rs"]),
                    monthly_units=float(template_data["bill_kwh"]),
                    roof_area_sqft=float(template_data["roof_area_sqft"]),
                    operating_days=int(template_data["operating_days"]),
                    open_hour=int(template_data["open_hour"]),
                    close_hour=int(template_data["close_hour"]),
                    tariff_type="tod" if is_tod else "flat",
                    normal_rate=float(template_data["normal_rate_rs"] if is_tod else template_data["flat_rate_rs"]),
                    peak_rate=float(template_data["peak_rate_rs"] if is_tod else template_data["flat_rate_rs"]),
                    fixed_charge=float(template_data["fixed_charge_rs"]),
                    duty_tax_pct=float(template_data.get("duty_tax_pct", template_data.get("duty_pct", 9.0))),
                    district=str(template_data.get("district") or city.strip() or "Bengaluru Urban"),
                    escom=str(template_data.get("escom") or "BESCOM"),
                    sanctioned_load_kw=float(template_data.get("sanctioned_load_kw", 5.0)),
                    billing_month=str(template_data.get("billing_month") or "2026-11"),
                    fppca_rate=0.0,
                    other_adjustments_rs=0.0,
                )
            )
            for _, row in template_data["appliances_df"].iterrows():
                session.add(
                    Appliance(
                        user_id=user.id,
                        name=str(row["name"]),
                        watts=float(row["watts"]),
                        quantity=int(row["qty"]),
                        daily_hours=float(row["hours_per_day"]),
                        peak_hours=float(row["peak_hours"]),
                        after_hours=float(row["after_hours"]),
                        category=str(row["category"]),
                    )
                )
        else:
            session.add(
                ShopProfile(
                    user_id=user.id,
                    business_type=business_type,
                    monthly_bill=0.0,
                    monthly_units=0.0,
                    roof_area_sqft=300.0,
                    operating_days=30,
                    open_hour=8,
                    close_hour=21,
                    tariff_type="flat",
                    normal_rate=6.8,
                    peak_rate=6.8,
                    fixed_charge=1075.0,
                    duty_tax_pct=9.0,
                    district=city.strip() or "Bengaluru Urban",
                    escom="BESCOM",
                    sanctioned_load_kw=5.0,
                    billing_month="2026-11",
                    fppca_rate=0.0,
                    other_adjustments_rs=0.0,
                )
            )
        return user


def get_shop_data(user_id: int) -> tuple[User | None, ShopProfile | None, list[Appliance]]:
    """Return (User, ShopProfile, list[Appliance]) for a given user_id."""
    with get_session() as session:
        user = session.execute(select(User).where(User.id == user_id)).scalar_one_or_none()
        profile = session.execute(select(ShopProfile).where(ShopProfile.user_id == user_id)).scalar_one_or_none()
        appliances = list(
            session.execute(
                select(Appliance).where(Appliance.user_id == user_id).order_by(Appliance.id)
            ).scalars().all()
        )
        return user, profile, appliances


def save_shop_profile(
    user_id: int,
    *,
    shop_name: str,
    city: str,
    business_type: str,
    monthly_bill: float,
    monthly_units: float,
    roof_area_sqft: float,
    operating_days: int,
    open_hour: int,
    close_hour: int,
    tariff_type: str,
    normal_rate: float,
    peak_rate: float,
    fixed_charge: float,
    duty_tax_pct: float,
    district: str | None = None,
    escom: str | None = None,
    sanctioned_load_kw: float | None = None,
    billing_month: str | None = None,
    fppca_rate: float | None = None,
    other_adjustments_rs: float | None = None,
) -> None:
    """Persist updated shop profile and user shop_name/city to SQLite."""
    with get_session() as session:
        user = session.execute(select(User).where(User.id == user_id)).scalar_one_or_none()
        if user is not None:
            user.shop_name = shop_name.strip() or user.shop_name
            user.city = city.strip() or user.city

        profile = session.execute(select(ShopProfile).where(ShopProfile.user_id == user_id)).scalar_one_or_none()
        if profile is None:
            profile = ShopProfile(user_id=user_id)
            session.add(profile)

        profile.business_type = business_type
        profile.monthly_bill = float(monthly_bill)
        profile.monthly_units = float(monthly_units)
        profile.roof_area_sqft = float(roof_area_sqft)
        profile.operating_days = int(operating_days)
        profile.open_hour = int(open_hour)
        profile.close_hour = int(close_hour)
        profile.tariff_type = tariff_type
        profile.normal_rate = float(normal_rate)
        profile.peak_rate = float(peak_rate)
        profile.fixed_charge = float(fixed_charge)
        profile.duty_tax_pct = float(duty_tax_pct)
        if district is not None:
            profile.district = str(district).strip() or profile.district
        if escom is not None:
            profile.escom = str(escom).strip().upper() or profile.escom
        if sanctioned_load_kw is not None:
            profile.sanctioned_load_kw = float(sanctioned_load_kw)
        if billing_month is not None:
            profile.billing_month = str(billing_month).strip() or profile.billing_month
        if fppca_rate is not None:
            profile.fppca_rate = float(fppca_rate)
        if other_adjustments_rs is not None:
            profile.other_adjustments_rs = float(other_adjustments_rs)


def replace_appliances(user_id: int, items: list[dict[str, Any]]) -> None:
    """Replace all saved appliances for a user with the edited list."""
    with get_session() as session:
        existing = session.execute(select(Appliance).where(Appliance.user_id == user_id)).scalars().all()
        for row in existing:
            session.delete(row)
        session.flush()

        for item in items:
            daily_hrs = min(24.0, max(0.0, float(item.get("daily_hours", 0.0))))
            raw_ah = item.get("after_hours", 0.0)
            after_hrs = min(daily_hrs, max(0.0, 0.0 if isinstance(raw_ah, bool) else float(raw_ah)))
            session.add(
                Appliance(
                    user_id=user_id,
                    name=str(item.get("name", "Unnamed Appliance")).strip() or "Unnamed Appliance",
                    watts=max(0.0, float(item.get("watts", 0.0))),
                    quantity=max(0, int(item.get("quantity", 1))),
                    daily_hours=daily_hrs,
                    peak_hours=min(daily_hrs, max(0.0, float(item.get("peak_hours", 0.0)))),
                    after_hours=after_hrs,
                    category=str(item.get("category", "other")).strip() or "other",
                )
            )


def get_city_solar_yields() -> list[dict[str, Any]]:
    """Return all admin-configured city solar yields."""
    with get_session() as session:
        rows = session.execute(
            select(SystemConfig)
            .where(SystemConfig.config_type == "city_solar_yield")
            .order_by(SystemConfig.name)
        ).scalars().all()
        return [
            {
                "id": r.id,
                "city": r.name,
                "peak_sun_hours": float(r.peak_sun_hours or 4.5),
                "subsidy_info": r.subsidy_info or "",
            }
            for r in rows
        ]


def upsert_city_solar_yield(city: str, peak_sun_hours: float, subsidy_info: str) -> None:
    """Add or update a city solar yield entry."""
    clean_city = city.strip()
    if not clean_city:
        raise ValueError("City name cannot be empty.")
    with get_session() as session:
        existing = session.execute(
            select(SystemConfig).where(
                SystemConfig.config_type == "city_solar_yield",
                SystemConfig.name == clean_city,
            )
        ).scalar_one_or_none()
        if existing is None:
            session.add(
                SystemConfig(
                    config_type="city_solar_yield",
                    name=clean_city,
                    peak_sun_hours=float(peak_sun_hours),
                    subsidy_info=subsidy_info.strip(),
                )
            )
        else:
            existing.peak_sun_hours = float(peak_sun_hours)
            existing.subsidy_info = subsidy_info.strip()
            existing.updated_at = datetime.now(timezone.utc)


def delete_city_solar_yield(config_id: int) -> None:
    """Delete a city solar yield entry by ID."""
    with get_session() as session:
        row = session.execute(select(SystemConfig).where(SystemConfig.id == config_id)).scalar_one_or_none()
        if row is not None:
            session.delete(row)


def get_appliance_presets() -> list[dict[str, Any]]:
    """Return all admin-configured appliance presets."""
    with get_session() as session:
        rows = session.execute(
            select(SystemConfig)
            .where(SystemConfig.config_type == "appliance_preset")
            .order_by(SystemConfig.name)
        ).scalars().all()
        result: list[dict[str, Any]] = []
        for r in rows:
            payload = json.loads(r.data_json) if r.data_json else {}
            result.append({
                "id": r.id,
                "name": r.name,
                "watts": float(payload.get("watts", 100.0)),
                "quantity": int(payload.get("quantity", 1)),
                "daily_hours": float(payload.get("daily_hours", 8.0)),
                "peak_hours": float(payload.get("peak_hours", 2.0)),
                "after_hours": (
                    0.0
                    if isinstance(payload.get("after_hours", 0.0), bool)
                    else float(payload.get("after_hours", 0.0))
                ),
                "category": str(payload.get("category", "other")),
            })
        return result


def upsert_appliance_preset(
    name: str,
    watts: float,
    quantity: int,
    daily_hours: float,
    peak_hours: float,
    after_hours: float,
    category: str,
) -> None:
    """Add or update an admin-controlled appliance preset."""
    clean_name = name.strip()
    if not clean_name:
        raise ValueError("Preset name cannot be empty.")
    ah_val = 0.0 if isinstance(after_hours, bool) else min(float(daily_hours), max(0.0, float(after_hours)))
    payload = json.dumps({
        "watts": float(watts),
        "quantity": int(quantity),
        "daily_hours": float(daily_hours),
        "peak_hours": float(peak_hours),
        "after_hours": ah_val,
        "category": category.strip() or "other",
    })
    with get_session() as session:
        existing = session.execute(
            select(SystemConfig).where(
                SystemConfig.config_type == "appliance_preset",
                SystemConfig.name == clean_name,
            )
        ).scalar_one_or_none()
        if existing is None:
            session.add(
                SystemConfig(
                    config_type="appliance_preset",
                    name=clean_name,
                    data_json=payload,
                )
            )
        else:
            existing.data_json = payload
            existing.updated_at = datetime.now(timezone.utc)


def delete_appliance_preset(config_id: int) -> None:
    """Delete an appliance preset by ID."""
    with get_session() as session:
        row = session.execute(select(SystemConfig).where(SystemConfig.id == config_id)).scalar_one_or_none()
        if row is not None:
            session.delete(row)


def get_all_shops_with_details() -> list[tuple[User, ShopProfile | None, list[Appliance]]]:
    """Fetch all shop_owner accounts with their profile and appliances for the Admin portal."""
    with get_session() as session:
        users = session.execute(
            select(User).where(User.role == "shop_owner").order_by(User.created_at.desc())
        ).scalars().all()
        out: list[tuple[User, ShopProfile | None, list[Appliance]]] = []
        for u in users:
            profile = session.execute(select(ShopProfile).where(ShopProfile.user_id == u.id)).scalar_one_or_none()
            appliances = list(
                session.execute(select(Appliance).where(Appliance.user_id == u.id).order_by(Appliance.id)).scalars().all()
            )
            out.append((u, profile, appliances))
        return out
