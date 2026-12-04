"""Shared data catalog loaders and input sanitization helpers for WattWise."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd

from calc.consumption import validate_appliance_df

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data"
MAX_UPLOAD_BYTES = 5 * 1024 * 1024  # 5 MB upload cap

SAMPLE_PRESET_SPECS: dict[str, dict[str, Any]] = {
    "Sample Grocery Shop": {
        "csv_file": "sample_shop.csv",
        "business_type": "Kirana & General Store",
        "city": "Bengaluru",
        "district": "Bengaluru Urban",
        "state_key": "karnataka",
        "tariff_mode": "flat",
        "sanctioned_load_kw": 5.0,
        "billing_month": "2026-11",
        "fppca_rs_per_kwh": 0.0,
        "tax_base": "energy_and_fixed",
        "demand_based_optional": False,
        "rural_panchayat_rebate": False,
        "other_adjustments_rs": 0.0,
        "bill_rs": 13273.0,
        "bill_kwh": 1559.0,
        "duty_pct": 9.0,
        "open_hour": 7,
        "close_hour": 21,
        "operating_days": 30,
        "roof_area_sqft": 320.0,
    },
    "Sample Cafe": {
        "csv_file": "sample_cafe.csv",
        "business_type": "Bakery & Cafe",
        "city": "Pune",
        "state_key": "maharashtra",
        "tariff_mode": "tod",
        "bill_rs": 20500.0,
        "bill_kwh": 2165.0,
        "duty_pct": 16.0,
        "open_hour": 7,
        "close_hour": 22,
        "operating_days": 30,
        "roof_area_sqft": 400.0,
    },
    "Sample Salon": {
        "csv_file": "sample_salon.csv",
        "business_type": "Salon & Parlour",
        "city": "Chennai",
        "state_key": "tamil_nadu",
        "tariff_mode": "flat",
        "bill_rs": 17500.0,
        "bill_kwh": 1587.0,
        "duty_pct": 5.0,
        "open_hour": 10,
        "close_hour": 21,
        "operating_days": 30,
        "roof_area_sqft": 280.0,
    },
}


def sanitize_spreadsheet_text(value: Any) -> str:
    """Neutralize leading spreadsheet formula characters in untrusted text."""
    text = str(value if value is not None else "").strip()
    if text and text[0] in ("=", "+", "-", "@"):
        return "'" + text
    return text


def load_tariffs_catalog() -> dict[str, Any]:
    """Load commercial tariff reference data from data/tariffs.json."""
    tariff_path = DATA_DIR / "tariffs.json"
    with tariff_path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict) or "states" not in data:
        raise ValueError("data/tariffs.json is missing required 'states' mapping")
    return data


def load_sample_presets() -> dict[str, dict[str, Any]]:
    """Load shop presets directly from data/sample_*.csv and data/tariffs.json."""
    catalog = load_tariffs_catalog()
    states = catalog.get("states", {})
    presets: dict[str, dict[str, Any]] = {}

    for label, spec in SAMPLE_PRESET_SPECS.items():
        csv_path = DATA_DIR / spec["csv_file"]
        raw_df = pd.read_csv(csv_path)
        valid_df = validate_appliance_df(raw_df)

        state_cfg = states.get(spec["state_key"], {})
        flat_cfg = state_cfg.get("flat", {})
        tod_cfg = state_cfg.get("tod", {})
        mode = "flat" if spec["state_key"] == "karnataka" else spec["tariff_mode"]
        sanctioned_load_kw = float(spec.get("sanctioned_load_kw", 5.0))
        fixed_total_rs = float(
            (tod_cfg if mode == "tod" else flat_cfg).get("fixed_charge_inr", 215.0)
        )
        if spec["state_key"] == "karnataka":
            fixed_total_rs = fixed_total_rs * sanctioned_load_kw

        presets[label] = {
            **spec,
            "appliances_df": valid_df,
            "tariff_type": "Time-of-Day (ToD)" if mode == "tod" else "Flat",
            "flat_rate_rs": float(flat_cfg.get("energy_charge_inr_per_kwh", 6.80)),
            "normal_rate_rs": float(tod_cfg.get("off_peak_rate_inr_per_kwh", 6.80)),
            "peak_rate_rs": float(tod_cfg.get("peak_rate_inr_per_kwh", 6.80)),
            "fixed_charge_rs": fixed_total_rs,
        }
    return presets
