"""Pydantic v2 request and response schemas for WattWise FastAPI endpoints."""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")


def _sanitize_text(val: str, max_len: int = 160) -> str:
    cleaned = _CTRL_RE.sub(" ", val).strip()
    return cleaned[:max_len]


class ApplianceIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=160)
    watts: float = Field(..., ge=0.0, le=100_000.0)
    qty: int = Field(1, ge=0, le=1000)
    hours_per_day: float = Field(..., ge=0.0, le=24.0)
    peak_hours: float = Field(0.0, ge=0.0, le=24.0)
    after_hours: float = Field(0.0, ge=0.0, le=24.0)
    category: str = Field("Other", max_length=64)

    @field_validator("name", "category", mode="before")
    @classmethod
    def _clean_names(cls, v: Any) -> str:
        return _sanitize_text(str(v or ""))

    @field_validator("after_hours")
    @classmethod
    def _cap_after_hours(cls, v: float, info: Any) -> float:
        hrs = float(info.data.get("hours_per_day", 24.0))
        return min(float(v), hrs)

    @field_validator("peak_hours")
    @classmethod
    def _cap_peak_hours(cls, v: float, info: Any) -> float:
        hrs = float(info.data.get("hours_per_day", 24.0))
        return min(float(v), hrs)


class KarnatakaBillIn(BaseModel):
    district_or_escom: str = Field("Bengaluru Urban", min_length=2, max_length=80)
    sanctioned_load_kw: float = Field(5.0, gt=0.0, le=1000.0)
    units_kwh: float = Field(1559.0, ge=0.0, le=500_000.0)
    billing_month: str = Field("2026-11", pattern=r"^\d{4}-\d{2}$")
    fppca_rs_per_kwh: float | None = Field(None, ge=-10.0, le=10.0)
    other_adjustments_rs: float = Field(0.0, ge=-50_000.0, le=100_000.0)
    fy25_avg_monthly_kwh: float | None = Field(None, ge=0.0, le=500_000.0)
    rural_panchayat_rebate: bool = False
    demand_based_optional: bool = False
    tax_base: Literal["energy_and_fixed", "all_current_charges", "energy_only"] = "energy_and_fixed"
    actual_bill_rs: float | None = Field(None, ge=0.0, le=5_000_000.0)


class AuditRequest(BaseModel):
    shop_id: int | None = None
    shop_name: str = Field("My Kirana Shop", min_length=1, max_length=160)
    business_type: str = Field("Kirana / Grocery", max_length=100)
    district: str = Field("Bengaluru Urban", min_length=2, max_length=80)
    sanctioned_load_kw: float = Field(5.0, gt=0.0, le=1000.0)
    billing_month: str = Field("2026-11", pattern=r"^\d{4}-\d{2}$")
    actual_kwh: float = Field(1559.0, ge=0.0, le=500_000.0)
    actual_bill_rs: float = Field(13273.0, ge=0.0, le=5_000_000.0)
    operating_days: int = Field(30, ge=1, le=31)
    open_hours: float = Field(14.0, gt=0.0, le=24.0)
    roof_area_sqft: float = Field(320.0, ge=0.0, le=100_000.0)
    fppca_rs_per_kwh: float | None = Field(None, ge=-10.0, le=10.0)
    other_adjustments_rs: float = Field(0.0, ge=-50_000.0, le=100_000.0)
    demand_based_optional: bool = False
    rural_panchayat_rebate: bool = False
    tax_base: Literal["energy_and_fixed", "all_current_charges", "energy_only"] = "energy_and_fixed"
    appliances: list[ApplianceIn] = Field(default_factory=list, max_length=200)

    @field_validator("shop_name", "business_type", "district", mode="before")
    @classmethod
    def _clean_fields(cls, v: Any) -> str:
        return _sanitize_text(str(v or ""))


class ScheduleCompareRequest(BaseModel):
    before_appliances: list[ApplianceIn] = Field(..., max_length=200)
    after_appliances: list[ApplianceIn] = Field(..., max_length=200)
    district: str = Field("Bengaluru Urban", min_length=2, max_length=80)
    sanctioned_load_kw: float = Field(5.0, gt=0.0, le=1000.0)
    billing_month: str = Field("2026-11", pattern=r"^\d{4}-\d{2}$")
    operating_days: int = Field(30, ge=1, le=31)


class SolarEvalRequest(BaseModel):
    district: str = Field("Bengaluru Urban", min_length=2, max_length=80)
    monthly_kwh: float = Field(1559.0, ge=0.0, le=500_000.0)
    roof_area_sqft: float = Field(320.0, ge=0.0, le=100_000.0)
    sanctioned_load_kw: float = Field(5.0, gt=0.0, le=1000.0)
    billing_month: str = Field("2026-11", pattern=r"^\d{4}-\d{2}$")
    actual_bill_rs: float | None = Field(None, ge=0.0, le=5_000_000.0)
    system_kwp: float | None = Field(None, ge=0.0, le=1000.0)
    battery_kwh: float | None = Field(None, ge=0.0, le=500.0)
    solar_cost_per_kwp_rs: float = Field(55000.0, ge=10000.0, le=200000.0)
    battery_cost_per_kwh_rs: float = Field(15000.0, ge=2000.0, le=100000.0)
    roof_usable_factor: float = Field(0.75, ge=0.2, le=1.0)
    roof_sqm_per_kwp: float = Field(7.0, ge=4.0, le=20.0)
    solar_degradation_pct: float = Field(0.5, ge=0.0, le=3.0)
    grid_co2_kg_per_kwh: float = Field(0.82, ge=0.0, le=2.0)
    tariff_escalation_pct: float = Field(3.0, ge=0.0, le=15.0)
    solar_om_pct: float = Field(1.0, ge=0.0, le=10.0)
    lifetime_years: int = Field(15, ge=5, le=30)


class ExplainRequest(BaseModel):
    audit_result: dict[str, Any]


class RegisterRequest(BaseModel):
    email: str = Field(..., min_length=4, max_length=255)
    password: str = Field(..., min_length=8, max_length=128)
    preferred_lang: Literal["en", "kn"] = "en"
    shop_name: str = Field("My Kirana Shop", min_length=1, max_length=160)
    district: str = Field("Bengaluru Urban", min_length=2, max_length=80)

    @field_validator("email", mode="before")
    @classmethod
    def _norm_email(cls, v: Any) -> str:
        text = str(v or "").strip().lower()
        if "@" not in text or "." not in text.split("@")[-1]:
            raise ValueError("Invalid email address")
        return text

    @field_validator("shop_name", "district", mode="before")
    @classmethod
    def _clean_text(cls, v: Any) -> str:
        return _sanitize_text(str(v or ""))


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=4, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("email", mode="before")
    @classmethod
    def _norm_email(cls, v: Any) -> str:
        return str(v or "").strip().lower()


class ShopCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=160)
    business_type: str = Field("Kirana / Grocery", max_length=100)
    district: str = Field("Bengaluru Urban", min_length=2, max_length=80)
    sanctioned_load_kw: float = Field(5.0, gt=0.0, le=1000.0)
    open_hours_per_day: float = Field(14.0, gt=0.0, le=24.0)
    operating_days: int = Field(30, ge=1, le=31)
    roof_area_m2: float = Field(29.73, ge=0.0, le=10_000.0)

    @field_validator("name", "business_type", "district", mode="before")
    @classmethod
    def _clean_shop(cls, v: Any) -> str:
        return _sanitize_text(str(v or ""))


class ShopUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=160)
    business_type: str | None = Field(None, max_length=100)
    district: str | None = Field(None, min_length=2, max_length=80)
    sanctioned_load_kw: float | None = Field(None, gt=0.0, le=1000.0)
    open_hours_per_day: float | None = Field(None, gt=0.0, le=24.0)
    operating_days: int | None = Field(None, ge=1, le=31)
    roof_area_m2: float | None = Field(None, ge=0.0, le=10_000.0)


class BillCreate(BaseModel):
    billing_month: str = Field(..., pattern=r"^\d{4}-\d{2}$")
    units_kwh: float = Field(..., ge=0.0, le=500_000.0)
    total_bill_inr: float = Field(..., ge=0.0, le=5_000_000.0)
    fppca_rs_per_kwh: float | None = Field(None, ge=-10.0, le=10.0)
    other_adjustments_rs: float = Field(0.0, ge=-50_000.0, le=100_000.0)
    source: Literal["manual", "ocr"] = "manual"
    ocr_confirmed: bool = True
    consent: bool = False


class FppcaUpdateIn(BaseModel):
    escom: Literal["BESCOM", "MESCOM", "CESC", "HESCOM", "GESCOM"]
    billing_month: str = Field(..., pattern=r"^\d{4}-\d{2}$")
    fppca_inr_per_kwh: float = Field(..., ge=-10.0, le=10.0)
    source_url: str = Field(..., min_length=8, max_length=500)
    effective_date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    last_checked_date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    verification_status: Literal["verified", "unverified"] = "verified"


class TariffUpdateIn(BaseModel):
    escom: Literal["BESCOM", "MESCOM", "CESC", "HESCOM", "GESCOM"]
    category: str = Field("LT-3(a)", max_length=24)
    effective_date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    last_checked_date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    source_url: str = Field(..., min_length=8, max_length=500)
    verification_status: Literal["verified", "unverified"] = "verified"
    energy_rate_inr: float = Field(..., ge=0.0, le=50.0)
    fixed_charge_per_kw_inr: float = Field(..., ge=0.0, le=5000.0)
    electricity_tax_pct: float = Field(9.0, ge=0.0, le=50.0)
    pg_surcharge_inr: float = Field(0.35, ge=0.0, le=10.0)
    tod_allowed: bool = False
    notes: str = Field("", max_length=500)


class ShopChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=1000)
    lang: Literal["en", "kn"] = "en"
    untrusted_bill_text: str | None = Field(None, max_length=1500)

    @field_validator("message", mode="before")
    @classmethod
    def _clean_msg(cls, v: Any) -> str:
        return _sanitize_text(str(v or ""), max_len=1000)

    @field_validator("untrusted_bill_text", mode="before")
    @classmethod
    def _clean_ocr_text(cls, v: Any) -> str | None:
        if v is None:
            return None
        return _sanitize_text(str(v), max_len=1500)
