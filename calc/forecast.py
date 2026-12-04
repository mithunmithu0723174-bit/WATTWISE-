"""Explainable bill history forecast and unusual-usage detection for WattWise.

Uses simple, transparent rolling averages and percentage deviation rules so every
shopkeeper can inspect the exact arithmetic behind each forecast and alert.
"""

from __future__ import annotations

import math
from typing import Any

MINIMUM_BILLS_REQUIRED = 3
ANOMALY_PCT_THRESHOLD = 25.0
RATE_ANOMALY_PCT_THRESHOLD = 15.0


def forecast_next_bill(
    bills: list[dict[str, Any]],
    *,
    anomaly_pct_threshold: float = ANOMALY_PCT_THRESHOLD,
    window_size: int = 6,
) -> dict[str, Any]:
    """Compute explainable next-month usage/bill estimate and unusual-usage alerts.

    Requires at least 3 historical bills. With fewer than 3 bills, returns
    ``status="insufficient_data"`` with ``next_month_units_kwh=None``.
    """
    valid_bills = [
        b
        for b in bills
        if float(b.get("units_kwh", 0.0) or 0.0) >= 0.0
        and float(b.get("total_bill_inr", 0.0) or 0.0) >= 0.0
    ]
    ordered = sorted(valid_bills, key=lambda item: str(item.get("billing_month", "")))
    count = len(ordered)

    if count < MINIMUM_BILLS_REQUIRED:
        return {
            "status": "insufficient_data",
            "bill_count": count,
            "minimum_required": MINIMUM_BILLS_REQUIRED,
            "next_month_units_kwh": None,
            "next_month_bill_inr": None,
            "latest_month": str(ordered[-1].get("billing_month", "")) if ordered else None,
            "latest_units_kwh": round(float(ordered[-1].get("units_kwh", 0.0)), 2) if ordered else None,
            "prior_baseline_units_kwh": None,
            "anomaly_detected": False,
            "anomaly_pct": None,
            "anomaly_direction": None,
            "rate_anomaly_detected": False,
            "message": (
                f"Not enough data yet ({count}/{MINIMUM_BILLS_REQUIRED} bills). "
                f"Add at least {MINIMUM_BILLS_REQUIRED} monthly bills for a next-month estimate and unusual-usage alerts."
            ),
            "formula": f"Requires >= {MINIMUM_BILLS_REQUIRED} bills; currently {count} stored.",
        }

    recent = ordered[-max(MINIMUM_BILLS_REQUIRED, min(window_size, count)) :]
    units_vals = [float(b.get("units_kwh", 0.0)) for b in recent]
    bill_vals = [float(b.get("total_bill_inr", 0.0)) for b in recent]

    avg_units = round(sum(units_vals) / len(units_vals), 2)
    avg_bill = round(sum(bill_vals) / len(bill_vals), 2)

    prior = ordered[:-1][-min(window_size, count - 1) :]
    prior_units_vals = [float(b.get("units_kwh", 0.0)) for b in prior]
    prior_avg_units = sum(prior_units_vals) / len(prior_units_vals)

    latest = ordered[-1]
    latest_month = str(latest.get("billing_month", ""))
    latest_units = float(latest.get("units_kwh", 0.0))
    latest_bill = float(latest.get("total_bill_inr", 0.0))

    pct_diff = (
        round(((latest_units - prior_avg_units) / prior_avg_units) * 100.0, 2)
        if prior_avg_units > 0.0
        else 0.0
    )

    z_score: float | None = None
    if len(prior_units_vals) >= 2:
        mean_p = prior_avg_units
        var_p = sum((x - mean_p) ** 2 for x in prior_units_vals) / len(prior_units_vals)
        std_p = math.sqrt(var_p)
        if std_p > 0.0:
            z_score = round((latest_units - mean_p) / std_p, 2)

    anomaly_detected = abs(pct_diff) >= float(anomaly_pct_threshold)
    anomaly_direction = "spike" if pct_diff > 0 else ("drop" if pct_diff < 0 else "normal")

    # Effective Rs/kWh check
    prior_rates = [
        float(b.get("total_bill_inr", 0.0)) / float(b.get("units_kwh", 0.0))
        for b in prior
        if float(b.get("units_kwh", 0.0)) > 0.0
    ]
    latest_rate = (latest_bill / latest_units) if latest_units > 0.0 else 0.0
    rate_anomaly = False
    rate_pct_diff = 0.0
    if prior_rates and latest_rate > 0.0:
        avg_prior_rate = sum(prior_rates) / len(prior_rates)
        if avg_prior_rate > 0.0:
            rate_pct_diff = round(((latest_rate - avg_prior_rate) / avg_prior_rate) * 100.0, 2)
            rate_anomaly = abs(rate_pct_diff) >= RATE_ANOMALY_PCT_THRESHOLD

    if anomaly_detected:
        msg = (
            f"Unusual usage {anomaly_direction} in {latest_month}: {latest_units:.0f} kWh vs prior "
            f"{len(prior)}-bill average {prior_avg_units:.0f} kWh ({pct_diff:+.1f}%)."
        )
    else:
        msg = (
            f"Latest bill ({latest_month}: {latest_units:.0f} kWh) is within normal ±{anomaly_pct_threshold:.0f}% "
            f"of prior average ({pct_diff:+.1f}%)."
        )

    formula = (
        f"Next-month estimate = mean of last {len(recent)} bills = "
        f"({' + '.join(f'{u:.0f}' for u in units_vals)}) / {len(recent)} = {avg_units:.1f} kWh/mo "
        f"(₹{avg_bill:,.0f}/mo); "
        f"Deviation = ({latest_units:.0f} - {prior_avg_units:.1f}) / {prior_avg_units:.1f} × 100 = {pct_diff:+.1f}%."
    )

    return {
        "status": "ready",
        "bill_count": count,
        "minimum_required": MINIMUM_BILLS_REQUIRED,
        "next_month_units_kwh": avg_units,
        "next_month_bill_inr": avg_bill,
        "latest_month": latest_month,
        "latest_units_kwh": round(latest_units, 2),
        "prior_baseline_units_kwh": round(prior_avg_units, 2),
        "anomaly_detected": anomaly_detected,
        "anomaly_pct": pct_diff,
        "anomaly_direction": anomaly_direction if anomaly_detected else "normal",
        "z_score": z_score,
        "rate_anomaly_detected": rate_anomaly,
        "rate_pct_diff": rate_pct_diff if prior_rates else None,
        "message": msg,
        "formula": formula,
    }
