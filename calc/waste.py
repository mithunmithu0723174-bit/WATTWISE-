"""Rule-based electricity waste detection for Indian small shops.

Evaluates three transparent, formula-driven waste rules per appliance:
1. After-hours usage (appliances running outside operating hours)
2. Peak-hour usage (load falling in ToD peak windows when peak_rate > off_peak_rate)
3. Oversized or old/inefficient equipment (suggesting Inverter AC, LED, or BEE 5-star upgrades)
"""

from __future__ import annotations

from collections.abc import Mapping
import re
from typing import Any

import pandas as pd

from calc.consumption import (
    DEFAULT_DAYS_PER_MONTH,
    TariffSpec,
    compute_peak_fractions,
    effective_rates_for_rows,
    ensure_kwh_month,
    parse_tariff,
)

# Deterministic engineering upgrade assumptions (fractional kWh reduction).
INVERTER_AC_SAVINGS_FRACTION: float = 0.30
OVERSIZED_INVERTER_AC_SAVINGS_FRACTION: float = 0.20
INCANDESCENT_LED_SAVINGS_FRACTION: float = 0.75
FLUORESCENT_LED_SAVINGS_FRACTION: float = 0.50
BLDC_FAN_SAVINGS_FRACTION: float = 0.50
BEE_5STAR_FRIDGE_SAVINGS_FRACTION: float = 0.30
BEE_5STAR_GENERAL_SAVINGS_FRACTION: float = 0.25

# Category & keyword sets for deterministic classification.
_COOLING_CATEGORIES: frozenset[str] = frozenset(
    {"cooling", "cooling & ac", "ac", "air_conditioning", "air conditioning", "hvac"}
)
_LIGHTING_CATEGORIES: frozenset[str] = frozenset({"lighting", "light", "lights", "signage", "it & signage"})
_FAN_CATEGORIES: frozenset[str] = frozenset(
    {"ventilation", "fan", "fans", "fans & ventilation"}
)
_REFRIGERATION_CATEGORIES: frozenset[str] = frozenset(
    {"refrigeration", "fridge", "freezer", "cold_storage", "cold storage"}
)
_HEAVY_CATEGORIES: frozenset[str] = frozenset(
    {"motor", "motors & appliances", "pump", "heating", "water_heater", "geyser", "utility"}
)

_OLD_OR_LOW_STAR_TAGS: tuple[str, ...] = (
    "old",
    "1-star",
    "1 star",
    "2-star",
    "2 star",
    "3-star",
    "3 star",
    "non-star",
    "inefficient",
    "oversized",
)
_AC_NAME_TAGS: tuple[str, ...] = (
    "ac",
    "air conditioner",
    "air-conditioner",
    "split ac",
    "window ac",
)
_REFRIGERATION_NAME_TAGS: tuple[str, ...] = (
    "fridge",
    "refrigerator",
    "freezer",
    "visicooler",
    "visi cooler",
    "chiller",
)
_FAN_NAME_TAGS: tuple[str, ...] = ("fan", "fans", "exhaust")
_LIGHTING_NAME_TAGS: tuple[str, ...] = (
    "bulb",
    "lamp",
    "light",
    "lights",
    "tube",
    "tubelight",
    "tube light",
    "cfl",
    "halogen",
    "fluorescent",
    "incandescent",
)
_LEGACY_HIGH_LOSS_LIGHT_TAGS: tuple[str, ...] = ("incandescent", "filament", "halogen")
_LEGACY_MEDIUM_LOSS_LIGHT_TAGS: tuple[str, ...] = (
    "cfl",
    "fluorescent",
    "tube",
    "tubelight",
    "tube light",
    "t12",
    "t8",
    "mercury",
    "sodium",
    "choke",
)


def _compile_term_pattern(terms: tuple[str, ...]) -> re.Pattern[str]:
    """Compile a word-boundary regex for safe keyword matching without false substrings."""
    escaped = "|".join(re.escape(term) for term in terms)
    return re.compile(rf"\b(?:{escaped})\b", re.IGNORECASE)


_RE_OLD_OR_LOW_STAR = _compile_term_pattern(_OLD_OR_LOW_STAR_TAGS)
_RE_AC_NAME = _compile_term_pattern(_AC_NAME_TAGS)
_RE_REFRIGERATION_NAME = _compile_term_pattern(_REFRIGERATION_NAME_TAGS)
_RE_FAN_NAME = _compile_term_pattern(_FAN_NAME_TAGS)
_RE_LIGHTING_NAME = _compile_term_pattern(_LIGHTING_NAME_TAGS)
_RE_LEGACY_HIGH_LIGHT = _compile_term_pattern(_LEGACY_HIGH_LOSS_LIGHT_TAGS)
_RE_LEGACY_MEDIUM_LIGHT = _compile_term_pattern(_LEGACY_MEDIUM_LOSS_LIGHT_TAGS)
_RE_LED = re.compile(r"\bled\b", re.IGNORECASE)
_RE_BLDC = re.compile(r"\bbldc\b", re.IGNORECASE)
_RE_5STAR = re.compile(r"\b5[\s-]+star\b", re.IGNORECASE)
_RE_INVERTER = re.compile(r"\binverter\b", re.IGNORECASE)
_RE_NON_INVERTER = re.compile(r"\bnon[\s-]+inverter\b|\bfixed[\s-]+speed\b", re.IGNORECASE)
_RE_WINDOW = re.compile(r"\bwindow\b", re.IGNORECASE)


def _build_waste_item(
    *,
    issue: str,
    appliance: str,
    kwh_wasted: float,
    rupees_per_month: float,
    fix: str,
    formula: str,
) -> dict[str, Any]:
    """Build a standardized waste-item dictionary for the UI and action list."""
    return {
        "issue": issue,
        "appliance": appliance,
        "kwh_wasted": float(kwh_wasted),
        "rupees_per_month": float(rupees_per_month),
        "fix": fix,
        "formula": formula,
    }


def _check_after_hours(
    row: pd.Series,
    after_hours_rate: float,
) -> dict[str, Any] | None:
    """Detect avoidable after-hours electricity usage using numeric after_hours (hours/day)."""
    after_hours = float(row["after_hours"])
    kwh_month = float(row["kwh_month"])
    hours_per_day = float(row["hours_per_day"])
    name = str(row["name"])
    category = str(row["category"]).strip().lower()

    if after_hours <= 0.0 or kwh_month <= 0.0 or hours_per_day <= 0.0:
        return None

    # Freezers (food safety) and CCTV/security systems (overnight surveillance) must stay on 24/7.
    name_l = name.lower()
    if category in _REFRIGERATION_CATEGORIES and "freezer" in name_l:
        return None
    if any(tok in name_l for tok in ("cctv", "security", "alarm", "dvr")):
        return None

    after_fraction = min(1.0, after_hours / hours_per_day)
    kwh_wasted = kwh_month * after_fraction
    rupees_per_month = kwh_wasted * after_hours_rate

    if category in _REFRIGERATION_CATEGORIES:
        fix = (
            f"Put {name} on a night-cover or beverage timer only for non-perishable stock "
            "(keep perishable items chilled continuously)"
        )
    else:
        fix = f"Turn off {name} outside shop operating hours ({after_hours:g} h/day wasted; add a plug-in timer switch)"

    formula = (
        f"After-hours usage: kwh_wasted = kwh_month * (after_hours / hours_per_day) = "
        f"{kwh_month:.2f} * ({after_hours:g} / {hours_per_day:g}) = {kwh_wasted:.2f} kWh/month; "
        f"rupees_per_month = {kwh_wasted:.2f} * ₹{after_hours_rate:.2f} = ₹{rupees_per_month:.2f}/month"
    )
    return _build_waste_item(
        issue="After-hours usage",
        appliance=name,
        kwh_wasted=kwh_wasted,
        rupees_per_month=rupees_per_month,
        fix=fix,
        formula=formula,
    )


def _check_peak_hours(
    row: pd.Series,
    peak_fraction: float,
    spec: TariffSpec,
) -> dict[str, Any] | None:
    """Detect ToD peak-tariff surcharge exposure when peak_rate > off_peak_rate."""
    if spec.tariff_type != "tod":
        return None
    assert spec.peak_rate is not None and spec.off_peak_rate is not None

    rate_diff = spec.peak_rate - spec.off_peak_rate
    if rate_diff <= 0.0 or peak_fraction <= 0.0:
        return None

    kwh_month = float(row["kwh_month"])
    if kwh_month <= 0.0:
        return None

    name = str(row["name"])
    category = str(row["category"]).strip().lower()
    hours_per_day = float(row["hours_per_day"])
    peak_hours = float(row["peak_hours"])

    peak_kwh = kwh_month * peak_fraction
    rupees_per_month = peak_kwh * rate_diff

    if category in _COOLING_CATEGORIES:
        fix = (
            f"Pre-cool the shop before peak hours or raise {name} thermostat by 2°C "
            "during peak tariff hours"
        )
    elif category in _REFRIGERATION_CATEGORIES:
        fix = (
            f"Pre-chill {name} before peak hours and minimize door openings "
            "during peak tariff hours"
        )
    elif category in _LIGHTING_CATEGORIES:
        fix = (
            f"Dim non-essential {name} display circuits or use daylighting "
            "during peak tariff hours"
        )
    else:
        fix = f"Shift {name} operation from peak hours to off-peak hours"

    formula = (
        f"Peak-hour usage: peak_kwh = kwh_month * (peak_hours / hours_per_day) = "
        f"{kwh_month:.2f} * ({peak_hours:g} / {hours_per_day:g}) = {peak_kwh:.2f} kWh/month; "
        f"rupees_per_month = peak_kwh * (peak_rate - off_peak_rate) = "
        f"{peak_kwh:.2f} * (₹{spec.peak_rate:.2f} - ₹{spec.off_peak_rate:.2f}) = "
        f"₹{rupees_per_month:.2f}/month"
    )
    return _build_waste_item(
        issue="Peak-hour usage",
        appliance=name,
        kwh_wasted=peak_kwh,
        rupees_per_month=rupees_per_month,
        fix=fix,
        formula=formula,
    )


def _classify_equipment_upgrade(
    name: str,
    watts: float,
    category: str,
) -> tuple[float, str, str] | None:
    """Return ``(savings_fraction, fix, rule_label)`` if equipment appears oversized or outdated."""
    cat_l = category.strip().lower()
    has_old_tag = bool(_RE_OLD_OR_LOW_STAR.search(name))
    has_5star = bool(_RE_5STAR.search(name))

    # 1. Refrigeration (checked before cooling so "visi cooler" isn't treated as AC).
    if cat_l in _REFRIGERATION_CATEGORIES or _RE_REFRIGERATION_NAME.search(name):
        if not has_5star and not _RE_INVERTER.search(name) and (has_old_tag or watts >= 250.0):
            return (
                BEE_5STAR_FRIDGE_SAVINGS_FRACTION,
                f"Upgrade {name} to a BEE 5-star inverter compressor model (~30% energy reduction)",
                "BEE 5-star refrigeration upgrade",
            )
        return None

    # 2. Air Conditioning / Cooling.
    is_ac_name = bool(_RE_AC_NAME.search(name))
    if cat_l in _COOLING_CATEGORIES or is_ac_name:
        is_air_conditioner = is_ac_name or watts >= 1000.0
        if is_air_conditioner:
            is_non_inverter = bool(_RE_NON_INVERTER.search(name))
            is_inverter = bool(_RE_INVERTER.search(name)) and not is_non_inverter
            if not is_inverter and (
                has_old_tag or is_non_inverter or _RE_WINDOW.search(name) or watts > 1400.0
            ):
                return (
                    INVERTER_AC_SAVINGS_FRACTION,
                    f"Upgrade {name} to a properly sized BEE 5-star Inverter AC (~30% energy reduction)",
                    "Inverter AC upgrade",
                )
            if is_inverter and watts > 2200.0:
                return (
                    OVERSIZED_INVERTER_AC_SAVINGS_FRACTION,
                    f"Right-size {name} tonnage for shop floor area and set thermostat to 24°C (~20% reduction)",
                    "Oversized AC right-sizing",
                )
        return None

    # 3. Fans / Ventilation.
    if cat_l in _FAN_CATEGORIES or _RE_FAN_NAME.search(name):
        if not _RE_BLDC.search(name) and not has_5star and (has_old_tag or watts > 45.0):
            return (
                BLDC_FAN_SAVINGS_FRACTION,
                f"Replace {name} with a BEE 5-star BLDC fan (~50% energy reduction)",
                "BEE 5-star BLDC fan upgrade",
            )
        return None

    # 4. Lighting & Signage.
    if cat_l in _LIGHTING_CATEGORIES or _RE_LIGHTING_NAME.search(name):
        is_led = bool(_RE_LED.search(name))
        if _RE_LEGACY_HIGH_LIGHT.search(name):
            return (
                INCANDESCENT_LED_SAVINGS_FRACTION,
                f"Replace {name} with high-efficiency LED lighting (~75% energy reduction)",
                "LED lighting upgrade (incandescent/halogen)",
            )
        if not is_led and (_RE_LEGACY_MEDIUM_LIGHT.search(name) or has_old_tag or watts > 20.0):
            return (
                FLUORESCENT_LED_SAVINGS_FRACTION,
                f"Replace {name} with LED tubes/bulbs (~50% energy reduction)",
                "LED lighting upgrade",
            )
        return None

    # 5. Heavy motors, heaters, or explicitly tagged old/oversized appliances.
    if (cat_l in _HEAVY_CATEGORIES and not has_5star and watts >= 1000.0) or (
        has_old_tag and not has_5star
    ):
        return (
            BEE_5STAR_GENERAL_SAVINGS_FRACTION,
            f"Replace {name} with a properly sized BEE 5-star rated model (~25% energy reduction)",
            "BEE 5-star equipment upgrade",
        )

    return None


def _check_equipment_efficiency(
    row: pd.Series,
    effective_rate: float,
) -> dict[str, Any] | None:
    """Detect oversized or legacy/low-efficiency equipment and recommend upgrades."""
    kwh_month = float(row["kwh_month"])
    if kwh_month <= 0.0:
        return None

    name = str(row["name"])
    watts = float(row["watts"])
    category = str(row["category"])

    match = _classify_equipment_upgrade(name=name, watts=watts, category=category)
    if match is None:
        return None

    savings_fraction, fix, rule_label = match
    kwh_wasted = kwh_month * savings_fraction
    rupees_per_month = kwh_wasted * effective_rate

    formula = (
        f"{rule_label} ({savings_fraction * 100:.0f}% savings): "
        f"kwh_wasted = kwh_month * {savings_fraction:.2f} = "
        f"{kwh_month:.2f} * {savings_fraction:.2f} = {kwh_wasted:.2f} kWh/month; "
        f"rupees_per_month = {kwh_wasted:.2f} * ₹{effective_rate:.2f} = ₹{rupees_per_month:.2f}/month"
    )
    return _build_waste_item(
        issue="Oversized/old equipment",
        appliance=name,
        kwh_wasted=kwh_wasted,
        rupees_per_month=rupees_per_month,
        fix=fix,
        formula=formula,
    )


def detect_waste(
    df: pd.DataFrame | Mapping[str, Any],
    tariff: float | int | Mapping[str, Any],
    days_per_month: float = DEFAULT_DAYS_PER_MONTH,
    operating_hours: float | None = None,
) -> list[dict[str, Any]]:
    """Detect energy waste across appliances and return prioritized rupee-savings actions.

    Args:
        df: Appliance DataFrame (or result dict containing ``df``).
        tariff: Flat rate or ToD tariff specification.
        days_per_month: Days per billing month if ``kwh_month`` is not yet computed.
        operating_hours: Optional daily shop operating hours (0-24). When provided and
            an ``after_hours=True`` appliance runs longer than ``operating_hours``,
            only ``hours_per_day - operating_hours`` is counted as after-hours waste.

    Returns:
        List of dicts sorted descending by ``rupees_per_month``, each containing:
        ``{issue, appliance, kwh_wasted, rupees_per_month, fix, formula}``.
    """
    if operating_hours is not None:
        if isinstance(operating_hours, bool) or not isinstance(operating_hours, (int, float)):
            raise ValueError(f"operating_hours must be numeric, got {operating_hours!r}")
        if operating_hours < 0 or operating_hours > 24:
            raise ValueError(f"operating_hours must be between 0 and 24, got {operating_hours!r}")
        operating_hours = float(operating_hours)

    spec = parse_tariff(tariff)
    work_df = ensure_kwh_month(df, days_per_month=days_per_month)
    if work_df.empty:
        return []

    peak_fractions = compute_peak_fractions(work_df)
    effective_rates = effective_rates_for_rows(work_df, spec)
    after_hours_rate = (
        float(spec.off_peak_rate)
        if spec.tariff_type == "tod" and spec.off_peak_rate is not None
        else float(spec.flat_rate or 0.0)
    )

    waste_items: list[dict[str, Any]] = []
    for pos in range(len(work_df)):
        row = work_df.iloc[pos]
        eff_rate = float(effective_rates.iloc[pos])
        peak_frac = float(peak_fractions.iloc[pos])

        for candidate in (
            _check_after_hours(row, after_hours_rate),
            _check_peak_hours(row, peak_frac, spec),
            _check_equipment_efficiency(row, eff_rate),
        ):
            if candidate is not None:
                waste_items.append(candidate)

    waste_items.sort(
        key=lambda item: (
            -item["rupees_per_month"],
            -item["kwh_wasted"],
            item["appliance"],
            item["issue"],
        )
    )
    return waste_items
