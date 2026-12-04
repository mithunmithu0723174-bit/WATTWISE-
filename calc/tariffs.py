"""Deterministic Karnataka ESCOM LT-3(a) billing & regulatory helper functions.

All money and kWh figures come strictly from official KERC / ESCOM orders stored
with source URL, effective date, last-checked date, and explicit verification status
in ``data/tariffs.json`` and ``data/karnataka_districts.json``.

Verified regulatory rules enforced here:
- All 5 Karnataka ESCOMs (BESCOM, MESCOM, CESC, HESCOM, GESCOM) mapped across all
  31 districts.
- LT-3(a) Commercial tariff:
  - FY2025-26: Rs 7.10/kWh + Rs 235/kW fixed + Rs 0.36/kWh P&G surcharge
    (per KERC Review Order RP No. 08/2025 dtd 03.03.2026 & HESCOM OM CYS-1016).
  - FY2026-27: Rs 6.80/kWh + Rs 215/kW fixed (Rs 235/kW optional Demand-Based >5 kW)
    + Rs 0.35/kWh P&G surcharge (per KERC TO-2025 dtd 27.03.2025 & BESCOM
    Tariff Book 2026-2028; RP-08 revised FY2025-26 only).
  - FY2027-28: Rs 6.60/kWh + Rs 215/kW fixed + Rs 0.34/kWh P&G surcharge.
- Time-of-Day (ToD) does NOT apply to LT-3(a) (KERC TO-2025 Section 26).
- Gruha Jyothi does NOT apply to shops (LT-1 domestic scheme only).
- Electricity Tax: 9% ad valorem (GoK Notification No. 24 dtd 19.07.2018).
- Monthly FPPCA: HESCOM Dec 2026 (-Rs 0.14/kWh) verified; all unverified ESCOM/month
  pairs are explicitly flagged ``"unverified"`` and accept manual bill input.
"""

from __future__ import annotations

from functools import lru_cache
import json
import math
from pathlib import Path
import re
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
_TARIFFS_PATH = _ROOT / "data" / "tariffs.json"
_DISTRICTS_PATH = _ROOT / "data" / "karnataka_districts.json"

ESCOM_CODES: tuple[str, ...] = ("BESCOM", "MESCOM", "CESC", "HESCOM", "GESCOM")
_MONTH_RE = re.compile(r"^(\d{4})-(0[1-9]|1[0-2])$")
_TAX_BASES = {"energy_and_fixed", "all_current_charges", "energy_only"}


@lru_cache(maxsize=2)
def _load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def load_karnataka_tariff_data() -> dict[str, Any]:
    """Return the verified Karnataka section from ``data/tariffs.json``."""
    data = _load_json(_TARIFFS_PATH)
    ka = data.get("states", {}).get("karnataka")
    if not isinstance(ka, dict) or "lt3a_by_fy" not in ka:
        raise ValueError("data/tariffs.json is missing Karnataka LT-3(a) data")
    return ka


def load_karnataka_districts_data() -> dict[str, Any]:
    """Return all 31 Karnataka districts and ESCOM mappings from ``data/karnataka_districts.json``."""
    data = _load_json(_DISTRICTS_PATH)
    if not isinstance(data, dict) or not data.get("districts"):
        raise ValueError("data/karnataka_districts.json is missing districts list")
    return data


def list_karnataka_districts() -> list[str]:
    """Return sorted canonical names of all 31 Karnataka districts."""
    data = load_karnataka_districts_data()
    return sorted(str(row["district"]) for row in data["districts"])


def resolve_escom_for_district(district_or_escom: str) -> dict[str, Any]:
    """Resolve a Karnataka district, legacy city/district alias, or ESCOM code."""
    query = str(district_or_escom or "").strip()
    if not query:
        raise ValueError("District or ESCOM name cannot be empty.")
    norm = re.sub(r"\s+", " ", query).casefold()

    districts_data = load_karnataka_districts_data()
    tariffs_ka = load_karnataka_tariff_data()
    escom_meta = districts_data.get("escoms", {})
    escom_tariff_meta = tariffs_ka.get("escoms", {})

    for row in districts_data["districts"]:
        canon = str(row["district"])
        aliases = [str(a) for a in row.get("aliases", [])]
        if norm == canon.casefold() or any(norm == a.casefold() for a in aliases):
            code = str(row["escom"])
            meta = escom_meta.get(code, {})
            tmeta = escom_tariff_meta.get(code, {})
            return {
                "district": canon,
                "escom": code,
                "escom_name": str(meta.get("name", code)),
                "website": str(meta.get("website", "")),
                "lat": float(row["lat"]),
                "lon": float(row["lon"]),
                "apr_fy25_trueup_paise_per_kwh": float(tmeta.get("apr_fy25_trueup_paise_per_kwh", 0.0)),
                "apr_trueup_status": str(tmeta.get("apr_trueup_status", "unverified")),
                "apr_trueup_source_url": str(tmeta.get("apr_trueup_source_url", "")),
                "matched_via": "district",
            }

    upper = norm.upper()
    if upper in ESCOM_CODES and upper in escom_meta:
        meta = escom_meta[upper]
        tmeta = escom_tariff_meta.get(upper, {})
        first_dist = str((meta.get("districts") or ["Bengaluru Urban"])[0])
        lat, lon = 12.9716, 77.5946
        for row in districts_data["districts"]:
            if str(row["district"]) == first_dist:
                lat, lon = float(row["lat"]), float(row["lon"])
                break
        return {
            "district": first_dist,
            "escom": upper,
            "escom_name": str(meta.get("name", upper)),
            "website": str(meta.get("website", "")),
            "lat": lat,
            "lon": lon,
            "apr_fy25_trueup_paise_per_kwh": float(tmeta.get("apr_fy25_trueup_paise_per_kwh", 0.0)),
            "apr_trueup_status": str(tmeta.get("apr_trueup_status", "unverified")),
            "apr_trueup_source_url": str(tmeta.get("apr_trueup_source_url", "")),
            "matched_via": "escom_code",
        }

    raise ValueError(
        f"Unrecognized Karnataka district or ESCOM '{district_or_escom}'. "
        f"Valid ESCOMs: {', '.join(ESCOM_CODES)}."
    )


def billing_fy_for_month(billing_month: str) -> str:
    """Map YYYY-MM billing month to Karnataka financial year ('FY2025-26'..'FY2027-28')."""
    text = str(billing_month or "").strip()
    m = _MONTH_RE.match(text)
    if not m:
        raise ValueError(
            f"billing_month must be in 'YYYY-MM' format (e.g. '2026-11'), got {billing_month!r}."
        )
    year = int(m.group(1))
    month = int(m.group(2))
    start_year = year if month >= 4 else year - 1
    end_short = (start_year + 1) % 100
    fy = f"FY{start_year}-{end_short:02d}"
    ka = load_karnataka_tariff_data()
    if fy not in ka["lt3a_by_fy"]:
        valid = ", ".join(sorted(ka["lt3a_by_fy"].keys()))
        raise ValueError(
            f"Billing month {text} resolves to {fy}, outside verified KERC MYT control period ({valid})."
        )
    return fy


def round_billed_load_kw(sanctioned_load_kw: float) -> float:
    """Round LT sanctioned load to nearest 0.25 kW with 1.0 kW minimum (KERC TO-2025 Annexure-9 para 23)."""
    val = float(sanctioned_load_kw)
    if not math.isfinite(val) or val <= 0.0:
        raise ValueError("sanctioned_load_kw must be a positive finite number.")
    return max(1.0, round(val * 4.0) / 4.0)


def kerc_round_rupee(amount: float) -> int:
    """Round bill amount to nearest Rupee: 50 paise and above rounded up (KERC Annexure-9 rule 7)."""
    paise = round(float(amount) * 100.0)
    rupees, rem = divmod(abs(paise), 100)
    if rem >= 50:
        rupees += 1
    return -rupees if paise < 0 else rupees


def calculate_lt3a_bill(
    district_or_escom: str,
    sanctioned_load_kw: float,
    units_kwh: float,
    billing_month: str,
    *,
    fppca_rs_per_kwh: float | None = None,
    pg_surcharge_rs_per_kwh: float | None = None,
    other_adjustments_rs: float = 0.0,
    apr_trueup_rs: float | None = None,
    fy25_avg_monthly_kwh: float | None = None,
    rural_panchayat_rebate: bool = False,
    demand_based_optional: bool = False,
    meter_rent_rs: float = 0.0,
    arrears_rs: float = 0.0,
    tax_base: str = "energy_and_fixed",
    custom_energy_rate_rs: float | None = None,
    custom_fixed_rate_rs: float | None = None,
) -> dict[str, Any]:
    """Compute an itemized Karnataka ESCOM LT-3(a) commercial electricity bill.

    Returns exact line-by-line charges, verification status per component, effective
    rates, regulatory flags (ToD=False, Gruha Jyothi=False), and transparent formulas.
    """
    if isinstance(sanctioned_load_kw, bool) or not math.isfinite(float(sanctioned_load_kw)) or float(sanctioned_load_kw) <= 0:
        raise ValueError("sanctioned_load_kw must be a positive number.")
    if isinstance(units_kwh, bool) or not math.isfinite(float(units_kwh)) or float(units_kwh) < 0:
        raise ValueError("units_kwh must be a non-negative finite number.")
    if tax_base not in _TAX_BASES:
        raise ValueError(f"tax_base must be one of {sorted(_TAX_BASES)}, got {tax_base!r}.")

    resolved = resolve_escom_for_district(district_or_escom)
    escom = resolved["escom"]
    fy = billing_fy_for_month(billing_month)
    ka = load_karnataka_tariff_data()
    fy_cfg = ka["lt3a_by_fy"][fy]
    escom_cfg = ka["escoms"][escom]
    tax_cfg = ka["electricity_tax"]

    units = float(units_kwh)
    raw_load = float(sanctioned_load_kw)
    billed_load = round_billed_load_kw(raw_load)

    # Energy & Fixed rates
    energy_rate = (
        float(custom_energy_rate_rs)
        if custom_energy_rate_rs is not None
        else float(fy_cfg["energy_charge_inr_per_kwh"])
    )
    energy_status = "user_entered" if custom_energy_rate_rs is not None else str(fy_cfg["verification_status"])

    default_fixed_rate = float(
        fy_cfg["demand_based_fixed_charge_inr_per_kw"]
        if (demand_based_optional and raw_load > 5.0)
        else fy_cfg["fixed_charge_inr_per_kw"]
    )
    fixed_rate = float(custom_fixed_rate_rs) if custom_fixed_rate_rs is not None else default_fixed_rate
    fixed_status = "user_entered" if custom_fixed_rate_rs is not None else str(fy_cfg["verification_status"])

    # FPPCA lookup for ESCOM + billing_month
    monthly_map = escom_cfg.get("fppca_monthly_inr_per_kwh", {})
    if fppca_rs_per_kwh is not None:
        fppca_rate = float(fppca_rs_per_kwh)
        if not math.isfinite(fppca_rate):
            raise ValueError("fppca_rs_per_kwh must be finite.")
        fppca_status = "user_entered"
        fppca_source = "User bill input"
        fppca_eff_date = billing_month + "-01"
    elif billing_month in monthly_map:
        entry = monthly_map[billing_month]
        fppca_rate = float(entry["rate_inr_per_kwh"])
        fppca_status = str(entry.get("verification_status", "verified"))
        fppca_source = str(entry.get("source_url", ""))
        fppca_eff_date = str(entry.get("effective_date", billing_month + "-01"))
    else:
        fppca_rate = 0.0
        fppca_status = "unverified"
        fppca_source = escom_cfg.get("apr_trueup_source_url", "No verified monthly FPPCA order ingested for this ESCOM/month")
        fppca_eff_date = "unverified"

    # P&G Surcharge
    if pg_surcharge_rs_per_kwh is not None:
        pg_rate = float(pg_surcharge_rs_per_kwh)
        pg_status = "user_entered"
    else:
        pg_rate = float(fy_cfg["pg_surcharge_inr_per_kwh"])
        pg_status = "verified"

    # Core charge lines (rounded to paise cleanly)
    energy_charge_rs = round(units * energy_rate, 2)
    fixed_charge_rs = round(billed_load * fixed_rate, 2)
    fppca_charge_rs = round(units * fppca_rate, 2)
    pg_surcharge_rs = round(units * pg_rate, 2)

    # Electricity tax (9% GoK statutory)
    tax_pct = float(tax_cfg["rate_pct"])
    if tax_base == "energy_and_fixed":
        taxable_amount_rs = energy_charge_rs + fixed_charge_rs
        tax_base_label = "energy + fixed charges"
    elif tax_base == "all_current_charges":
        taxable_amount_rs = energy_charge_rs + fixed_charge_rs + fppca_charge_rs + pg_surcharge_rs
        tax_base_label = "energy + fixed + FPPCA + P&G"
    else:
        taxable_amount_rs = energy_charge_rs
        tax_base_label = "energy charges only"
    electricity_tax_rs = round(taxable_amount_rs * (tax_pct / 100.0), 2)

    # Other adjustments: Village Panchayat Rebate, FY25 APR True-up, meter rent, manual other, arrears
    rural_rebate_rs = (
        round(-units * float(fy_cfg["rural_panchayat_rebate_inr_per_kwh"]), 2)
        if rural_panchayat_rebate
        else 0.0
    )

    apr_rate_paise = float(resolved["apr_fy25_trueup_paise_per_kwh"])
    apr_in_window = "2026-05" <= billing_month <= "2027-04"
    if apr_trueup_rs is not None:
        computed_apr_rs = round(float(apr_trueup_rs), 2)
        apr_status = "user_entered"
    elif apr_in_window and fy25_avg_monthly_kwh is not None:
        computed_apr_rs = round(float(fy25_avg_monthly_kwh) * (apr_rate_paise / 100.0), 2)
        apr_status = resolved["apr_trueup_status"]
    else:
        computed_apr_rs = 0.0
        apr_status = "not_applied_without_fy25_baseline" if apr_in_window else "outside_apr_window"

    meter_rent_val = round(float(meter_rent_rs), 2)
    manual_other_val = round(float(other_adjustments_rs), 2)
    arrears_val = round(float(arrears_rs), 2)
    other_adjustments_total_rs = round(
        rural_rebate_rs + computed_apr_rs + meter_rent_val + manual_other_val + arrears_val, 2
    )

    total_exact_rs = round(
        energy_charge_rs
        + fixed_charge_rs
        + fppca_charge_rs
        + pg_surcharge_rs
        + electricity_tax_rs
        + other_adjustments_total_rs,
        2,
    )
    total_rounded_rs = float(kerc_round_rupee(total_exact_rs))

    effective_variable_rate = round(
        energy_rate + fppca_rate + pg_rate + (energy_rate * (tax_pct / 100.0) if tax_base != "all_current_charges" else (energy_rate + fppca_rate + pg_rate) * (tax_pct / 100.0)),
        4,
    )
    effective_avg_rate = round(total_exact_rs / units, 4) if units > 0 else round(effective_variable_rate, 4)

    line_items = [
        {
            "key": "energy_charge",
            "label": "Energy Charge (LT-3a)",
            "rate_display": f"₹{energy_rate:.2f}/kWh × {units:.1f} kWh",
            "amount_rs": energy_charge_rs,
            "formula": f"{units:.2f} kWh × ₹{energy_rate:.2f}/kWh = ₹{energy_charge_rs:.2f}",
            "verification_status": energy_status,
            "source_url": str(fy_cfg["source_url"]),
            "effective_date": str(fy_cfg["effective_date"]),
            "last_checked_date": str(fy_cfg["last_checked_date"]),
        },
        {
            "key": "fixed_charge",
            "label": "Fixed / Demand Charge",
            "rate_display": f"₹{fixed_rate:.2f}/kW × {billed_load:.2f} kW",
            "amount_rs": fixed_charge_rs,
            "formula": f"{billed_load:.2f} kW × ₹{fixed_rate:.2f}/kW = ₹{fixed_charge_rs:.2f}",
            "verification_status": fixed_status,
            "source_url": str(fy_cfg["source_url"]),
            "effective_date": str(fy_cfg["effective_date"]),
            "last_checked_date": str(fy_cfg["last_checked_date"]),
        },
        {
            "key": "fppca_charge",
            "label": f"FPPCA ({escom}, {billing_month})",
            "rate_display": f"₹{fppca_rate:+.2f}/kWh × {units:.1f} kWh" + (" [unverified]" if fppca_status == "unverified" else ""),
            "amount_rs": fppca_charge_rs,
            "formula": f"{units:.2f} kWh × ₹{fppca_rate:+.2f}/kWh = ₹{fppca_charge_rs:.2f}",
            "verification_status": fppca_status,
            "source_url": fppca_source,
            "effective_date": fppca_eff_date,
            "last_checked_date": str(escom_cfg["last_checked_date"]),
        },
        {
            "key": "pg_surcharge",
            "label": "P&G Surcharge (Govt. Portion)",
            "rate_display": f"₹{pg_rate:.2f}/kWh × {units:.1f} kWh",
            "amount_rs": pg_surcharge_rs,
            "formula": f"{units:.2f} kWh × ₹{pg_rate:.2f}/kWh = ₹{pg_surcharge_rs:.2f}",
            "verification_status": pg_status,
            "source_url": ka["sources"][4]["url"],
            "effective_date": "2025-04-01",
            "last_checked_date": "2026-12-04",
        },
        {
            "key": "electricity_tax",
            "label": f"Electricity Tax ({tax_pct:.0f}%)",
            "rate_display": f"{tax_pct:.0f}% of {tax_base_label}",
            "amount_rs": electricity_tax_rs,
            "formula": f"{tax_pct:.0f}% × ₹{taxable_amount_rs:.2f} = ₹{electricity_tax_rs:.2f}",
            "verification_status": str(tax_cfg["verification_status"]),
            "source_url": str(tax_cfg["source_url"]),
            "effective_date": str(tax_cfg["effective_date"]),
            "last_checked_date": str(tax_cfg["last_checked_date"]),
        },
        {
            "key": "other_adjustments",
            "label": "Other Adjustments (APR / Rebates / Arrears)",
            "rate_display": (
                f"Rural ₹{rural_rebate_rs:+.2f}, APR FY25 ₹{computed_apr_rs:+.2f}, "
                f"Manual ₹{manual_other_val + meter_rent_val + arrears_val:+.2f}"
            ),
            "amount_rs": other_adjustments_total_rs,
            "formula": (
                f"rural_rebate(₹{rural_rebate_rs:+.2f}) + apr_fy25(₹{computed_apr_rs:+.2f}) "
                f"+ meter_rent(₹{meter_rent_val:.2f}) + other(₹{manual_other_val:.2f}) + arrears(₹{arrears_val:.2f}) "
                f"= ₹{other_adjustments_total_rs:.2f}"
            ),
            "verification_status": resolved["apr_trueup_status"],
            "source_url": resolved["apr_trueup_source_url"],
            "effective_date": "2026-05-01",
            "last_checked_date": "2026-12-04",
        },
    ]

    unverified_items = [item["label"] for item in line_items if item["verification_status"] == "unverified"]
    formula = (
        f"[{escom} LT-3(a) {fy}, {resolved['district']}, {billing_month}] "
        f"energy=₹{energy_charge_rs:.2f} ({units:.1f}×₹{energy_rate:.2f}) + "
        f"fixed=₹{fixed_charge_rs:.2f} ({billed_load:.2f}kW×₹{fixed_rate:.2f}) + "
        f"fppca=₹{fppca_charge_rs:.2f} [{fppca_status}] + "
        f"pg=₹{pg_surcharge_rs:.2f} + "
        f"tax({tax_pct:.0f}%)=₹{electricity_tax_rs:.2f} + "
        f"other=₹{other_adjustments_total_rs:.2f} = ₹{total_exact_rs:.2f} "
        f"(rounded payable ₹{total_rounded_rs:.0f})"
    )

    return {
        "escom": escom,
        "escom_name": resolved["escom_name"],
        "district": resolved["district"],
        "lat": resolved["lat"],
        "lon": resolved["lon"],
        "category": "LT-3(a) Commercial",
        "billing_month": billing_month,
        "financial_year": fy,
        "sanctioned_load_kw": raw_load,
        "billed_load_kw": billed_load,
        "units_kwh": units,
        "energy_rate_rs_per_kwh": energy_rate,
        "fixed_rate_rs_per_kw": fixed_rate,
        "fppca_rate_rs_per_kwh": fppca_rate,
        "fppca_status": fppca_status,
        "pg_surcharge_rate_rs_per_kwh": pg_rate,
        "electricity_tax_pct": tax_pct,
        "tax_base": tax_base,
        "energy_charge_rs": energy_charge_rs,
        "fixed_charge_rs": fixed_charge_rs,
        "fppca_charge_rs": fppca_charge_rs,
        "pg_surcharge_rs": pg_surcharge_rs,
        "electricity_tax_rs": electricity_tax_rs,
        "rural_rebate_rs": rural_rebate_rs,
        "apr_fy25_trueup_rate_paise_per_kwh": apr_rate_paise,
        "apr_fy25_trueup_rs": computed_apr_rs,
        "apr_fy25_status": apr_status,
        "other_adjustments_rs": other_adjustments_total_rs,
        "total_exact_rs": total_exact_rs,
        "total_bill_rs": total_rounded_rs,
        "effective_variable_rate_rs_per_kwh": effective_variable_rate,
        "effective_avg_rate_rs_per_kwh": effective_avg_rate,
        "tod_applicable": False,
        "gruha_jyothi_eligible": False,
        "pm_surya_ghar_eligible": False,
        "line_items": line_items,
        "unverified_items": unverified_items,
        "dspv_rules": ka["dspv_rooftop_solar"],
        "formula": formula,
    }


def evaluate_bill_reproduction(actual_bill_rs: float, calculated_bill_rs: float, *, tolerance_pct: float = 2.0) -> dict[str, Any]:
    """Compare calculated ESCOM bill against a user-supplied real bill within tolerance_pct (default 2%)."""
    actual = float(actual_bill_rs)
    calc = float(calculated_bill_rs)
    if actual <= 0:
        raise ValueError("actual_bill_rs must be positive.")
    diff_rs = calc - actual
    diff_pct = abs(diff_rs) / actual * 100.0
    return {
        "actual_bill_rs": round(actual, 2),
        "calculated_bill_rs": round(calc, 2),
        "diff_rs": round(diff_rs, 2),
        "diff_pct": round(diff_pct, 3),
        "within_tolerance": diff_pct <= float(tolerance_pct),
        "tolerance_pct": float(tolerance_pct),
        "formula": f"|₹{calc:.2f} - ₹{actual:.2f}| / ₹{actual:.2f} × 100 = {diff_pct:.2f}% (limit {tolerance_pct:.1f}%)",
    }


def summarize_bill_history(bills: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize stored monthly bills via calc.forecast.forecast_next_bill."""
    from calc.forecast import forecast_next_bill

    return forecast_next_bill(bills)
