"""Plain-language shopkeeper advice generator for WattWise.

Design principle ("No black-box AI"):
All kWh, INR (₹), waste, schedule, and solar payback calculations are computed
deterministically by WattWise's Python engines. This module ONLY translates
already-computed numbers in `results_dict` into plain-language advice for an
Indian small shopkeeper using the Google Gen AI SDK (`google-genai`), and
falls back automatically to a deterministic template when no API key is set or
the API call fails.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping, Sequence
from typing import Any

DEFAULT_GEMINI_MODEL = "gemini-3.8-flash"
FALLBACK_GEMINI_MODELS = ("gemini-3.8-flash", "gemini-4-hydrogen", "gemini-3.1-pro-preview")

_PLACEHOLDER_KEYS = {
    "",
    "your_api_key_here",
    "your-gemini-api-key",
    "changeme",
    "none",
    "null",
}

STRICT_SYSTEM_INSTRUCTION = (
    "You are WattWise, a practical energy advisor helping an Indian small shopkeeper "
    "understand their electricity audit results. "
    "CRITICAL ACCURACY RULES:\n"
    "1. Use ONLY the exact numbers, rupee (₹) figures, kWh values, hours, percentages, "
    "appliance names, and payback periods explicitly present in the provided JSON.\n"
    "2. NEVER invent, estimate, guess, extrapolate, or calculate new numbers that are "
    "not already in the JSON. Do not assume tariff rates, equipment prices, or totals.\n"
    "3. If a metric or section is missing or null in the JSON, omit it or state that it "
    "was not calculated—never fill in defaults.\n"
    "4. Write in short, clear, encouraging plain English (no technical jargon). Lead with "
    "the biggest monthly ₹ savings and payback when present."
)


def _load_dotenv_if_available() -> None:
    """Load .env if python-dotenv is installed; silently ignore otherwise."""
    try:
        from dotenv import load_dotenv

        load_dotenv()
    except Exception:
        pass


def _resolve_api_key(api_key: str | None = None) -> str | None:
    """Resolve Gemini API key from parameter, env vars, or Streamlit secrets."""
    _load_dotenv_if_available()

    candidates: list[Any] = [
        api_key,
        os.getenv("GEMINI_API_KEY"),
        os.getenv("GOOGLE_API_KEY"),
    ]

    try:
        import streamlit as st  # type: ignore

        if hasattr(st, "secrets"):
            candidates.append(st.secrets.get("GEMINI_API_KEY"))
            candidates.append(st.secrets.get("GOOGLE_API_KEY"))
    except Exception:
        pass

    for candidate in candidates:
        if isinstance(candidate, str):
            cleaned = candidate.strip()
            if cleaned and cleaned.lower() not in _PLACEHOLDER_KEYS:
                return cleaned
    return None


def build_prompt(results_dict: Mapping[str, Any]) -> str:
    """Build a strict, grounded prompt forbidding invented numbers."""
    serialized = json.dumps(
        dict(results_dict),
        indent=2,
        ensure_ascii=False,
        default=str,
    )
    return (
        f"{STRICT_SYSTEM_INSTRUCTION}\n\n"
        "Turn the COMPUTED_RESULTS JSON below into a brief, plain-language summary for "
        "the shopkeeper with:\n"
        "- A 2-sentence headline leading with monthly ₹ bill/savings and payback (only if present).\n"
        "- Where electricity is going (top appliances/categories present in the JSON).\n"
        "- Prioritized 'Do X, save ₹Y/month' action list using exact numbers from the JSON.\n"
        "- Schedule or solar + battery takeaway (only if present in the JSON).\n\n"
        "Remember: DO NOT invent or add any numbers not found verbatim in COMPUTED_RESULTS.\n\n"
        f"COMPUTED_RESULTS:\n```json\n{serialized}\n```"
    )


def _pick(mapping: Mapping[str, Any], *keys: str) -> Any:
    """Return the first non-None value matching any candidate key."""
    for key in keys:
        if key in mapping and mapping[key] is not None:
            return mapping[key]
    return None


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _fmt_num(value: Any) -> str:
    """Format a numeric value cleanly without inventing new precision."""
    if not _is_number(value):
        return str(value)
    num = float(value)
    if num.is_integer():
        return f"{int(num):,}"
    return f"{num:,.2f}".rstrip("0").rstrip(".")


def _fmt_inr(value: Any) -> str:
    if not _is_number(value):
        return str(value)
    return f"₹{_fmt_num(value)}"


def _format_actions(actions: Any) -> list[str]:
    if not isinstance(actions, Sequence) or isinstance(actions, (str, bytes)):
        return []

    lines: list[str] = []
    for idx, item in enumerate(actions, start=1):
        if isinstance(item, str):
            text = item.strip()
            if text:
                lines.append(f"{idx}. {text}")
            continue

        if not isinstance(item, Mapping):
            continue

        title = _pick(item, "title", "action", "recommendation", "step", "name")
        savings_inr = _pick(
            item,
            "savings_inr_per_month",
            "monthly_savings_inr",
            "monthly_savings_rs",
            "save_inr_per_month",
            "savings_inr",
            "rupees_per_month",
        )
        savings_kwh = _pick(
            item,
            "savings_kwh_per_month",
            "monthly_savings_kwh",
            "savings_kwh",
            "kwh_wasted",
        )
        payback_months = _pick(item, "payback_months", "payback_period_months")
        payback_years = _pick(item, "payback_years")
        cost_inr = _pick(item, "cost_inr", "capex_inr", "upfront_cost_inr", "upfront_cost_rs")
        formula = _pick(item, "formula", "reason", "explanation")

        parts: list[str] = [str(title) if title else f"Action {idx}"]
        metric_bits: list[str] = []
        if _is_number(savings_inr):
            metric_bits.append(f"save {_fmt_inr(savings_inr)}/month")
        if _is_number(savings_kwh):
            metric_bits.append(f"{_fmt_num(savings_kwh)} kWh/month")
        if _is_number(cost_inr):
            metric_bits.append(f"est. cost {_fmt_inr(cost_inr)}")
        if _is_number(payback_months):
            metric_bits.append(f"payback {_fmt_num(payback_months)} months")
        elif _is_number(payback_years):
            metric_bits.append(f"payback {_fmt_num(payback_years)} years")

        if metric_bits:
            parts.append(f"({', '.join(metric_bits)})")
        if formula:
            parts.append(f"— {formula}")

        lines.append(f"{idx}. {' '.join(parts)}")
    return lines


def _format_top_appliances(appliances: Any) -> list[str]:
    if not isinstance(appliances, Sequence) or isinstance(appliances, (str, bytes)):
        return []

    lines: list[str] = []
    for item in appliances[:5]:
        if isinstance(item, str):
            if item.strip():
                lines.append(f"- {item.strip()}")
            continue
        if not isinstance(item, Mapping):
            continue

        name = _pick(item, "name", "appliance", "label")
        if not name:
            continue
        kwh = _pick(item, "monthly_kwh", "kwh_per_month", "kwh", "estimated_kwh")
        cost = _pick(item, "monthly_cost_inr", "cost_inr", "bill_share_inr")
        share = _pick(item, "share_pct", "percent_share", "pct")

        details: list[str] = []
        if _is_number(kwh):
            details.append(f"{_fmt_num(kwh)} kWh/month")
        if _is_number(cost):
            details.append(f"{_fmt_inr(cost)}/month")
        if _is_number(share):
            details.append(f"{_fmt_num(share)}% of usage")

        if details:
            lines.append(f"- **{name}**: {', '.join(details)}")
        else:
            lines.append(f"- **{name}**")
    return lines


def template_explain(results_dict: Mapping[str, Any]) -> str:
    """Generate a deterministic, plain-language shopkeeper summary with zero invented numbers."""
    if not isinstance(results_dict, Mapping):
        raise TypeError("results_dict must be a mapping (dict).")

    if not results_dict:
        return (
            "No audit results are available yet. Enter your monthly electricity bill, "
            "tariff, and appliance list to see where power is going and how much you can save."
        )

    shop_name = _pick(results_dict, "shop_name", "shop_type", "business_name")
    state = _pick(results_dict, "state", "state_name")
    tariff_label = _pick(results_dict, "tariff_label", "tariff_name", "tariff_type")

    monthly_bill = _pick(
        results_dict,
        "monthly_bill_inr",
        "current_bill_inr",
        "estimated_monthly_bill_inr",
        "total_monthly_cost_inr",
        "bill_inr",
    )
    monthly_kwh = _pick(
        results_dict,
        "monthly_kwh",
        "estimated_monthly_kwh",
        "total_kwh",
        "total_monthly_kwh",
    )
    effective_rate = _pick(
        results_dict, "effective_rate_inr", "tariff_rate_inr", "rate_inr_per_kwh"
    )
    waste_kwh = _pick(
        results_dict,
        "waste_kwh",
        "after_hours_waste_kwh",
        "avoidable_waste_kwh",
        "monthly_waste_kwh",
    )
    waste_cost = _pick(
        results_dict,
        "waste_cost_inr",
        "after_hours_waste_inr",
        "avoidable_waste_inr",
        "monthly_waste_inr",
    )
    peak_kwh = _pick(results_dict, "peak_kwh", "monthly_peak_kwh")
    peak_cost = _pick(results_dict, "peak_cost_inr", "monthly_peak_cost_inr")
    total_savings_inr = _pick(
        results_dict,
        "total_savings_inr_per_month",
        "total_monthly_savings_inr",
        "potential_savings_inr",
    )
    total_savings_kwh = _pick(
        results_dict,
        "total_savings_kwh_per_month",
        "total_monthly_savings_kwh",
        "potential_savings_kwh",
    )

    sections: list[str] = []

    # 1. Headline
    header_parts: list[str] = []
    if shop_name:
        header_parts.append(f"### Shop Energy Summary — {shop_name}")
    else:
        header_parts.append("### Shop Energy Summary")

    context_bits: list[str] = []
    if state:
        context_bits.append(f"State: {state}")
    if tariff_label:
        context_bits.append(f"Tariff: {tariff_label}")
    if context_bits:
        header_parts.append(" | ".join(context_bits))

    overview_bits: list[str] = []
    if _is_number(monthly_bill):
        overview_bits.append(f"monthly bill of **{_fmt_inr(monthly_bill)}**")
    if _is_number(monthly_kwh):
        overview_bits.append(f"estimated usage of **{_fmt_num(monthly_kwh)} kWh/month**")
    if _is_number(effective_rate):
        overview_bits.append(f"effective rate of **{_fmt_inr(effective_rate)}/kWh**")

    if overview_bits:
        header_parts.append(f"Your shop has an {', '.join(overview_bits)}.")

    if _is_number(total_savings_inr):
        savings_line = f"By following the recommended steps below, you can cut your bill by **{_fmt_inr(total_savings_inr)}/month**"
        if _is_number(total_savings_kwh):
            savings_line += f" ({_fmt_num(total_savings_kwh)} kWh/month)"
        savings_line += "."
        header_parts.append(savings_line)

    sections.append("\n".join(header_parts))

    # 2. Waste & Peak Highlights
    waste_lines: list[str] = []
    if _is_number(waste_cost) or _is_number(waste_kwh):
        bits = []
        if _is_number(waste_cost):
            bits.append(f"**{_fmt_inr(waste_cost)}/month**")
        if _is_number(waste_kwh):
            bits.append(f"**{_fmt_num(waste_kwh)} kWh/month**")
        waste_lines.append(f"- **Detected after-hours / avoidable waste**: {' / '.join(bits)}")

    if _is_number(peak_cost) or _is_number(peak_kwh):
        bits = []
        if _is_number(peak_cost):
            bits.append(f"**{_fmt_inr(peak_cost)}/month**")
        if _is_number(peak_kwh):
            bits.append(f"**{_fmt_num(peak_kwh)} kWh/month**")
        waste_lines.append(f"- **Peak-hour load**: {' / '.join(bits)}")

    if waste_lines:
        sections.append("**Where money is slipping away:**\n" + "\n".join(waste_lines))

    # 3. Top Appliances
    top_appliances = _pick(
        results_dict, "top_appliances", "appliance_breakdown", "appliances"
    )
    app_lines = _format_top_appliances(top_appliances)
    if app_lines:
        sections.append("**Biggest electricity users:**\n" + "\n".join(app_lines))

    # 4. Prioritized Actions
    actions = _pick(results_dict, "actions", "prioritized_actions", "recommendations")
    action_lines = _format_actions(actions)
    if action_lines:
        sections.append("**Priority steps to lower your bill:**\n" + "\n".join(action_lines))

    # 5. Schedule Comparison
    schedule = _pick(results_dict, "schedule_comparison", "schedules")
    if isinstance(schedule, Mapping) and schedule:
        sched_bits: list[str] = []
        current_cost = _pick(schedule, "current_cost_inr", "baseline_cost_inr")
        optimized_cost = _pick(schedule, "optimized_cost_inr", "shifted_cost_inr")
        sched_savings = _pick(schedule, "monthly_savings_inr", "savings_inr")
        sched_note = _pick(schedule, "summary", "note", "recommendation")
        if _is_number(current_cost) and _is_number(optimized_cost):
            sched_bits.append(
                f"Adjusting operating schedules changes energy cost from "
                f"**{_fmt_inr(current_cost)}/month** to **{_fmt_inr(optimized_cost)}/month**"
            )
        if _is_number(sched_savings):
            sched_bits.append(f"saving **{_fmt_inr(sched_savings)}/month**")
        if sched_note:
            sched_bits.append(str(sched_note))
        if sched_bits:
            sections.append("**Operating schedule impact:**\n- " + "; ".join(sched_bits))

    # 6. Solar + Battery
    solar = _pick(results_dict, "solar", "solar_summary", "solar_battery")
    if isinstance(solar, Mapping) and solar:
        solar_bits: list[str] = []
        kw = _pick(solar, "system_kw", "system_kwp", "recommended_kw", "recommended_kwp", "solar_kw")
        batt = _pick(solar, "battery_kwh", "storage_kwh")
        gen_kwh = _pick(
            solar,
            "monthly_generation_kwh",
            "estimated_monthly_generation_kwh",
            "generation_kwh",
        )
        sol_save = _pick(solar, "monthly_savings_inr", "savings_inr")
        sol_annual_save = _pick(solar, "annual_savings_inr")
        capex = _pick(
            solar,
            "net_cost_inr",
            "upfront_cost_inr",
            "capex_inr",
            "estimated_cost_inr",
        )
        payback_yrs = _pick(solar, "payback_years", "simple_payback_years")

        if _is_number(kw):
            sys_desc = f"**{_fmt_num(kw)} kW** rooftop solar"
            if _is_number(batt):
                sys_desc += f" + **{_fmt_num(batt)} kWh** battery"
            solar_bits.append(f"- Recommended setup: {sys_desc}")
        if _is_number(gen_kwh):
            solar_bits.append(f"- Estimated solar output: **{_fmt_num(gen_kwh)} kWh/month**")
        if _is_number(sol_save):
            solar_bits.append(f"- Estimated bill reduction: **{_fmt_inr(sol_save)}/month**")
        elif _is_number(sol_annual_save):
            solar_bits.append(f"- Estimated annual savings: **{_fmt_inr(sol_annual_save)}/year**")
        if _is_number(capex):
            solar_bits.append(f"- Estimated system cost: **{_fmt_inr(capex)}**")
        if _is_number(payback_yrs):
            solar_bits.append(f"- Simple payback: **{_fmt_num(payback_yrs)} years**")

        if solar_bits:
            sections.append("**Solar + Battery option:**\n" + "\n".join(solar_bits))

    if len(sections) == 1 and not overview_bits and not _is_number(total_savings_inr):
        # Fallback if a caller passed custom keys not matching standard aliases
        custom_lines = [
            f"- **{k}**: {_fmt_num(v) if _is_number(v) else v}"
            for k, v in results_dict.items()
            if not isinstance(v, (Mapping, list, tuple))
        ]
        if custom_lines:
            sections.append("\n".join(custom_lines))

    return "\n\n".join(sections)


def _resolve_candidate_models(model_name: str | None = None) -> list[str]:
    """Build ordered list of Gemini models from argument, env vars, and defaults."""
    _load_dotenv_if_available()
    env_fallbacks_raw = os.getenv("GEMINI_FALLBACK_MODELS", "").strip()
    env_fallbacks = [m.strip() for m in env_fallbacks_raw.split(",") if m.strip()] if env_fallbacks_raw else []
    chosen_model = (model_name or os.getenv("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL).strip()
    ordered: list[str] = []
    for candidate in [chosen_model, *env_fallbacks, *FALLBACK_GEMINI_MODELS]:
        if candidate and candidate not in ordered:
            ordered.append(candidate)
    return ordered


def list_available_gemini_models(api_key: str | None = None) -> list[str]:
    """Query Google Gen AI SDK for available models (returns [] if unavailable)."""
    resolved_key = _resolve_api_key(api_key)
    if not resolved_key:
        return []
    try:
        from google import genai  # type: ignore

        client = genai.Client(api_key=resolved_key)
        names: list[str] = []
        for m in client.models.list():
            name = getattr(m, "name", "")
            if name:
                names.append(name.removeprefix("models/"))
        return names
    except Exception:
        return []


def explain_with_metadata(
    results_dict: Mapping[str, Any],
    api_key: str | None = None,
    model_name: str | None = None,
) -> dict[str, Any]:
    """Generate shopkeeper advice via Google Gen AI SDK, falling back cleanly to templates.

    Returns:
        dict with keys:
          - `text` (str): Plain-language shopkeeper explanation.
          - `source` (str): `"gemini"` or `"template"`.
          - `model` (str | None): Gemini model used if `source == "gemini"`.
          - `fallback_reason` (str | None): Reason template fallback was used, if any.
    """
    if not isinstance(results_dict, Mapping):
        raise TypeError("results_dict must be a mapping (dict).")

    if not results_dict:
        return {
            "text": template_explain(results_dict),
            "source": "template",
            "model": None,
            "fallback_reason": "empty_results",
        }

    resolved_key = _resolve_api_key(api_key)
    if not resolved_key:
        return {
            "text": template_explain(results_dict),
            "source": "template",
            "model": None,
            "fallback_reason": "missing_api_key",
        }

    try:
        from google import genai  # type: ignore
        from google.genai import types  # type: ignore
    except ImportError:
        return {
            "text": template_explain(results_dict),
            "source": "template",
            "model": None,
            "fallback_reason": "google_genai_not_installed",
        }

    prompt = build_prompt(results_dict)
    candidate_models = _resolve_candidate_models(model_name)

    last_error: Exception | None = None
    try:
        client = genai.Client(api_key=resolved_key)
    except Exception as exc:
        return {
            "text": template_explain(results_dict),
            "source": "template",
            "model": None,
            "fallback_reason": f"gemini_config_error: {exc}",
        }

    config = types.GenerateContentConfig(temperature=0.2, max_output_tokens=700)
    for candidate in candidate_models:
        try:
            response = client.models.generate_content(
                model=candidate,
                contents=prompt,
                config=config,
            )
            text = getattr(response, "text", None)
            if isinstance(text, str) and text.strip():
                return {
                    "text": text.strip(),
                    "source": "gemini",
                    "model": candidate,
                    "fallback_reason": None,
                }
        except Exception as exc:
            last_error = exc
            continue

    reason = (
        f"gemini_api_error: {last_error}"
        if last_error is not None
        else "empty_gemini_response"
    )
    return {
        "text": template_explain(results_dict),
        "source": "template",
        "model": None,
        "fallback_reason": reason,
    }


def explain(
    results_dict: Mapping[str, Any],
    api_key: str | None = None,
    model_name: str | None = None,
) -> str:
    """Turn computed WattWise audit numbers into plain-language shopkeeper advice.

    Uses the Google Gen AI SDK (`google-genai`) when an API key is present
    and strictly forbids inventing numbers. Automatically falls back to a
    deterministic template-based explanation if no API key is configured or if
    the API request fails.
    """
    return explain_with_metadata(
        results_dict=results_dict,
        api_key=api_key,
        model_name=model_name,
    )["text"]
