"""WattWise calculation package.

Provides transparent, formula-based calculations for shop electricity
consumption estimation, bill calibration, flat/time-of-day tariff costing,
waste detection, operating schedule comparisons, and rooftop solar + battery
evaluation.
"""

from calc.consumption import calibrate, estimate_consumption, monthly_cost
from calc.schedule import compare_schedule
from calc.schema import build_audit_bundle, build_audit_results
from calc.solar import (
    clear_yield_cache,
    evaluate_solar,
    get_solar_yield,
    payback_curve,
    size_system,
)
from calc.waste import detect_waste

__all__ = [
    "estimate_consumption",
    "calibrate",
    "monthly_cost",
    "detect_waste",
    "compare_schedule",
    "build_audit_bundle",
    "build_audit_results",
    "clear_yield_cache",
    "evaluate_solar",
    "get_solar_yield",
    "payback_curve",
    "size_system",
]
