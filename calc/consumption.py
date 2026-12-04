"""Consumption estimation, bill calibration, and tariff costing for WattWise.

All calculations are purely deterministic and return explicit ``formula`` strings
so the Streamlit transparency panel can display the exact math to shop owners.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import math
from typing import Any

import numpy as np
import pandas as pd

REQUIRED_COLUMNS: tuple[str, ...] = (
    "name",
    "watts",
    "qty",
    "hours_per_day",
    "peak_hours",
    "after_hours",
    "category",
)

DEFAULT_DAYS_PER_MONTH: float = 30.0
_FALSE_STRINGS: frozenset[str] = frozenset({"false", "no", "n", "off", ""})
_TRUE_STRINGS: frozenset[str] = frozenset({"true", "yes", "y", "on"})


@dataclass(frozen=True)
class TariffSpec:
    """Normalized tariff specification for flat or Time-of-Day (ToD) billing."""

    tariff_type: str  # "flat" or "tod"
    flat_rate: float | None = None
    peak_rate: float | None = None
    off_peak_rate: float | None = None
    fixed_charge: float = 0.0


def extract_dataframe(df_or_result: pd.DataFrame | Mapping[str, Any]) -> pd.DataFrame:
    """Extract a DataFrame from either a DataFrame or a calc result dict."""
    if isinstance(df_or_result, pd.DataFrame):
        return df_or_result
    if isinstance(df_or_result, Mapping) and isinstance(df_or_result.get("df"), pd.DataFrame):
        return df_or_result["df"]
    raise TypeError(
        "Expected a pandas DataFrame or a result dictionary containing a 'df' DataFrame."
    )


def _is_bool_like(value: Any) -> bool:
    return isinstance(value, (bool, np.bool_))


def _parse_after_hours(value: Any, hours_per_day: float) -> tuple[float, bool]:
    """Parse numeric after-hours duration (0..hours_per_day) with legacy bool support.

    Returns ``(after_hours_float, is_legacy_bool_true)``.
    """
    if _is_bool_like(value):
        return (hours_per_day, True) if bool(value) else (0.0, False)
    if value is None or pd.isna(value):
        return (0.0, False)
    if isinstance(value, (int, float)):
        num = float(value)
        if not math.isfinite(num):
            raise ValueError(f"Invalid numeric value for 'after_hours': {value!r}")
        if num < 0.0:
            raise ValueError("Column 'after_hours' cannot contain negative values.")
        if num > hours_per_day:
            raise ValueError("Column 'after_hours' cannot exceed 'hours_per_day'.")
        return (num, False)
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in _FALSE_STRINGS:
            return (0.0, False)
        if normalized in _TRUE_STRINGS:
            return (hours_per_day, True)
        try:
            num = float(normalized)
        except ValueError as exc:
            raise ValueError(f"Invalid value for 'after_hours': {value!r}") from exc
        if not math.isfinite(num):
            raise ValueError(f"Invalid numeric value for 'after_hours': {value!r}")
        if num < 0.0:
            raise ValueError("Column 'after_hours' cannot contain negative values.")
        if num > hours_per_day:
            raise ValueError("Column 'after_hours' cannot exceed 'hours_per_day'.")
        return (num, False)
    raise ValueError(f"Invalid value for 'after_hours': {value!r}")


def _validate_positive_days(days_per_month: float) -> float:
    """Validate that days_per_month is a finite positive number."""
    if isinstance(days_per_month, bool) or not isinstance(days_per_month, (int, float)):
        raise ValueError(f"days_per_month must be numeric, got {days_per_month!r}")
    days = float(days_per_month)
    if not math.isfinite(days) or days <= 0:
        raise ValueError(f"days_per_month must be > 0, got {days_per_month!r}")
    return days


def _validate_non_negative_number(value: Any, label: str) -> float:
    """Validate that a scalar value is finite and non-negative."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be numeric, got {value!r}")
    num = float(value)
    if not math.isfinite(num) or num < 0:
        raise ValueError(f"{label} must be finite and >= 0, got {value!r}")
    return num


def validate_appliance_df(df: pd.DataFrame | Mapping[str, Any]) -> pd.DataFrame:
    """Validate required appliance columns and return a clean, normalized copy."""
    raw_df = extract_dataframe(df)
    missing = [col for col in REQUIRED_COLUMNS if col not in raw_df.columns]
    if missing:
        raise ValueError(f"Missing required appliance columns: {missing}")

    clean_df = raw_df.copy()

    if clean_df.empty:
        # Ensure consistent column dtypes even for an empty table.
        for col in ("watts", "qty", "hours_per_day", "peak_hours", "after_hours"):
            clean_df[col] = pd.Series(dtype=float)
        clean_df["name"] = pd.Series(dtype=str)
        clean_df["category"] = pd.Series(dtype=str)
        return clean_df

    for col in ("watts", "qty", "hours_per_day", "peak_hours"):
        numeric_col = pd.to_numeric(clean_df[col], errors="coerce")
        if numeric_col.isna().any() or not numeric_col.map(math.isfinite).all():
            raise ValueError(f"Column '{col}' contains non-numeric, infinite, or missing values.")
        if (numeric_col < 0).any():
            raise ValueError(f"Column '{col}' cannot contain negative values.")
        clean_df[col] = numeric_col.astype(float)

    if (clean_df["hours_per_day"] > 24.0).any():
        raise ValueError("Column 'hours_per_day' cannot exceed 24 hours.")
    if (clean_df["peak_hours"] > clean_df["hours_per_day"]).any():
        raise ValueError("Column 'peak_hours' cannot exceed 'hours_per_day'.")

    raw_ah = list(clean_df["after_hours"])
    all_legacy_bool = all(
        _is_bool_like(v)
        or (isinstance(v, str) and v.strip().lower() in (_FALSE_STRINGS | _TRUE_STRINGS))
        for v in raw_ah
    )
    if all_legacy_bool:
        clean_df["after_hours"] = [
            bool(v) if _is_bool_like(v) else (v.strip().lower() in _TRUE_STRINGS)
            for v in raw_ah
        ]
        if "_after_hours_legacy_full" in clean_df.columns:
            clean_df = clean_df.drop(columns=["_after_hours_legacy_full"])
    else:
        parsed_ah = [
            _parse_after_hours(val, float(hrs))
            for val, hrs in zip(raw_ah, clean_df["hours_per_day"])
        ]
        clean_df["after_hours"] = pd.Series([float(pair[0]) for pair in parsed_ah], index=clean_df.index, dtype=float)
        legacy_flags = [bool(pair[1]) for pair in parsed_ah]
        if any(legacy_flags):
            clean_df["_after_hours_legacy_full"] = legacy_flags
        elif "_after_hours_legacy_full" in clean_df.columns:
            clean_df = clean_df.drop(columns=["_after_hours_legacy_full"])
    clean_df["name"] = [
        str(val).strip() if not pd.isna(val) and str(val).strip() else "Unnamed Appliance"
        for val in clean_df["name"]
    ]
    clean_df["category"] = [
        str(val).strip() if not pd.isna(val) and str(val).strip() else "other"
        for val in clean_df["category"]
    ]

    if "kwh_month" in clean_df.columns:
        kwh_col = pd.to_numeric(clean_df["kwh_month"], errors="coerce")
        if kwh_col.isna().any() or not kwh_col.map(math.isfinite).all() or (kwh_col < 0).any():
            raise ValueError("Column 'kwh_month' must contain finite non-negative numbers.")
        clean_df["kwh_month"] = kwh_col.astype(float)

    return clean_df


def _first_present(mapping: Mapping[str, Any], keys: tuple[str, ...]) -> Any:
    """Return the first non-None value from mapping among candidate keys."""
    for key in keys:
        if key in mapping and mapping[key] is not None:
            return mapping[key]
    return None


def parse_tariff(tariff: float | int | Mapping[str, Any]) -> TariffSpec:
    """Parse a flat or Time-of-Day tariff into a normalized TariffSpec.

    Supported formats:
        - Scalar number (e.g., ``8.5``): flat ₹/kWh rate.
        - Flat dict: ``{"type": "flat", "rate": 8.5, "fixed_charge": 0.0}``
          (also accepts ``flat_rate`` or ``rate_per_kwh``).
        - ToD dict: ``{"type": "tod", "peak_rate": 10.0, "off_peak_rate": 6.0}``
          (also infers ToD when peak/off-peak keys are present; accepts ``time_of_day``).
    """
    if isinstance(tariff, (int, float)) and not isinstance(tariff, bool):
        rate = _validate_non_negative_number(tariff, "tariff rate")
        return TariffSpec(tariff_type="flat", flat_rate=rate, fixed_charge=0.0)

    if not isinstance(tariff, Mapping):
        raise TypeError("tariff must be a numeric flat rate or a tariff dictionary.")

    fixed_raw = tariff.get("fixed_charge", 0.0)
    fixed_charge = _validate_non_negative_number(fixed_raw, "fixed_charge")

    raw_type = tariff.get("type")
    tariff_type = str(raw_type).strip().lower().replace("-", "_") if raw_type is not None else ""

    peak_raw = _first_present(tariff, ("peak_rate", "peak"))
    off_peak_raw = _first_present(tariff, ("off_peak_rate", "off_peak", "base_rate", "normal_rate"))
    flat_raw = _first_present(tariff, ("rate", "flat_rate", "rate_per_kwh"))

    if tariff_type in {"tod", "time_of_day"} or (not tariff_type and peak_raw is not None):
        if peak_raw is None or off_peak_raw is None:
            raise ValueError(
                "ToD tariff requires both 'peak_rate' and 'off_peak_rate' (or 'base_rate')."
            )
        peak_rate = _validate_non_negative_number(peak_raw, "peak_rate")
        off_peak_rate = _validate_non_negative_number(off_peak_raw, "off_peak_rate")
        return TariffSpec(
            tariff_type="tod",
            peak_rate=peak_rate,
            off_peak_rate=off_peak_rate,
            fixed_charge=fixed_charge,
        )

    if tariff_type == "flat" or (not tariff_type and flat_raw is not None):
        if flat_raw is None:
            raise ValueError("Flat tariff requires 'rate' (or 'flat_rate' / 'rate_per_kwh').")
        flat_rate = _validate_non_negative_number(flat_raw, "rate")
        return TariffSpec(
            tariff_type="flat",
            flat_rate=flat_rate,
            fixed_charge=fixed_charge,
        )

    raise ValueError(f"Unrecognized tariff specification: {dict(tariff)!r}")


def compute_peak_fractions(df: pd.DataFrame) -> pd.Series:
    """Compute the fraction of operating hours that fall inside peak hours per row."""
    if df.empty:
        return pd.Series(dtype=float, index=df.index)
    fractions = [
        (peak / total) if total > 0 else 0.0
        for peak, total in zip(df["peak_hours"], df["hours_per_day"])
    ]
    return pd.Series(fractions, index=df.index, dtype=float)


def effective_rates_for_rows(df: pd.DataFrame, spec: TariffSpec) -> pd.Series:
    """Return the weighted marginal tariff rate (₹/kWh) for each appliance row."""
    if df.empty:
        return pd.Series(dtype=float, index=df.index)
    if spec.tariff_type == "flat":
        assert spec.flat_rate is not None
        return pd.Series(spec.flat_rate, index=df.index, dtype=float)

    assert spec.peak_rate is not None and spec.off_peak_rate is not None
    peak_fraction = compute_peak_fractions(df)
    return peak_fraction * spec.peak_rate + (1.0 - peak_fraction) * spec.off_peak_rate


def ensure_kwh_month(
    df: pd.DataFrame | Mapping[str, Any],
    days_per_month: float = DEFAULT_DAYS_PER_MONTH,
) -> pd.DataFrame:
    """Validate df and ensure a ``kwh_month`` column exists without overwriting calibrated values."""
    clean_df = validate_appliance_df(df)
    if "kwh_month" in clean_df.columns:
        return clean_df
    return estimate_consumption(clean_df, days_per_month=days_per_month)["df"]


def estimate_consumption(
    df: pd.DataFrame | Mapping[str, Any],
    days_per_month: float = DEFAULT_DAYS_PER_MONTH,
) -> dict[str, Any]:
    """Estimate monthly electricity consumption (kWh) per appliance.

    Formula:
        ``kwh_month = watts * qty * hours_per_day * days_per_month / 1000``
    """
    days = _validate_positive_days(days_per_month)
    out_df = validate_appliance_df(df)

    if out_df.empty:
        out_df["kwh_month"] = pd.Series(dtype=float)
        total_kwh = 0.0
    else:
        out_df["kwh_month"] = (
            out_df["watts"] * out_df["qty"] * out_df["hours_per_day"] * days / 1000.0
        )
        total_kwh = float(out_df["kwh_month"].sum())

    formula = (
        "kwh_month = (watts * qty * hours_per_day * days_per_month) / 1000; "
        f"total_kwh = sum(kwh_month) = {total_kwh:.2f} kWh/month "
        f"(days_per_month={days:g}, appliances={len(out_df)})"
    )
    return {
        "df": out_df,
        "total_kwh": total_kwh,
        "days_per_month": days,
        "formula": formula,
    }


def calibrate(
    df: pd.DataFrame | Mapping[str, Any],
    actual_kwh: float,
    days_per_month: float = DEFAULT_DAYS_PER_MONTH,
) -> dict[str, Any]:
    """Scale estimated appliance kWh proportionally so totals match the actual electricity bill.

    Computes:
        - ``scaling_factor = actual_kwh / estimated_kwh``
        - ``gap_kwh = actual_kwh - estimated_kwh``
        - ``gap_pct = (gap_kwh / actual_kwh) * 100`` (when ``actual_kwh > 0``)
    """
    actual = _validate_non_negative_number(actual_kwh, "actual_kwh")
    work_df = ensure_kwh_month(df, days_per_month=days_per_month)

    estimated_kwh = float(work_df["kwh_month"].sum()) if not work_df.empty else 0.0
    if estimated_kwh == 0.0:
        if actual == 0.0:
            scaling_factor = 1.0
            gap_kwh = 0.0
            gap_pct = 0.0
        else:
            raise ValueError(
                "Cannot calibrate to a positive actual_kwh when estimated_kwh is 0."
            )
    else:
        scaling_factor = actual / estimated_kwh
        gap_kwh = actual - estimated_kwh
        gap_pct = (gap_kwh / actual) * 100.0 if actual > 0.0 else -100.0

    work_df["uncalibrated_kwh_month"] = work_df["kwh_month"].astype(float)
    work_df["kwh_month"] = work_df["kwh_month"] * scaling_factor
    work_df["scaling_factor"] = scaling_factor

    formula = (
        f"scaling_factor = actual_kwh / estimated_kwh = {actual:.2f} / {estimated_kwh:.2f} "
        f"= {scaling_factor:.4f}; calibrated_kwh_month = kwh_month * {scaling_factor:.4f}; "
        f"gap_pct = ((actual_kwh - estimated_kwh) / actual_kwh) * 100 = "
        f"({gap_kwh:+.2f} / {actual:.2f}) * 100 = {gap_pct:+.2f}%"
        if actual > 0
        else (
            f"scaling_factor = {scaling_factor:.4f}; "
            f"gap_kwh = {gap_kwh:+.2f} kWh; gap_pct = {gap_pct:+.2f}%"
        )
    )

    return {
        "df": work_df,
        "estimated_kwh": estimated_kwh,
        "actual_kwh": actual,
        "gap_kwh": gap_kwh,
        "gap_pct": gap_pct,
        "scaling_factor": scaling_factor,
        "formula": formula,
    }


def monthly_cost(
    df: pd.DataFrame | Mapping[str, Any],
    tariff: float | int | Mapping[str, Any],
    days_per_month: float = DEFAULT_DAYS_PER_MONTH,
) -> dict[str, Any]:
    """Compute monthly electricity cost under a flat or Time-of-Day (peak/off-peak) tariff."""
    spec = parse_tariff(tariff)
    work_df = ensure_kwh_month(df, days_per_month=days_per_month)

    peak_fractions = compute_peak_fractions(work_df)
    work_df["peak_kwh"] = work_df["kwh_month"] * peak_fractions
    work_df["off_peak_kwh"] = work_df["kwh_month"] - work_df["peak_kwh"]

    if spec.tariff_type == "flat":
        assert spec.flat_rate is not None
        work_df["peak_cost"] = work_df["peak_kwh"] * spec.flat_rate
        work_df["off_peak_cost"] = work_df["off_peak_kwh"] * spec.flat_rate
        work_df["cost_month"] = work_df["kwh_month"] * spec.flat_rate
    else:
        assert spec.peak_rate is not None and spec.off_peak_rate is not None
        work_df["peak_cost"] = work_df["peak_kwh"] * spec.peak_rate
        work_df["off_peak_cost"] = work_df["off_peak_kwh"] * spec.off_peak_rate
        work_df["cost_month"] = work_df["peak_cost"] + work_df["off_peak_cost"]

    total_kwh = float(work_df["kwh_month"].sum()) if not work_df.empty else 0.0
    peak_kwh = float(work_df["peak_kwh"].sum()) if not work_df.empty else 0.0
    off_peak_kwh = float(work_df["off_peak_kwh"].sum()) if not work_df.empty else 0.0
    peak_cost = float(work_df["peak_cost"].sum()) if not work_df.empty else 0.0
    off_peak_cost = float(work_df["off_peak_cost"].sum()) if not work_df.empty else 0.0
    energy_cost = float(work_df["cost_month"].sum()) if not work_df.empty else 0.0
    total_cost = energy_cost + spec.fixed_charge

    if spec.tariff_type == "flat":
        assert spec.flat_rate is not None
        formula = (
            f"Flat tariff: energy_cost = total_kwh * rate = "
            f"{total_kwh:.2f} * ₹{spec.flat_rate:.2f} = ₹{energy_cost:.2f}"
        )
    else:
        assert spec.peak_rate is not None and spec.off_peak_rate is not None
        formula = (
            f"ToD tariff: energy_cost = (peak_kwh * peak_rate) + (off_peak_kwh * off_peak_rate) = "
            f"({peak_kwh:.2f} * ₹{spec.peak_rate:.2f}) + ({off_peak_kwh:.2f} * ₹{spec.off_peak_rate:.2f}) = "
            f"₹{peak_cost:.2f} + ₹{off_peak_cost:.2f} = ₹{energy_cost:.2f}"
        )

    if spec.fixed_charge > 0:
        formula += f"; total_cost = ₹{energy_cost:.2f} + ₹{spec.fixed_charge:.2f} fixed = ₹{total_cost:.2f}"

    return {
        "total_cost": total_cost,
        "energy_cost": energy_cost,
        "fixed_charge": spec.fixed_charge,
        "total_kwh": total_kwh,
        "peak_kwh": peak_kwh,
        "off_peak_kwh": off_peak_kwh,
        "peak_cost": peak_cost,
        "off_peak_cost": off_peak_cost,
        "tariff_type": spec.tariff_type,
        "breakdown": work_df,
        "formula": formula,
    }
