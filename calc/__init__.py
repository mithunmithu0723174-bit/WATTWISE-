"""WattWise calculation package.

Provides transparent, formula-based calculations for shop electricity
consumption estimation, bill calibration, flat/time-of-day tariff costing,
waste detection, operating schedule comparisons, and rooftop solar + battery
evaluation.
"""

from calc.consumption import calibrate, estimate_consumption, monthly_cost
from calc.forecast import forecast_next_bill
from calc.schedule import compare_schedule
from calc.schema import build_audit_result
from calc.solar import (
    clear_yield_cache,
    evaluate_solar,
    get_solar_yield,
    payback_curve,
    size_system,
)
from calc.tariffs import (
    ESCOM_CODES,
    billing_fy_for_month,
    calculate_lt3a_bill,
    evaluate_bill_reproduction,
    list_karnataka_districts,
    load_karnataka_districts_data,
    load_karnataka_tariff_data,
    resolve_escom_for_district,
    summarize_bill_history,
)
from calc.waste import detect_waste

__all__ = [
    "ESCOM_CODES",
    "billing_fy_for_month",
    "build_audit_result",
    "calculate_lt3a_bill",
    "estimate_consumption",
    "forecast_next_bill",
    "calibrate",
    "evaluate_bill_reproduction",
    "list_karnataka_districts",
    "load_karnataka_districts_data",
    "load_karnataka_tariff_data",
    "monthly_cost",
    "detect_waste",
    "compare_schedule",
    "clear_yield_cache",
    "evaluate_solar",
    "get_solar_yield",
    "payback_curve",
    "resolve_escom_for_district",
    "size_system",
    "summarize_bill_history",
]
