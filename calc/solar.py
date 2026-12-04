"""Solar yield lookup, rooftop sizing, financial evaluation, and payback curves.

Designed for WattWise to evaluate rooftop solar PV and battery storage for
small commercial shops in India (INR). Every function exposes assumptions as
explicit parameters with documented defaults and returns plain Python types
(including a human-readable ``"formula"`` string for UI transparency).
"""

from __future__ import annotations

import copy
import json
import math
import os
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

# ---------------------------------------------------------------------------
# Default assumptions (India small-shop rooftop solar context)
# ---------------------------------------------------------------------------
PVGIS_API_URL = "https://re.jrc.ec.europa.eu/api/v5_3/PVcalc"
DEFAULT_CACHE_PATH = os.path.join(tempfile.gettempdir(), "wattwise_pvgis_cache.json")

DEFAULT_FALLBACK_YIELD_KWH_PER_KWP_DAY = 4.5
DEFAULT_SYSTEM_LOSS_PCT = 14.0
DEFAULT_SLOPE_DEG = 15.0
DEFAULT_AZIMUTH_DEG = 0.0
DEFAULT_PV_TECH = "crystSi"
DEFAULT_MOUNTING_PLACE = "free"
DEFAULT_TIMEOUT_S = 8.0
DEFAULT_COORD_PRECISION = 3
DEFAULT_CACHE_TTL_DAYS = 30.0

DEFAULT_AREA_PER_KW_M2 = 7.0
DEFAULT_DAYS_PER_MONTH = 30.0
DEFAULT_DAYS_PER_YEAR = 365.0
DEFAULT_DAYTIME_SHARE = 0.7
DEFAULT_PANEL_WATTAGE_W = 550.0

DEFAULT_TARIFF_INR_PER_KWH = 8.0
DEFAULT_SOLAR_COST_PER_KW_INR = 55000.0
DEFAULT_BATTERY_COST_PER_KWH_INR = 15000.0
DEFAULT_BATTERY_DOD = 0.8
DEFAULT_BATTERY_EFFICIENCY = 0.9
DEFAULT_DEGRADATION_RATE = 0.005  # 0.5% per year
DEFAULT_CO2_KG_PER_KWH = 0.82
DEFAULT_LIFETIME_YEARS = 25

_CACHE_LOCK = threading.Lock()
_YIELD_MEMORY_CACHE: dict[str, dict[str, Any]] = {}


# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------
def _require_finite(value: float, name: str) -> float:
    """Validate that a numeric input is not bool and is finite, returning float."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{name} must be a number, got {type(value).__name__}")
    num = float(value)
    if not math.isfinite(num):
        raise ValueError(f"{name} must be finite, got {value!r}")
    return num


def _require_non_negative(value: float, name: str) -> float:
    """Validate that a numeric input is >= 0 and finite."""
    num = _require_finite(value, name)
    if num < 0.0:
        raise ValueError(f"{name} must be non-negative, got {num}")
    return num


def _require_positive(value: float, name: str) -> float:
    """Validate that a numeric input is > 0 and finite."""
    num = _require_finite(value, name)
    if num <= 0.0:
        raise ValueError(f"{name} must be positive, got {num}")
    return num


def _require_fraction(value: float, name: str, *, allow_zero: bool = True, allow_one: bool = True) -> float:
    """Validate a fractional parameter in [0, 1] (with configurable endpoints)."""
    num = _require_finite(value, name)
    lower_ok = num >= 0.0 if allow_zero else num > 0.0
    upper_ok = num <= 1.0 if allow_one else num < 1.0
    if not (lower_ok and upper_ok):
        left = "[" if allow_zero else "("
        right = "]" if allow_one else ")"
        raise ValueError(f"{name} must be in {left}0, 1{right}, got {num}")
    return num


# ---------------------------------------------------------------------------
# PVGIS yield lookup & cache helpers
# ---------------------------------------------------------------------------
def clear_yield_cache(cache_path: str | None = DEFAULT_CACHE_PATH) -> None:
    """Clear the in-memory PVGIS cache and remove the disk cache file if present."""
    with _CACHE_LOCK:
        _YIELD_MEMORY_CACHE.clear()
        if cache_path and os.path.exists(cache_path):
            try:
                os.remove(cache_path)
            except OSError:
                pass


def _make_yield_cache_key(
    lat: float,
    lon: float,
    coord_precision: int,
    system_loss_pct: float,
    optimal_angles: bool,
    slope_deg: float,
    azimuth_deg: float,
    pv_tech: str,
    mounting_place: str,
) -> str:
    """Build a deterministic cache key for PVGIS parameters."""
    return json.dumps(
        {
            "lat": round(lat, coord_precision),
            "lon": round(lon, coord_precision),
            "loss": round(system_loss_pct, 3),
            "optimal": bool(optimal_angles),
            "slope": None if optimal_angles else round(slope_deg, 2),
            "azimuth": None if optimal_angles else round(azimuth_deg, 2),
            "tech": pv_tech,
            "mounting": mounting_place,
        },
        sort_keys=True,
    )


def _read_disk_cache(cache_path: str) -> dict[str, dict[str, Any]]:
    """Load JSON disk cache safely, returning an empty dict on error."""
    if not os.path.exists(cache_path):
        return {}
    try:
        with open(cache_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return {}


def _write_disk_cache(cache_path: str, cache_data: dict[str, dict[str, Any]]) -> None:
    """Persist JSON disk cache atomically when possible."""
    try:
        parent = os.path.dirname(cache_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        tmp_path = f"{cache_path}.{os.getpid()}.tmp"
        with open(tmp_path, "w", encoding="utf-8") as fh:
            json.dump(cache_data, fh, indent=2)
        os.replace(tmp_path, cache_path)
    except OSError:
        pass


def _get_cached_yield(key: str, cache_path: str | None, ttl_seconds: float) -> dict[str, Any] | None:
    """Return a non-expired cached PVGIS entry from memory or disk, or None."""
    now = time.time()
    with _CACHE_LOCK:
        entry = _YIELD_MEMORY_CACHE.get(key)
        if entry is not None:
            if now - float(entry.get("cached_at", 0.0)) <= ttl_seconds:
                return copy.deepcopy(entry["payload"])
            _YIELD_MEMORY_CACHE.pop(key, None)

        if cache_path:
            disk_cache = _read_disk_cache(cache_path)
            disk_entry = disk_cache.get(key)
            if isinstance(disk_entry, dict) and isinstance(disk_entry.get("payload"), dict):
                if now - float(disk_entry.get("cached_at", 0.0)) <= ttl_seconds:
                    _YIELD_MEMORY_CACHE[key] = copy.deepcopy(disk_entry)
                    return copy.deepcopy(disk_entry["payload"])
    return None


def _store_cached_yield(key: str, payload: dict[str, Any], cache_path: str | None) -> None:
    """Store a successful PVGIS response in memory and optional disk cache."""
    entry = {"cached_at": time.time(), "payload": copy.deepcopy(payload)}
    with _CACHE_LOCK:
        _YIELD_MEMORY_CACHE[key] = entry
        if cache_path:
            disk_cache = _read_disk_cache(cache_path)
            disk_cache[key] = entry
            _write_disk_cache(cache_path, disk_cache)


def _fetch_pvgis_json(url: str, timeout_s: float) -> dict[str, Any]:
    """Perform an HTTP GET to PVGIS and decode the JSON body."""
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "WattWise/1.0 (rooftop-solar-calculator)"},
    )
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        status = getattr(resp, "status", 200)
        if status and int(status) >= 400:
            raise urllib.error.HTTPError(url, int(status), "PVGIS HTTP error", resp.headers, None)
        raw = resp.read().decode("utf-8")
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise ValueError("PVGIS response root must be a JSON object")
    return parsed


def _parse_pvgis_response(data: dict[str, Any]) -> dict[str, Any]:
    """Extract specific daily/annual/monthly yields and mounting metadata from PVGIS JSON."""
    outputs = data["outputs"]
    totals_fixed = outputs["totals"]["fixed"]
    daily_yield = float(totals_fixed["E_d"])
    if not math.isfinite(daily_yield) or daily_yield <= 0.0:
        raise ValueError(f"Invalid PVGIS E_d value: {daily_yield!r}")

    annual_yield_raw = totals_fixed.get("E_y")
    annual_yield = (
        float(annual_yield_raw)
        if isinstance(annual_yield_raw, (int, float)) and not isinstance(annual_yield_raw, bool)
        else daily_yield * DEFAULT_DAYS_PER_YEAR
    )

    monthly_list: list[float] = []
    monthly_fixed = outputs.get("monthly", {}).get("fixed")
    if isinstance(monthly_fixed, list) and len(monthly_fixed) == 12:
        try:
            monthly_sorted = sorted(monthly_fixed, key=lambda item: int(item.get("month", 0)))
            monthly_list = [round(float(item["E_d"]), 3) for item in monthly_sorted]
        except (KeyError, TypeError, ValueError):
            monthly_list = []
    if len(monthly_list) != 12:
        monthly_list = [round(daily_yield, 3)] * 12

    inputs_block = data.get("inputs") if isinstance(data.get("inputs"), dict) else {}
    mounting_fixed = (
        inputs_block.get("mounting_system", {}).get("fixed", {})
        if isinstance(inputs_block.get("mounting_system"), dict)
        else {}
    )
    slope_val = mounting_fixed.get("slope", {}).get("value") if isinstance(mounting_fixed.get("slope"), dict) else None
    azimuth_val = (
        mounting_fixed.get("azimuth", {}).get("value") if isinstance(mounting_fixed.get("azimuth"), dict) else None
    )
    radiation_db = (
        inputs_block.get("meteo_data", {}).get("radiation_db")
        if isinstance(inputs_block.get("meteo_data"), dict)
        else None
    )

    return {
        "yield_kwh_per_kwp_day": round(daily_yield, 3),
        "annual_yield_kwh_per_kwp": round(annual_yield, 2),
        "monthly_yield_kwh_per_kwp_day": monthly_list,
        "optimal_slope_deg": (
            float(slope_val) if isinstance(slope_val, (int, float)) and not isinstance(slope_val, bool) else None
        ),
        "optimal_azimuth_deg": (
            float(azimuth_val) if isinstance(azimuth_val, (int, float)) and not isinstance(azimuth_val, bool) else None
        ),
        "radiation_db": str(radiation_db) if radiation_db is not None else None,
    }


def _format_yield_formula(
    *,
    lat: float,
    lon: float,
    system_loss_pct: float,
    optimal_angles: bool,
    slope_deg: float,
    azimuth_deg: float,
    daily_yield: float,
    annual_yield: float,
    source: str,
    cached: bool,
    fallback_reason: str | None,
) -> str:
    """Build a transparent formula explanation string for get_solar_yield."""
    angle_desc = (
        "optimal tilt & azimuth"
        if optimal_angles
        else f"tilt={slope_deg:.1f}°, azimuth={azimuth_deg:.1f}°"
    )
    if source == "pvgis":
        cache_tag = " [from cache]" if cached else ""
        return (
            f"Specific Yield = PVGIS PVcalc (lat={lat:.3f}, lon={lon:.3f}, "
            f"peakpower=1 kWp, loss={system_loss_pct:.1f}%, {angle_desc}){cache_tag} "
            f"= {daily_yield:.2f} kWh/kWp/day ({annual_yield:.1f} kWh/kWp/yr)"
        )
    reason = f" ({fallback_reason})" if fallback_reason else ""
    return (
        f"Specific Yield = Fallback India average{reason} -> "
        f"{daily_yield:.2f} kWh/kWp/day ({annual_yield:.1f} kWh/kWp/yr)"
    )


def get_solar_yield(
    lat: float,
    lon: float,
    *,
    system_loss_pct: float = DEFAULT_SYSTEM_LOSS_PCT,
    fallback_yield_kwh_per_kwp_day: float = DEFAULT_FALLBACK_YIELD_KWH_PER_KWP_DAY,
    optimal_angles: bool = True,
    slope_deg: float = DEFAULT_SLOPE_DEG,
    azimuth_deg: float = DEFAULT_AZIMUTH_DEG,
    pv_tech: str = DEFAULT_PV_TECH,
    mounting_place: str = DEFAULT_MOUNTING_PLACE,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    coord_precision: int = DEFAULT_COORD_PRECISION,
    use_cache: bool = True,
    cache_ttl_days: float = DEFAULT_CACHE_TTL_DAYS,
    cache_path: str | None = DEFAULT_CACHE_PATH,
    api_base_url: str = PVGIS_API_URL,
) -> dict[str, Any]:
    """Fetch specific daily solar PV yield (kWh/kWp/day) from the free PVGIS API.

    Caches successful PVGIS responses in memory and an optional JSON cache file.
    Falls back cleanly to ``fallback_yield_kwh_per_kwp_day`` (default 4.5) when
    offline or when PVGIS fails/errors, without poisoning the cache.
    """
    lat_f = _require_finite(lat, "lat")
    lon_f = _require_finite(lon, "lon")
    if not (-90.0 <= lat_f <= 90.0):
        raise ValueError(f"lat must be between -90 and 90, got {lat_f}")
    if not (-180.0 <= lon_f <= 180.0):
        raise ValueError(f"lon must be between -180 and 180, got {lon_f}")

    loss_f = _require_non_negative(system_loss_pct, "system_loss_pct")
    if loss_f >= 100.0:
        raise ValueError(f"system_loss_pct must be < 100, got {loss_f}")
    fallback_f = _require_positive(fallback_yield_kwh_per_kwp_day, "fallback_yield_kwh_per_kwp_day")
    slope_f = _require_finite(slope_deg, "slope_deg")
    azimuth_f = _require_finite(azimuth_deg, "azimuth_deg")
    timeout_f = _require_positive(timeout_s, "timeout_s")
    ttl_seconds = _require_non_negative(cache_ttl_days, "cache_ttl_days") * 86400.0
    if not isinstance(coord_precision, int) or isinstance(coord_precision, bool) or coord_precision < 0:
        raise ValueError(f"coord_precision must be a non-negative integer, got {coord_precision!r}")

    cache_key = _make_yield_cache_key(
        lat_f,
        lon_f,
        coord_precision,
        loss_f,
        optimal_angles,
        slope_f,
        azimuth_f,
        pv_tech,
        mounting_place,
    )

    if use_cache:
        cached_payload = _get_cached_yield(cache_key, cache_path, ttl_seconds)
        if cached_payload is not None:
            cached_payload["cached"] = True
            cached_payload["lat"] = round(lat_f, 6)
            cached_payload["lon"] = round(lon_f, 6)
            cached_payload["formula"] = _format_yield_formula(
                lat=lat_f,
                lon=lon_f,
                system_loss_pct=loss_f,
                optimal_angles=optimal_angles,
                slope_deg=slope_f,
                azimuth_deg=azimuth_f,
                daily_yield=float(cached_payload["yield_kwh_per_kwp_day"]),
                annual_yield=float(cached_payload["annual_yield_kwh_per_kwp"]),
                source=str(cached_payload["source"]),
                cached=True,
                fallback_reason=None,
            )
            return cached_payload

    query_params: dict[str, Any] = {
        "lat": round(lat_f, 6),
        "lon": round(lon_f, 6),
        "peakpower": 1.0,
        "loss": loss_f,
        "pvtechchoice": pv_tech,
        "mountingplace": mounting_place,
        "outputformat": "json",
    }
    if optimal_angles:
        query_params["optimalangles"] = 1
    else:
        query_params["angle"] = slope_f
        query_params["aspect"] = azimuth_f

    url = f"{api_base_url}?{urllib.parse.urlencode(query_params)}"

    try:
        raw_json = _fetch_pvgis_json(url, timeout_f)
        parsed = _parse_pvgis_response(raw_json)
        payload: dict[str, Any] = {
            "yield_kwh_per_kwp_day": float(parsed["yield_kwh_per_kwp_day"]),
            "annual_yield_kwh_per_kwp": float(parsed["annual_yield_kwh_per_kwp"]),
            "monthly_yield_kwh_per_kwp_day": [float(v) for v in parsed["monthly_yield_kwh_per_kwp_day"]],
            "optimal_slope_deg": parsed["optimal_slope_deg"],
            "optimal_azimuth_deg": parsed["optimal_azimuth_deg"],
            "radiation_db": parsed["radiation_db"],
            "source": "pvgis",
            "cached": False,
            "fallback_reason": None,
            "lat": round(lat_f, 6),
            "lon": round(lon_f, 6),
            "system_loss_pct": round(loss_f, 2),
            "formula": _format_yield_formula(
                lat=lat_f,
                lon=lon_f,
                system_loss_pct=loss_f,
                optimal_angles=optimal_angles,
                slope_deg=slope_f,
                azimuth_deg=azimuth_f,
                daily_yield=float(parsed["yield_kwh_per_kwp_day"]),
                annual_yield=float(parsed["annual_yield_kwh_per_kwp"]),
                source="pvgis",
                cached=False,
                fallback_reason=None,
            ),
        }
        if use_cache:
            _store_cached_yield(cache_key, payload, cache_path)
        return payload
    except (
        urllib.error.URLError,
        urllib.error.HTTPError,
        TimeoutError,
        OSError,
        json.JSONDecodeError,
        KeyError,
        TypeError,
        ValueError,
    ) as exc:
        annual_fallback = round(fallback_f * DEFAULT_DAYS_PER_YEAR, 2)
        reason = f"{type(exc).__name__}: {exc}"
        return {
            "yield_kwh_per_kwp_day": round(fallback_f, 3),
            "annual_yield_kwh_per_kwp": annual_fallback,
            "monthly_yield_kwh_per_kwp_day": [round(fallback_f, 3)] * 12,
            "optimal_slope_deg": None,
            "optimal_azimuth_deg": None,
            "radiation_db": None,
            "source": "fallback",
            "cached": False,
            "fallback_reason": reason,
            "lat": round(lat_f, 6),
            "lon": round(lon_f, 6),
            "system_loss_pct": round(loss_f, 2),
            "formula": _format_yield_formula(
                lat=lat_f,
                lon=lon_f,
                system_loss_pct=loss_f,
                optimal_angles=optimal_angles,
                slope_deg=slope_f,
                azimuth_deg=azimuth_f,
                daily_yield=round(fallback_f, 3),
                annual_yield=annual_fallback,
                source="fallback",
                cached=False,
                fallback_reason=reason,
            ),
        }


# ---------------------------------------------------------------------------
# System sizing
# ---------------------------------------------------------------------------
def size_system(
    monthly_kwh: float,
    roof_area_m2: float,
    daytime_share: float = DEFAULT_DAYTIME_SHARE,
    *,
    area_per_kw_m2: float = DEFAULT_AREA_PER_KW_M2,
    daily_yield_kwh_per_kwp: float = DEFAULT_FALLBACK_YIELD_KWH_PER_KWP_DAY,
    days_per_month: float = DEFAULT_DAYS_PER_MONTH,
    include_battery: bool = False,
    net_metering: bool = False,
    panel_wattage_w: float = DEFAULT_PANEL_WATTAGE_W,
    max_kwp_limit: float | None = None,
) -> dict[str, Any]:
    """Recommend rooftop solar capacity (kWp), capped by roof space, shop load, and regulatory limit.

    Without battery storage or net metering, sizing targets the shop's daytime
    consumption (``monthly_kwh * daytime_share``) so generated solar is directly
    self-consumed. When ``include_battery`` or ``net_metering`` is True, load
    sizing considers 100% of ``monthly_kwh``. When ``max_kwp_limit`` is set
    (e.g. KERC DSPV Regulations 2026 sanctioned load cap), sizing never exceeds it.
    """
    monthly_f = _require_non_negative(monthly_kwh, "monthly_kwh")
    roof_f = _require_non_negative(roof_area_m2, "roof_area_m2")
    daytime_f = _require_fraction(daytime_share, "daytime_share")
    area_per_kw_f = _require_positive(area_per_kw_m2, "area_per_kw_m2")
    yield_f = _require_positive(daily_yield_kwh_per_kwp, "daily_yield_kwh_per_kwp")
    days_f = _require_positive(days_per_month, "days_per_month")
    panel_w_f = _require_positive(panel_wattage_w, "panel_wattage_w")
    sanctioned_cap_f = (
        _require_non_negative(max_kwp_limit, "max_kwp_limit")
        if max_kwp_limit is not None
        else None
    )

    roof_cap_kwp = roof_f / area_per_kw_f
    monthly_gen_per_kwp = yield_f * days_f
    effective_share = 1.0 if (include_battery or net_metering) else daytime_f
    target_monthly_kwh = monthly_f * effective_share
    load_cap_kwp = target_monthly_kwh / monthly_gen_per_kwp
    full_load_cap_kwp = monthly_f / monthly_gen_per_kwp

    caps = [roof_cap_kwp, load_cap_kwp]
    batt_caps = [roof_cap_kwp, full_load_cap_kwp]
    if sanctioned_cap_f is not None:
        caps.append(sanctioned_cap_f)
        batt_caps.append(sanctioned_cap_f)

    raw_recommended = min(caps)
    recommended_kwp = round(raw_recommended, 2)
    recommended_with_battery_kwp = round(min(batt_caps), 2)

    if recommended_kwp == 0.0:
        limiting_factor = "zero_input"
    elif sanctioned_cap_f is not None and math.isclose(raw_recommended, sanctioned_cap_f, rel_tol=1e-6, abs_tol=1e-6):
        limiting_factor = "sanctioned_load"
    elif math.isclose(roof_cap_kwp, load_cap_kwp, rel_tol=1e-6, abs_tol=1e-6):
        limiting_factor = "both"
    elif roof_cap_kwp < load_cap_kwp:
        limiting_factor = "roof"
    else:
        limiting_factor = "load"

    est_monthly_gen_kwh = round(recommended_kwp * monthly_gen_per_kwp, 2)
    est_panels = int(math.floor((recommended_kwp * 1000.0) / panel_w_f))

    if include_battery or net_metering:
        share_note = "100% load (battery/net-metering enabled)"
    else:
        share_note = f"{daytime_f * 100:.0f}% daytime share"

    cap_clause = f", Sanctioned Cap {sanctioned_cap_f:.2f} kWp" if sanctioned_cap_f is not None else ""
    formula = (
        f"Recommended kWp = min(Roof Cap, Load Cap{', Regulatory Cap' if sanctioned_cap_f is not None else ''}) = "
        f"min({roof_f:.1f} m² / {area_per_kw_f:.1f} m²/kW = {roof_cap_kwp:.2f} kWp, "
        f"({monthly_f:.1f} kWh/mo * {effective_share:.2f} [{share_note}]) / "
        f"({yield_f:.2f} kWh/kWp/d * {days_f:.0f} d) = {load_cap_kwp:.2f} kWp{cap_clause}) "
        f"= {recommended_kwp:.2f} kWp (capped by {limiting_factor})"
    )

    return {
        "recommended_kwp": float(recommended_kwp),
        "recommended_with_battery_kwp": float(recommended_with_battery_kwp),
        "roof_cap_kwp": float(round(roof_cap_kwp, 2)),
        "load_cap_kwp": float(round(load_cap_kwp, 2)),
        "full_load_cap_kwp": float(round(full_load_cap_kwp, 2)),
        "max_kwp_limit": float(round(sanctioned_cap_f, 2)) if sanctioned_cap_f is not None else None,
        "limiting_factor": limiting_factor,
        "estimated_monthly_generation_kwh": float(est_monthly_gen_kwh),
        "estimated_panels_count": est_panels,
        "inputs": {
            "monthly_kwh": float(monthly_f),
            "roof_area_m2": float(roof_f),
            "daytime_share": float(daytime_f),
            "area_per_kw_m2": float(area_per_kw_f),
            "daily_yield_kwh_per_kwp": float(yield_f),
            "days_per_month": float(days_f),
            "include_battery": bool(include_battery),
            "net_metering": bool(net_metering),
            "panel_wattage_w": float(panel_w_f),
            "max_kwp_limit": float(sanctioned_cap_f) if sanctioned_cap_f is not None else None,
        },
        "formula": formula,
    }


# ---------------------------------------------------------------------------
# Shared financial & energy simulation engine
# ---------------------------------------------------------------------------
def _compute_payback_years(cumulative_cash_flows: list[float], annual_cash_flows: list[float]) -> float | None:
    """Compute interpolated break-even year when cumulative cash flow reaches >= 0.

    Returns ``None`` if upfront cost is not recovered within the modeled horizon.
    """
    if not cumulative_cash_flows or len(cumulative_cash_flows) < 2:
        return None
    if cumulative_cash_flows[0] >= 0.0:
        return 0.0
    for year in range(1, len(cumulative_cash_flows)):
        prev_cum = cumulative_cash_flows[year - 1]
        curr_cum = cumulative_cash_flows[year]
        if prev_cum < 0.0 <= curr_cum:
            step_cf = annual_cash_flows[year]
            if step_cf > 0.0:
                fraction = (-prev_cum) / step_cf
                return round((year - 1) + min(1.0, max(0.0, fraction)), 2)
            return float(year)
    return None


def _resolve_system_and_battery(
    *,
    monthly_kwh: float,
    solar_yield: float,
    days_per_year: float,
    daytime_share: float,
    system_kwp: float | None,
    roof_area_m2: float | None,
    area_per_kw_m2: float,
    battery_kwh: float | None,
    battery_dod: float,
) -> tuple[float, float, bool]:
    """Resolve PV kWp and battery kWh consistently across evaluate_solar and payback_curve."""
    annual_load_kwh = monthly_kwh * 12.0
    annual_gen_per_kwp = solar_yield * days_per_year

    if system_kwp is not None:
        resolved_kwp = _require_non_negative(system_kwp, "system_kwp")
    else:
        full_load_kwp = annual_load_kwh / annual_gen_per_kwp if annual_gen_per_kwp > 0.0 else 0.0
        if roof_area_m2 is not None:
            roof_f = _require_non_negative(roof_area_m2, "roof_area_m2")
            roof_cap = roof_f / area_per_kw_m2
            resolved_kwp = min(full_load_kwp, roof_cap)
        else:
            resolved_kwp = full_load_kwp
        resolved_kwp = round(resolved_kwp, 2)

    battery_auto_sized = battery_kwh is None
    if battery_kwh is None:
        daily_night_kwh = (annual_load_kwh / days_per_year) * (1.0 - daytime_share)
        resolved_battery_kwh = round(daily_night_kwh / battery_dod, 2) if daily_night_kwh > 0.0 else 0.0
    else:
        resolved_battery_kwh = round(_require_non_negative(battery_kwh, "battery_kwh"), 4)

    return resolved_kwp, resolved_battery_kwh, battery_auto_sized


def _simulate_case(
    *,
    case_key: str,
    label: str,
    monthly_kwh: float,
    tariff: float,
    solar_yield: float,
    system_kwp: float,
    cost_per_kw: float,
    battery_kwh: float,
    battery_cost_per_kwh: float,
    daytime_share: float,
    days_per_year: float,
    degradation_rate: float,
    co2_factor_kg_per_kwh: float,
    lifetime_years: int,
    subsidy_inr: float,
    subsidy_pct: float,
    subsidy_applies_to_battery: bool,
    battery_dod: float,
    battery_efficiency: float,
    export_tariff_inr_per_kwh: float,
    tariff_escalation_rate: float,
    annual_om_cost_pct: float,
    battery_replacement_year: int | None,
    battery_replacement_cost_factor: float,
) -> dict[str, Any]:
    """Simulate energy, CO2, and Year 0..N cash flows for a single scenario."""
    annual_load_kwh = monthly_kwh * 12.0
    annual_daytime_load_kwh = annual_load_kwh * daytime_share
    annual_night_load_kwh = annual_load_kwh * (1.0 - daytime_share)

    pv_capex = system_kwp * cost_per_kw
    battery_capex = battery_kwh * battery_cost_per_kwh
    gross_upfront = pv_capex + battery_capex

    if system_kwp <= 0.0 and battery_kwh <= 0.0:
        applied_subsidy = 0.0
    else:
        eligible_cost = gross_upfront if subsidy_applies_to_battery else pv_capex
        applied_subsidy = min(eligible_cost, subsidy_inr + eligible_cost * subsidy_pct)
    net_upfront = max(0.0, gross_upfront - applied_subsidy)

    year1_solar_gen_kwh = system_kwp * solar_yield * days_per_year
    usable_battery_annual_cap_kwh = battery_kwh * battery_dod * days_per_year

    annual_cash_flows: list[float] = [-round(net_upfront, 2)]
    cumulative_cash_flows: list[float] = [-round(net_upfront, 2)]
    cumulative_grid_spend: list[float] = [round(net_upfront, 2)]

    total_savings = 0.0
    total_co2_kg = 0.0
    year1_savings = 0.0
    year1_bill = annual_load_kwh * tariff
    year1_co2_kg = 0.0
    year1_self_consumed_kwh = 0.0
    year1_battery_delivered_kwh = 0.0
    year1_exported_kwh = 0.0

    for year in range(1, lifetime_years + 1):
        deg_factor = (1.0 - degradation_rate) ** (year - 1)
        year_tariff = tariff * ((1.0 + tariff_escalation_rate) ** (year - 1))
        year_export_tariff = export_tariff_inr_per_kwh * ((1.0 + tariff_escalation_rate) ** (year - 1))
        year_baseline_bill = annual_load_kwh * year_tariff

        year_gen_kwh = year1_solar_gen_kwh * deg_factor
        direct_self_consumed = min(year_gen_kwh, annual_daytime_load_kwh)
        surplus_kwh = max(0.0, year_gen_kwh - direct_self_consumed)

        if battery_kwh > 0.0 and surplus_kwh > 0.0 and annual_night_load_kwh > 0.0:
            max_deliverable_from_surplus = surplus_kwh * battery_efficiency
            battery_delivered = min(
                annual_night_load_kwh,
                usable_battery_annual_cap_kwh,
                max_deliverable_from_surplus,
            )
            solar_used_for_battery = battery_delivered / battery_efficiency
        else:
            battery_delivered = 0.0
            solar_used_for_battery = 0.0

        remaining_exported = max(0.0, surplus_kwh - solar_used_for_battery)
        total_self_consumed = direct_self_consumed + battery_delivered
        grid_import_kwh = max(0.0, annual_load_kwh - total_self_consumed)

        gross_bill_savings = total_self_consumed * year_tariff + remaining_exported * year_export_tariff
        om_cost = pv_capex * annual_om_cost_pct
        replacement_cost = (
            battery_capex * battery_replacement_cost_factor
            if (battery_replacement_year is not None and year == battery_replacement_year and battery_capex > 0.0)
            else 0.0
        )
        net_year_savings = gross_bill_savings - om_cost - replacement_cost
        year_grid_bill = max(0.0, year_baseline_bill - gross_bill_savings)

        if export_tariff_inr_per_kwh > 0.0:
            displaced_grid_kwh = total_self_consumed + remaining_exported
        else:
            displaced_grid_kwh = total_self_consumed
        year_co2_kg = displaced_grid_kwh * co2_factor_kg_per_kwh

        if year == 1:
            year1_savings = net_year_savings
            year1_bill = year_grid_bill
            year1_co2_kg = year_co2_kg
            year1_self_consumed_kwh = total_self_consumed
            year1_battery_delivered_kwh = battery_delivered
            year1_exported_kwh = remaining_exported

        total_savings += net_year_savings
        total_co2_kg += year_co2_kg

        cf_rounded = round(net_year_savings, 2)
        annual_cash_flows.append(cf_rounded)
        cumulative_cash_flows.append(round(cumulative_cash_flows[-1] + net_year_savings, 2))
        cumulative_grid_spend.append(
            round(cumulative_grid_spend[-1] + year_grid_bill + om_cost + replacement_cost, 2)
        )

    net_profit = total_savings - net_upfront
    if case_key == "no_solar":
        payback_years = None
        roi_pct: float | None = 0.0
    else:
        payback_years = _compute_payback_years(cumulative_cash_flows, annual_cash_flows)
        if net_upfront > 0.0:
            roi_pct = round((net_profit / net_upfront) * 100.0, 2)
        else:
            roi_pct = None if net_profit > 0.0 else 0.0

    if case_key == "no_solar":
        formula = (
            f"No Solar: Upfront = ₹0; Annual Grid Bill = {annual_load_kwh:,.0f} kWh/yr "
            f"* ₹{tariff:.2f}/kWh = ₹{year1_bill:,.0f}/yr; Annual Savings = ₹0; "
            f"CO2 Avoided = 0 kg"
        )
    else:
        bat_part = (
            f" + {battery_kwh:.2f} kWh * ₹{battery_cost_per_kwh:,.0f}/kWh"
            if battery_kwh > 0.0
            else ""
        )
        sub_part = f" - ₹{applied_subsidy:,.0f} subsidy" if applied_subsidy > 0.0 else ""
        payback_str = f"{payback_years:.2f} yrs" if payback_years is not None else f">{lifetime_years} yrs"
        roi_str = f"{roi_pct:.1f}%" if roi_pct is not None else "N/A"
        formula = (
            f"{label}: Upfront = {system_kwp:.2f} kWp * ₹{cost_per_kw:,.0f}/kWp{bat_part}{sub_part} "
            f"= ₹{net_upfront:,.0f}; Yr-1 Solar = {year1_solar_gen_kwh:,.0f} kWh/yr "
            f"(Self-used={year1_self_consumed_kwh:,.0f} kWh/yr), Yr-1 Savings = ₹{year1_savings:,.0f}/yr; "
            f"Degradation = {degradation_rate * 100:.2f}%/yr over {lifetime_years} yrs -> "
            f"Payback = {payback_str}, {lifetime_years}-yr ROI = {roi_str}, "
            f"{lifetime_years}-yr CO2 Avoided = {total_co2_kg:,.1f} kg ({co2_factor_kg_per_kwh:.2f} kg/kWh)"
        )

    summary = {
        "label": label,
        "system_kwp": float(round(system_kwp, 2)),
        "battery_kwh": float(round(battery_kwh, 2)),
        "gross_upfront_cost_inr": float(round(gross_upfront, 2)),
        "subsidy_inr": float(round(applied_subsidy, 2)),
        "upfront_cost_inr": float(round(net_upfront, 2)),
        "annual_bill_inr": float(round(year1_bill, 2)),
        "annual_savings_inr": float(round(year1_savings, 2)),
        "average_annual_savings_inr": float(round(total_savings / lifetime_years, 2)),
        "total_25yr_savings_inr": float(round(total_savings, 2)),
        "net_25yr_profit_inr": float(round(net_profit, 2)),
        "payback_years": float(payback_years) if payback_years is not None else None,
        "roi_25yr_pct": float(roi_pct) if roi_pct is not None else None,
        "co2_avoided_kg_yr": float(round(year1_co2_kg, 2)),
        "co2_avoided_25yr_kg": float(round(total_co2_kg, 2)),
        "co2_avoided_25yr_tonnes": float(round(total_co2_kg / 1000.0, 3)),
        "self_consumed_kwh_yr": float(round(year1_self_consumed_kwh, 2)),
        "battery_delivered_kwh_yr": float(round(year1_battery_delivered_kwh, 2)),
        "exported_kwh_yr": float(round(year1_exported_kwh, 2)),
        "formula": formula,
    }

    series_data = {
        "annual_cash_flows": annual_cash_flows,
        "cumulative_cash_flows": cumulative_cash_flows,
        "cumulative_grid_spend": cumulative_grid_spend,
        "payback_years": float(payback_years) if payback_years is not None else None,
    }

    return {"summary": summary, "series": series_data}


def _run_all_cases(
    *,
    monthly_kwh: float,
    tariff: float,
    solar_yield: float,
    cost_per_kw: float,
    battery_kwh: float | None,
    battery_cost_per_kwh: float,
    system_kwp: float | None,
    roof_area_m2: float | None,
    area_per_kw_m2: float,
    daytime_share: float,
    days_per_year: float,
    degradation_rate: float,
    co2_factor_kg_per_kwh: float,
    lifetime_years: int,
    subsidy_inr: float,
    subsidy_pct: float,
    subsidy_applies_to_battery: bool,
    battery_dod: float,
    battery_efficiency: float,
    export_tariff_inr_per_kwh: float,
    tariff_escalation_rate: float,
    annual_om_cost_pct: float,
    battery_replacement_year: int | None,
    battery_replacement_cost_factor: float,
) -> dict[str, Any]:
    """Validate inputs and simulate all 3 scenarios (no solar, solar only, solar + battery)."""
    monthly_f = _require_non_negative(monthly_kwh, "monthly_kwh")
    tariff_f = _require_non_negative(tariff, "tariff")
    yield_f = _require_positive(solar_yield, "solar_yield")
    cost_kw_f = _require_non_negative(cost_per_kw, "cost_per_kw")
    bat_cost_f = _require_non_negative(battery_cost_per_kwh, "battery_cost_per_kwh")
    area_kw_f = _require_positive(area_per_kw_m2, "area_per_kw_m2")
    daytime_f = _require_fraction(daytime_share, "daytime_share")
    days_yr_f = _require_positive(days_per_year, "days_per_year")
    deg_f = _require_fraction(degradation_rate, "degradation_rate", allow_zero=True, allow_one=False)
    co2_f = _require_non_negative(co2_factor_kg_per_kwh, "co2_factor_kg_per_kwh")
    sub_inr_f = _require_non_negative(subsidy_inr, "subsidy_inr")
    sub_pct_f = _require_fraction(subsidy_pct, "subsidy_pct")
    dod_f = _require_fraction(battery_dod, "battery_dod", allow_zero=False, allow_one=True)
    eff_f = _require_fraction(battery_efficiency, "battery_efficiency", allow_zero=False, allow_one=True)
    export_f = _require_non_negative(export_tariff_inr_per_kwh, "export_tariff_inr_per_kwh")
    esc_f = _require_non_negative(tariff_escalation_rate, "tariff_escalation_rate")
    om_f = _require_non_negative(annual_om_cost_pct, "annual_om_cost_pct")
    rep_factor_f = _require_non_negative(battery_replacement_cost_factor, "battery_replacement_cost_factor")

    if not isinstance(lifetime_years, int) or isinstance(lifetime_years, bool) or lifetime_years < 1:
        raise ValueError(f"lifetime_years must be an integer >= 1, got {lifetime_years!r}")
    if battery_replacement_year is not None:
        if (
            not isinstance(battery_replacement_year, int)
            or isinstance(battery_replacement_year, bool)
            or battery_replacement_year < 1
        ):
            raise ValueError(
                f"battery_replacement_year must be an integer >= 1 or None, got {battery_replacement_year!r}"
            )

    resolved_kwp, resolved_bat_kwh, battery_auto_sized = _resolve_system_and_battery(
        monthly_kwh=monthly_f,
        solar_yield=yield_f,
        days_per_year=days_yr_f,
        daytime_share=daytime_f,
        system_kwp=system_kwp,
        roof_area_m2=roof_area_m2,
        area_per_kw_m2=area_kw_f,
        battery_kwh=battery_kwh,
        battery_dod=dod_f,
    )

    shared_kwargs = {
        "monthly_kwh": monthly_f,
        "tariff": tariff_f,
        "solar_yield": yield_f,
        "cost_per_kw": cost_kw_f,
        "battery_cost_per_kwh": bat_cost_f,
        "daytime_share": daytime_f,
        "days_per_year": days_yr_f,
        "degradation_rate": deg_f,
        "co2_factor_kg_per_kwh": co2_f,
        "lifetime_years": lifetime_years,
        "subsidy_inr": sub_inr_f,
        "subsidy_pct": sub_pct_f,
        "subsidy_applies_to_battery": bool(subsidy_applies_to_battery),
        "battery_dod": dod_f,
        "battery_efficiency": eff_f,
        "export_tariff_inr_per_kwh": export_f,
        "tariff_escalation_rate": esc_f,
        "annual_om_cost_pct": om_f,
        "battery_replacement_year": battery_replacement_year,
        "battery_replacement_cost_factor": rep_factor_f,
    }

    no_solar = _simulate_case(
        case_key="no_solar",
        label="No Solar (Grid Only)",
        system_kwp=0.0,
        battery_kwh=0.0,
        **shared_kwargs,
    )
    solar_only = _simulate_case(
        case_key="solar_only",
        label="Solar Only",
        system_kwp=resolved_kwp,
        battery_kwh=0.0,
        **shared_kwargs,
    )
    solar_plus_battery = _simulate_case(
        case_key="solar_plus_battery",
        label="Solar + Battery",
        system_kwp=resolved_kwp,
        battery_kwh=resolved_bat_kwh,
        **shared_kwargs,
    )

    inputs_echo: dict[str, Any] = {
        "monthly_kwh": float(monthly_f),
        "tariff": float(tariff_f),
        "solar_yield": float(yield_f),
        "cost_per_kw": float(cost_kw_f),
        "battery_kwh": float(resolved_bat_kwh),
        "battery_cost_per_kwh": float(bat_cost_f),
        "system_kwp": float(resolved_kwp),
        "roof_area_m2": float(roof_area_m2) if roof_area_m2 is not None else None,
        "area_per_kw_m2": float(area_kw_f),
        "daytime_share": float(daytime_f),
        "days_per_year": float(days_yr_f),
        "degradation_rate": float(deg_f),
        "co2_factor_kg_per_kwh": float(co2_f),
        "lifetime_years": lifetime_years,
        "subsidy_inr": float(sub_inr_f),
        "subsidy_pct": float(sub_pct_f),
        "subsidy_applies_to_battery": bool(subsidy_applies_to_battery),
        "battery_dod": float(dod_f),
        "battery_efficiency": float(eff_f),
        "export_tariff_inr_per_kwh": float(export_f),
        "tariff_escalation_rate": float(esc_f),
        "annual_om_cost_pct": float(om_f),
        "battery_replacement_year": battery_replacement_year,
        "battery_replacement_cost_factor": float(rep_factor_f),
        "battery_auto_sized": bool(battery_auto_sized),
    }

    return {
        "inputs": inputs_echo,
        "system_kwp": float(resolved_kwp),
        "battery_kwh": float(round(resolved_bat_kwh, 2)),
        "no_solar": no_solar,
        "solar_only": solar_only,
        "solar_plus_battery": solar_plus_battery,
    }


# ---------------------------------------------------------------------------
# Public evaluation & charting functions
# ---------------------------------------------------------------------------
def evaluate_solar(
    monthly_kwh: float,
    tariff: float = DEFAULT_TARIFF_INR_PER_KWH,
    solar_yield: float = DEFAULT_FALLBACK_YIELD_KWH_PER_KWP_DAY,
    cost_per_kw: float = DEFAULT_SOLAR_COST_PER_KW_INR,
    battery_kwh: float | None = None,
    battery_cost_per_kwh: float = DEFAULT_BATTERY_COST_PER_KWH_INR,
    *,
    system_kwp: float | None = None,
    roof_area_m2: float | None = None,
    area_per_kw_m2: float = DEFAULT_AREA_PER_KW_M2,
    daytime_share: float = DEFAULT_DAYTIME_SHARE,
    days_per_year: float = DEFAULT_DAYS_PER_YEAR,
    degradation_rate: float = DEFAULT_DEGRADATION_RATE,
    co2_factor_kg_per_kwh: float = DEFAULT_CO2_KG_PER_KWH,
    lifetime_years: int = DEFAULT_LIFETIME_YEARS,
    subsidy_inr: float = 0.0,
    subsidy_pct: float = 0.0,
    subsidy_applies_to_battery: bool = False,
    battery_dod: float = DEFAULT_BATTERY_DOD,
    battery_efficiency: float = DEFAULT_BATTERY_EFFICIENCY,
    export_tariff_inr_per_kwh: float = 0.0,
    tariff_escalation_rate: float = 0.0,
    annual_om_cost_pct: float = 0.0,
    battery_replacement_year: int | None = None,
    battery_replacement_cost_factor: float = 1.0,
) -> dict[str, Any]:
    """Compare 3 rooftop options: no solar, solar only, and solar + battery.

    Note: ``solar_yield`` corresponds to specific daily yield (kWh/kWp/day),
    named ``solar_yield`` because ``yield`` is a reserved Python keyword.
    """
    sim = _run_all_cases(
        monthly_kwh=monthly_kwh,
        tariff=tariff,
        solar_yield=solar_yield,
        cost_per_kw=cost_per_kw,
        battery_kwh=battery_kwh,
        battery_cost_per_kwh=battery_cost_per_kwh,
        system_kwp=system_kwp,
        roof_area_m2=roof_area_m2,
        area_per_kw_m2=area_per_kw_m2,
        daytime_share=daytime_share,
        days_per_year=days_per_year,
        degradation_rate=degradation_rate,
        co2_factor_kg_per_kwh=co2_factor_kg_per_kwh,
        lifetime_years=lifetime_years,
        subsidy_inr=subsidy_inr,
        subsidy_pct=subsidy_pct,
        subsidy_applies_to_battery=subsidy_applies_to_battery,
        battery_dod=battery_dod,
        battery_efficiency=battery_efficiency,
        export_tariff_inr_per_kwh=export_tariff_inr_per_kwh,
        tariff_escalation_rate=tariff_escalation_rate,
        annual_om_cost_pct=annual_om_cost_pct,
        battery_replacement_year=battery_replacement_year,
        battery_replacement_cost_factor=battery_replacement_cost_factor,
    )

    cases = {
        "no_solar": sim["no_solar"]["summary"],
        "solar_only": sim["solar_only"]["summary"],
        "solar_plus_battery": sim["solar_plus_battery"]["summary"],
    }

    # Prefer the option with highest 25-yr net profit; tie-break conservatively.
    ordered_keys = ["no_solar", "solar_only", "solar_plus_battery"]
    recommended_case = max(
        ordered_keys,
        key=lambda k: (float(cases[k]["net_25yr_profit_inr"]), -float(cases[k]["upfront_cost_inr"])),
    )

    so = cases["solar_only"]
    sb = cases["solar_plus_battery"]
    so_pb = f"{so['payback_years']:.2f} yrs" if so["payback_years"] is not None else f">{lifetime_years} yrs"
    sb_pb = f"{sb['payback_years']:.2f} yrs" if sb["payback_years"] is not None else f">{lifetime_years} yrs"
    so_roi = f"{so['roi_25yr_pct']:.1f}%" if so["roi_25yr_pct"] is not None else "N/A"
    sb_roi = f"{sb['roi_25yr_pct']:.1f}%" if sb["roi_25yr_pct"] is not None else "N/A"

    formula = (
        f"Annual Load = {monthly_kwh:.1f} kWh/mo * 12 = {monthly_kwh * 12.0:,.0f} kWh/yr @ ₹{tariff:.2f}/kWh; "
        f"PV = {sim['system_kwp']:.2f} kWp * {solar_yield:.2f} kWh/kWp/d * {days_per_year:.0f} d "
        f"(degradation {degradation_rate * 100:.2f}%/yr, CO2 {co2_factor_kg_per_kwh:.2f} kg/kWh); "
        f"Solar Only: Upfront ₹{so['upfront_cost_inr']:,.0f}, Save ₹{so['annual_savings_inr']:,.0f}/yr, "
        f"Payback {so_pb}, {lifetime_years}-yr ROI {so_roi}; "
        f"Solar + {sim['battery_kwh']:.2f} kWh Battery: Upfront ₹{sb['upfront_cost_inr']:,.0f}, "
        f"Save ₹{sb['annual_savings_inr']:,.0f}/yr, Payback {sb_pb}, "
        f"{lifetime_years}-yr ROI {sb_roi}"
    )

    return {
        "inputs": sim["inputs"],
        "system_kwp": sim["system_kwp"],
        "battery_kwh": sim["battery_kwh"],
        "cases": cases,
        "recommended_case": recommended_case,
        "formula": formula,
    }


def payback_curve(
    monthly_kwh: float | None = None,
    tariff: float = DEFAULT_TARIFF_INR_PER_KWH,
    solar_yield: float = DEFAULT_FALLBACK_YIELD_KWH_PER_KWP_DAY,
    cost_per_kw: float = DEFAULT_SOLAR_COST_PER_KW_INR,
    battery_kwh: float | None = None,
    battery_cost_per_kwh: float = DEFAULT_BATTERY_COST_PER_KWH_INR,
    *,
    evaluation: dict[str, Any] | None = None,
    years: int | None = None,
    system_kwp: float | None = None,
    roof_area_m2: float | None = None,
    area_per_kw_m2: float = DEFAULT_AREA_PER_KW_M2,
    daytime_share: float = DEFAULT_DAYTIME_SHARE,
    days_per_year: float = DEFAULT_DAYS_PER_YEAR,
    degradation_rate: float = DEFAULT_DEGRADATION_RATE,
    co2_factor_kg_per_kwh: float = DEFAULT_CO2_KG_PER_KWH,
    subsidy_inr: float = 0.0,
    subsidy_pct: float = 0.0,
    subsidy_applies_to_battery: bool = False,
    battery_dod: float = DEFAULT_BATTERY_DOD,
    battery_efficiency: float = DEFAULT_BATTERY_EFFICIENCY,
    export_tariff_inr_per_kwh: float = 0.0,
    tariff_escalation_rate: float = 0.0,
    annual_om_cost_pct: float = 0.0,
    battery_replacement_year: int | None = None,
    battery_replacement_cost_factor: float = 1.0,
) -> dict[str, Any]:
    """Compute Year 0..N cumulative cash flows across all 3 scenarios for charting.

    Callers may pass either ``monthly_kwh`` (with optional overrides) or a prior
    ``evaluation`` dict returned by :func:`evaluate_solar`.
    """
    if evaluation is not None:
        if not isinstance(evaluation, dict) or not isinstance(evaluation.get("inputs"), dict):
            raise ValueError("evaluation must be a dict returned by evaluate_solar()")
        inp = evaluation["inputs"]
        eff_monthly = float(inp["monthly_kwh"]) if monthly_kwh is None else monthly_kwh
        eff_tariff = float(inp["tariff"])
        eff_yield = float(inp["solar_yield"])
        eff_cost_kw = float(inp["cost_per_kw"])
        eff_bat_kwh = float(inp["battery_kwh"]) if battery_kwh is None else battery_kwh
        eff_bat_cost = float(inp["battery_cost_per_kwh"])
        eff_kwp = float(inp["system_kwp"]) if system_kwp is None else system_kwp
        eff_roof = inp.get("roof_area_m2") if roof_area_m2 is None else roof_area_m2
        eff_area_kw = float(inp["area_per_kw_m2"])
        eff_daytime = float(inp["daytime_share"])
        eff_days_yr = float(inp["days_per_year"])
        eff_deg = float(inp["degradation_rate"])
        eff_co2 = float(inp["co2_factor_kg_per_kwh"])
        eff_years = int(inp["lifetime_years"]) if years is None else years
        eff_sub_inr = float(inp["subsidy_inr"])
        eff_sub_pct = float(inp["subsidy_pct"])
        eff_sub_bat = bool(inp["subsidy_applies_to_battery"])
        eff_dod = float(inp["battery_dod"])
        eff_eff = float(inp["battery_efficiency"])
        eff_export = float(inp["export_tariff_inr_per_kwh"])
        eff_esc = float(inp["tariff_escalation_rate"])
        eff_om = float(inp["annual_om_cost_pct"])
        eff_rep_yr = inp.get("battery_replacement_year")
        eff_rep_fac = float(inp["battery_replacement_cost_factor"])
    else:
        if monthly_kwh is None:
            raise ValueError("Provide either monthly_kwh or evaluation")
        eff_monthly = monthly_kwh
        eff_tariff = tariff
        eff_yield = solar_yield
        eff_cost_kw = cost_per_kw
        eff_bat_kwh = battery_kwh
        eff_bat_cost = battery_cost_per_kwh
        eff_kwp = system_kwp
        eff_roof = roof_area_m2
        eff_area_kw = area_per_kw_m2
        eff_daytime = daytime_share
        eff_days_yr = days_per_year
        eff_deg = degradation_rate
        eff_co2 = co2_factor_kg_per_kwh
        eff_years = DEFAULT_LIFETIME_YEARS if years is None else years
        eff_sub_inr = subsidy_inr
        eff_sub_pct = subsidy_pct
        eff_sub_bat = subsidy_applies_to_battery
        eff_dod = battery_dod
        eff_eff = battery_efficiency
        eff_export = export_tariff_inr_per_kwh
        eff_esc = tariff_escalation_rate
        eff_om = annual_om_cost_pct
        eff_rep_yr = battery_replacement_year
        eff_rep_fac = battery_replacement_cost_factor

    sim = _run_all_cases(
        monthly_kwh=eff_monthly,
        tariff=eff_tariff,
        solar_yield=eff_yield,
        cost_per_kw=eff_cost_kw,
        battery_kwh=eff_bat_kwh,
        battery_cost_per_kwh=eff_bat_cost,
        system_kwp=eff_kwp,
        roof_area_m2=eff_roof,
        area_per_kw_m2=eff_area_kw,
        daytime_share=eff_daytime,
        days_per_year=eff_days_yr,
        degradation_rate=eff_deg,
        co2_factor_kg_per_kwh=eff_co2,
        lifetime_years=eff_years,
        subsidy_inr=eff_sub_inr,
        subsidy_pct=eff_sub_pct,
        subsidy_applies_to_battery=eff_sub_bat,
        battery_dod=eff_dod,
        battery_efficiency=eff_eff,
        export_tariff_inr_per_kwh=eff_export,
        tariff_escalation_rate=eff_esc,
        annual_om_cost_pct=eff_om,
        battery_replacement_year=eff_rep_yr,
        battery_replacement_cost_factor=eff_rep_fac,
    )

    year_axis = list(range(0, eff_years + 1))
    case_keys = ("no_solar", "solar_only", "solar_plus_battery")

    series = {k: list(sim[k]["series"]["cumulative_cash_flows"]) for k in case_keys}
    annual_cash_flows = {k: list(sim[k]["series"]["annual_cash_flows"]) for k in case_keys}
    cumulative_grid_spend = {k: list(sim[k]["series"]["cumulative_grid_spend"]) for k in case_keys}
    break_even_years = {k: sim[k]["series"]["payback_years"] for k in case_keys}

    rows = [
        {
            "year": yr,
            "no_solar": series["no_solar"][yr],
            "solar_only": series["solar_only"][yr],
            "solar_plus_battery": series["solar_plus_battery"][yr],
        }
        for yr in year_axis
    ]

    so_y0 = series["solar_only"][0]
    so_yn = series["solar_only"][-1]
    sb_y0 = series["solar_plus_battery"][0]
    sb_yn = series["solar_plus_battery"][-1]
    formula = (
        f"Cumulative Cash Flow(t) = -Net Upfront + sum_{{y=1..t}} Net Savings(y) "
        f"[with {eff_deg * 100:.2f}%/yr PV degradation, {eff_esc * 100:.1f}%/yr tariff escalation]; "
        f"Solar Only: Yr 0 = ₹{so_y0:,.0f} -> Yr {eff_years} = ₹{so_yn:,.0f}; "
        f"Solar + Battery: Yr 0 = ₹{sb_y0:,.0f} -> Yr {eff_years} = ₹{sb_yn:,.0f}"
    )

    return {
        "years": year_axis,
        "series": series,
        "annual_cash_flows": annual_cash_flows,
        "cumulative_grid_spend": cumulative_grid_spend,
        "break_even_years": break_even_years,
        "rows": rows,
        "formula": formula,
    }
