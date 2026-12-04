"""Operating schedule comparison calculations for WattWise.

Compares monthly electricity consumption and cost between a baseline (before)
appliance schedule and a modified (after) schedule under the same tariff.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import pandas as pd

from calc.consumption import (
    DEFAULT_DAYS_PER_MONTH,
    estimate_consumption,
    extract_dataframe,
    monthly_cost,
)


def _fresh_schedule_estimate(
    df_or_result: pd.DataFrame | Mapping[str, Any],
    days_per_month: float,
) -> dict[str, Any]:
    """Recompute consumption directly from schedule inputs so stale kwh_month is never reused."""
    raw_df = extract_dataframe(df_or_result).copy()
    if "kwh_month" in raw_df.columns:
        raw_df = raw_df.drop(columns=["kwh_month"])
    return estimate_consumption(raw_df, days_per_month=days_per_month)


def compare_schedule(
    before_df: pd.DataFrame | Mapping[str, Any],
    after_df: pd.DataFrame | Mapping[str, Any],
    tariff: float | int | Mapping[str, Any],
    days_per_month: float = DEFAULT_DAYS_PER_MONTH,
) -> dict[str, Any]:
    """Compare monthly costs and consumption between before and after operating schedules.

    Args:
        before_df: Baseline appliance schedule DataFrame (or result dict).
        after_df: Proposed/modified appliance schedule DataFrame (or result dict).
        tariff: Flat rate or Time-of-Day tariff specification.
        days_per_month: Billing days per month (default 30).

    Returns:
        Dictionary containing ``before_cost``, ``after_cost``, ``savings``,
        ``savings_pct``, ``before_kwh``, ``after_kwh``, ``kwh_saved``,
        ``before_breakdown``, ``after_breakdown``, and ``formula``.
    """
    before_est = _fresh_schedule_estimate(before_df, days_per_month=days_per_month)
    after_est = _fresh_schedule_estimate(after_df, days_per_month=days_per_month)

    before_res = monthly_cost(before_est["df"], tariff, days_per_month=days_per_month)
    after_res = monthly_cost(after_est["df"], tariff, days_per_month=days_per_month)

    before_cost = float(before_res["total_cost"])
    after_cost = float(after_res["total_cost"])
    savings = before_cost - after_cost
    savings_pct = (savings / before_cost) * 100.0 if before_cost > 0.0 else 0.0

    before_kwh = float(before_res["total_kwh"])
    after_kwh = float(after_res["total_kwh"])
    kwh_saved = before_kwh - after_kwh

    formula = (
        f"savings = before_cost - after_cost = ₹{before_cost:.2f} - ₹{after_cost:.2f} = "
        f"₹{savings:.2f}/month ({savings_pct:.2f}% change; "
        f"kWh: {before_kwh:.2f} -> {after_kwh:.2f} kWh, saved {kwh_saved:.2f} kWh/month)"
    )

    return {
        "before_cost": before_cost,
        "after_cost": after_cost,
        "savings": savings,
        "savings_pct": savings_pct,
        "before_kwh": before_kwh,
        "after_kwh": after_kwh,
        "kwh_saved": kwh_saved,
        "before_breakdown": before_res,
        "after_breakdown": after_res,
        "formula": formula,
    }
