"""Plotly visualization components for the WattWise Streamlit app.

All charts are designed for mobile-first readability (compact margins, horizontal
bottom/top legends, disabled accidental touch-pan/zoom, Indian Rupee formatting)
and handle empty or partial inputs gracefully.
"""

from __future__ import annotations

import html
from typing import Any, Iterable

import pandas as pd
import plotly.graph_objects as go

# Brand palette: Jet Black (#09090B), Cerulean Blue (#0EA5E9 / #007BA7), Neon Rose (#FF2E93)
PALETTE = {
    "teal": "#0EA5E9",         # Cerulean Blue primary
    "teal_light": "#38BDF8",   # Light Cerulean
    "amber": "#F43F5E",        # Rose-Amber warning
    "amber_light": "#FB7185",
    "coral": "#FF2E93",        # Neon Rose accent / high severity
    "coral_soft": "#FF2E93",
    "navy": "#09090B",         # Jet Black
    "slate": "#64748B",
    "sky": "#007BA7",          # Deep Cerulean Blue
    "purple": "#A855F7",
    "muted": "#94A3B8",
}

CATEGORY_COLORS = [
    PALETTE["teal"],
    PALETTE["coral"],
    PALETTE["sky"],
    PALETTE["teal_light"],
    PALETTE["purple"],
    PALETTE["amber_light"],
    PALETTE["slate"],
]


def format_inr(amount: float | int | None, decimals: int = 0) -> str:
    """Format a numeric amount in Indian Rupee notation (e.g., ₹1,24,500)."""
    if amount is None or pd.isna(amount):
        return "₹0"
    value = float(amount)
    sign = "-" if value < 0 else ""
    value = abs(value)

    if decimals > 0:
        formatted = f"{value:.{decimals}f}"
        int_part, dec_part = formatted.split(".")
    else:
        int_part = str(int(round(value)))
        dec_part = ""

    if len(int_part) <= 3:
        grouped = int_part
    else:
        last3 = int_part[-3:]
        rest = int_part[:-3]
        groups = []
        while len(rest) > 2:
            groups.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.insert(0, rest)
        grouped = ",".join(groups) + "," + last3

    suffix = f".{dec_part}" if dec_part else ""
    return f"{sign}₹{grouped}{suffix}"


def _empty_figure(title: str, message: str, height: int = 300) -> go.Figure:
    """Return a clean placeholder figure when there is no data to plot."""
    fig = go.Figure()
    fig.add_annotation(
        text=message,
        xref="paper",
        yref="paper",
        x=0.5,
        y=0.5,
        showarrow=False,
        font={"size": 13, "color": PALETTE["slate"]},
    )
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False)
    return _apply_mobile_layout(fig, title=title, height=height, show_legend=False)


def _apply_mobile_layout(
    fig: go.Figure,
    title: str = "",
    height: int = 340,
    show_legend: bool = True,
) -> go.Figure:
    """Apply consistent mobile-friendly styling to any Plotly figure."""
    fig.update_layout(
        title={
            "text": title,
            "x": 0.01,
            "xanchor": "left",
            "font": {"size": 15},
        }
        if title
        else None,
        height=height,
        margin={"l": 10, "r": 10, "t": 44 if title else 16, "b": 40},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font={"size": 12},
        showlegend=bool(show_legend),
        legend={
            "orientation": "h",
            "yanchor": "top",
            "y": -0.18,
            "xanchor": "center",
            "x": 0.5,
            "font": {"size": 11},
        },
        dragmode=False,
        hoverlabel={"font_size": 12},
    )
    return fig


def _safe_series(df: pd.DataFrame, col: str, default: float = 0.0) -> pd.Series:
    """Safely extract a numeric column from a DataFrame."""
    if col not in df.columns:
        return pd.Series([default] * len(df), index=df.index, dtype=float)
    return pd.to_numeric(df[col], errors="coerce").fillna(default)


def consumption_pie_chart(
    df: pd.DataFrame,
    group_by: str = "category",
    metric: str = "cost",
) -> go.Figure:
    """Donut chart showing monthly consumption share by category or appliance."""
    if df is None or df.empty:
        return _empty_figure(
            "Electricity Share",
            "Add at least one appliance in Setup to see where your money goes.",
        )

    work = df.copy()
    cost_col = next(
        (c for c in ("monthly_cost_rs", "monthly_cost", "cost_rs") if c in work.columns),
        None,
    )
    kwh_col = next(
        (c for c in ("monthly_kwh", "calibrated_kwh", "kwh") if c in work.columns),
        None,
    )

    work["_cost"] = _safe_series(work, cost_col) if cost_col else 0.0
    work["_kwh"] = _safe_series(work, kwh_col) if kwh_col else 0.0

    value_col = "_cost" if (metric == "cost" and work["_cost"].sum() > 0) else "_kwh"
    if work[value_col].sum() <= 0:
        return _empty_figure(
            "Electricity Share",
            "Appliance usage is currently 0 kWh. Increase watts or hours in Setup.",
        )

    label_col = "category" if group_by == "category" and "category" in work.columns else "name"
    if label_col not in work.columns:
        work[label_col] = [f"Item {i + 1}" for i in range(len(work))]

    work[label_col] = work[label_col].fillna("Other").astype(str)
    grouped = (
        work.groupby(label_col, as_index=False)[["_cost", "_kwh"]]
        .sum()
        .sort_values(by=value_col, ascending=False)
    )

    # Collapse long tail when plotting individual appliances so mobile chart stays clean
    if len(grouped) > 7:
        top = grouped.iloc[:6].copy()
        rest = grouped.iloc[6:]
        other_row = pd.DataFrame(
            {
                label_col: ["Other Appliances"],
                "_cost": [rest["_cost"].sum()],
                "_kwh": [rest["_kwh"].sum()],
            }
        )
        grouped = pd.concat([top, other_row], ignore_index=True)

    total_cost = float(grouped["_cost"].sum())
    total_kwh = float(grouped["_kwh"].sum())
    center_text = format_inr(total_cost) if metric == "cost" and total_cost > 0 else f"{total_kwh:.0f} kWh"

    hover_lines = [
        f"<b>{html.escape(str(row[label_col]))}</b><br>{format_inr(row['_cost'])}/mo<br>{row['_kwh']:.1f} kWh/mo"
        for _, row in grouped.iterrows()
    ]

    fig = go.Figure(
        data=[
            go.Pie(
                labels=grouped[label_col],
                values=grouped[value_col],
                hole=0.52,
                marker={"colors": CATEGORY_COLORS[: len(grouped)]},
                textinfo="percent",
                textposition="inside",
                insidetextorientation="horizontal",
                hovertext=hover_lines,
                hoverinfo="text+percent",
                sort=False,
            )
        ]
    )
    fig.add_annotation(
        text=f"<b>{center_text}</b><br><span style='font-size:11px'>per month</span>",
        x=0.5,
        y=0.5,
        showarrow=False,
        font={"size": 14},
    )
    title = "Where Your Electricity Goes (₹/month)" if value_col == "_cost" else "Consumption Share (kWh/month)"
    return _apply_mobile_layout(fig, title=title, height=360, show_legend=True)


def appliance_breakdown_bar(df: pd.DataFrame) -> go.Figure:
    """Horizontal stacked bar of top appliances split by regular, peak, and after-hours cost."""
    if df is None or df.empty:
        return _empty_figure("Top Appliances", "No appliances found.")

    work = df.copy()
    if "name" not in work.columns:
        return _empty_figure("Top Appliances", "Appliance names missing.")

    work["_cost"] = _safe_series(
        work,
        next((c for c in ("monthly_cost_rs", "monthly_cost", "cost_rs") if c in work.columns), "monthly_cost_rs"),
    )
    work["_kwh"] = _safe_series(
        work,
        next((c for c in ("monthly_kwh", "calibrated_kwh", "kwh") if c in work.columns), "monthly_kwh"),
    )
    work = work[work["_cost"] + work["_kwh"] > 0].sort_values(by="_cost", ascending=True)
    if work.empty:
        return _empty_figure("Top Appliances", "No active appliance consumption to display.")

    if len(work) > 10:
        work = work.iloc[-10:]

    has_split = bool(all(c in work.columns for c in ("after_hours_kwh", "peak_kwh")) and work["_kwh"].sum() > 0)
    fig = go.Figure()

    if has_split:
        total_kwh = work["_kwh"].replace(0, 1.0)
        after_share = (_safe_series(work, "after_hours_kwh") / total_kwh).clip(0.0, 1.0)
        peak_share = (_safe_series(work, "peak_kwh") / total_kwh).clip(0.0, 1.0)
        # Ensure shares do not exceed 1.0 if peak and after-hours overlap in raw input
        scale = (after_share + peak_share).clip(lower=1.0)
        after_share = after_share / scale
        peak_share = peak_share / scale
        normal_share = (1.0 - after_share - peak_share).clip(lower=0.0)

        normal_rs = work["_cost"] * normal_share
        peak_rs = work["_cost"] * peak_share
        after_rs = work["_cost"] * after_share

        fig.add_trace(
            go.Bar(
                y=work["name"],
                x=normal_rs,
                name="Normal Shop Hours",
                orientation="h",
                marker_color=PALETTE["teal"],
                hovertemplate="%{y}: ₹%{x:,.0f}/mo (Normal)<extra></extra>",
            )
        )
        if peak_rs.sum() > 0:
            fig.add_trace(
                go.Bar(
                    y=work["name"],
                    x=peak_rs,
                    name="Peak Tariff Hours",
                    orientation="h",
                    marker_color=PALETTE["amber"],
                    hovertemplate="%{y}: ₹%{x:,.0f}/mo (Peak)<extra></extra>",
                )
            )
        if after_rs.sum() > 0:
            fig.add_trace(
                go.Bar(
                    y=work["name"],
                    x=after_rs,
                    name="After-Hours (Closed)",
                    orientation="h",
                    marker_color=PALETTE["coral"],
                    hovertemplate="%{y}: ₹%{x:,.0f}/mo (After-Hours)<extra></extra>",
                )
            )
        fig.update_layout(barmode="stack")
    else:
        fig.add_trace(
            go.Bar(
                y=work["name"],
                x=work["_cost"],
                name="Monthly Cost",
                orientation="h",
                marker_color=PALETTE["teal"],
                text=[format_inr(v) for v in work["_cost"]],
                textposition="outside",
                hovertemplate="%{y}: ₹%{x:,.0f}/mo<extra></extra>",
            )
        )

    fig.update_xaxes(title_text="Monthly Cost (₹)", tickprefix="₹", gridcolor="rgba(148,163,184,0.2)")
    fig.update_yaxes(title_text="", automargin=True)
    height = max(280, 95 + 32 * len(work))
    return _apply_mobile_layout(fig, title="Appliance Cost Breakdown", height=height, show_legend=has_split)


def bill_gap_chart(
    estimated_kwh: float,
    actual_kwh: float,
    estimated_rs: float | None = None,
    actual_rs: float | None = None,
) -> go.Figure:
    """Compare appliance-summed estimate against actual electricity bill (gap analysis)."""
    est_kwh = max(0.0, float(estimated_kwh or 0.0))
    act_kwh = max(0.0, float(actual_kwh or 0.0))

    if est_kwh == 0 and act_kwh == 0:
        return _empty_figure("Bill vs Appliance Estimate", "Enter your monthly bill kWh in Setup.")

    gap_kwh = act_kwh - est_kwh
    fig = go.Figure()

    if gap_kwh >= 0:
        fig.add_trace(
            go.Bar(
                x=["Appliance Sum", "Your Actual Bill"],
                y=[est_kwh, est_kwh],
                name="Accounted by Appliances",
                marker_color=PALETTE["teal"],
                text=[f"{est_kwh:.0f} kWh", f"{est_kwh:.0f} kWh"],
                textposition="inside",
                hovertemplate="%{x}: %{y:.1f} kWh accounted<extra></extra>",
            )
        )
        if gap_kwh > 0.5:
            fig.add_trace(
                go.Bar(
                    x=["Appliance Sum", "Your Actual Bill"],
                    y=[0.0, gap_kwh],
                    name="Unaccounted Gap (Missing/Standby/Error)",
                    marker_color=PALETTE["amber"],
                    text=["", f"+{gap_kwh:.0f} kWh gap"],
                    textposition="inside",
                    hovertemplate="Unaccounted gap: %{y:.1f} kWh<extra></extra>",
                )
            )
        fig.update_layout(barmode="stack")
    else:
        over_kwh = abs(gap_kwh)
        fig.add_trace(
            go.Bar(
                x=["Appliance Sum", "Your Actual Bill"],
                y=[act_kwh, act_kwh],
                name="Matches Bill",
                marker_color=PALETTE["teal"],
                text=[f"{act_kwh:.0f} kWh", f"{act_kwh:.0f} kWh"],
                textposition="inside",
            )
        )
        fig.add_trace(
            go.Bar(
                x=["Appliance Sum", "Your Actual Bill"],
                y=[over_kwh, 0.0],
                name="Over-Estimated Hours/Watts",
                marker_color=PALETTE["sky"],
                text=[f"+{over_kwh:.0f} kWh", ""],
                textposition="inside",
            )
        )
        fig.update_layout(barmode="stack")

    if actual_rs and estimated_rs:
        subtitle_rs = f" (Bill {format_inr(actual_rs)} vs Est. {format_inr(estimated_rs)})"
    else:
        subtitle_rs = ""

    fig.update_yaxes(title_text="Monthly Units (kWh)", gridcolor="rgba(148,163,184,0.2)")
    return _apply_mobile_layout(
        fig,
        title=f"Appliances vs Actual Bill{subtitle_rs}",
        height=320,
        show_legend=True,
    )


def waste_ranking_chart(waste_items: Iterable[dict[str, Any]] | pd.DataFrame) -> go.Figure:
    """Horizontal ranked bar chart of detected monthly waste in ₹/month."""
    if isinstance(waste_items, pd.DataFrame):
        records = waste_items.to_dict("records")
    else:
        records = list(waste_items or [])

    records = [r for r in records if float(r.get("monthly_savings_rs", 0) or 0) > 0]
    if not records:
        return _empty_figure(
            "Waste Found (₹/month)",
            "Great news — no major electricity waste detected for current settings.",
            height=260,
        )

    records_sorted = sorted(records, key=lambda r: float(r.get("monthly_savings_rs", 0) or 0))
    labels = [str(r.get("title", r.get("appliance", "Waste")))[:40] for r in records_sorted]
    values = [float(r.get("monthly_savings_rs", 0) or 0) for r in records_sorted]
    severities = [str(r.get("severity", "Medium")).lower() for r in records_sorted]
    colors = [
        PALETTE["coral"] if s == "high" else (PALETTE["amber"] if s == "medium" else PALETTE["sky"])
        for s in severities
    ]

    fig = go.Figure(
        go.Bar(
            y=labels,
            x=values,
            orientation="h",
            marker_color=colors,
            text=[f"{format_inr(v)}/mo" for v in values],
            textposition="outside",
            cliponaxis=False,
            hovertemplate="<b>%{y}</b><br>Potential savings: ₹%{x:,.0f}/month<extra></extra>",
        )
    )
    max_val = max(values) if values else 100
    fig.update_xaxes(
        title_text="Potential Savings (₹/month)",
        tickprefix="₹",
        range=[0, max_val * 1.25],
        gridcolor="rgba(148,163,184,0.2)",
    )
    fig.update_yaxes(automargin=True)
    height = max(260, 90 + 44 * len(records_sorted))
    return _apply_mobile_layout(fig, title="Ranked Money Leaks (₹/month)", height=height, show_legend=False)


def schedule_before_after_chart(
    breakdown_df: pd.DataFrame,
    metric: str = "cost",
) -> go.Figure:
    """Grouped bar chart comparing Current vs Proposed schedule by category/appliance."""
    if breakdown_df is None or breakdown_df.empty:
        return _empty_figure("Schedule Comparison", "Adjust sliders above to preview schedule savings.")

    work = breakdown_df.copy()
    label_col = next((c for c in ("category", "name", "label") if c in work.columns), None)
    if label_col is None:
        return _empty_figure("Schedule Comparison", "Missing category/appliance labels.")

    if metric == "kwh":
        before_col = next((c for c in ("before_kwh", "baseline_kwh") if c in work.columns), "before_kwh")
        after_col = next((c for c in ("after_kwh", "proposed_kwh") if c in work.columns), "after_kwh")
        unit_label = "kWh/month"
        prefix = ""
    else:
        before_col = next((c for c in ("before_rs", "baseline_rs", "before_cost_rs") if c in work.columns), "before_rs")
        after_col = next((c for c in ("after_rs", "proposed_rs", "after_cost_rs") if c in work.columns), "after_rs")
        unit_label = "₹/month"
        prefix = "₹"

    work["_before"] = _safe_series(work, before_col)
    work["_after"] = _safe_series(work, after_col)
    work = work[(work["_before"] > 0) | (work["_after"] > 0)]
    if work.empty:
        return _empty_figure("Schedule Comparison", "No active loads to compare.")

    grouped = work.groupby(label_col, as_index=False)[["_before", "_after"]].sum()
    grouped = grouped.sort_values(by="_before", ascending=False).head(8)

    fig = go.Figure(
        data=[
            go.Bar(
                name="Current Schedule",
                x=grouped[label_col],
                y=grouped["_before"],
                marker_color=PALETTE["slate"],
                hovertemplate="%{x}<br>Current: " + prefix + "%{y:,.0f}<extra></extra>",
            ),
            go.Bar(
                name="New Schedule",
                x=grouped[label_col],
                y=grouped["_after"],
                marker_color=PALETTE["teal"],
                hovertemplate="%{x}<br>New: " + prefix + "%{y:,.0f}<extra></extra>",
            ),
        ]
    )
    fig.update_layout(barmode="group")
    fig.update_yaxes(title_text=unit_label, tickprefix=prefix, gridcolor="rgba(148,163,184,0.2)")
    fig.update_xaxes(tickangle=-20)
    return _apply_mobile_layout(fig, title=f"Before vs After Schedule ({unit_label})", height=350, show_legend=True)


def solar_three_case_chart(cases_df: pd.DataFrame) -> go.Figure:
    """Stacked bar comparing Grid Only, Solar Only, and Solar + Battery monthly bill vs savings."""
    if cases_df is None or cases_df.empty:
        return _empty_figure("Solar & Battery Comparison", "Solar evaluation data is unavailable.")

    work = cases_df.copy()
    name_col = next((c for c in ("case_name", "name", "case") if c in work.columns), "name")
    bill_col = next((c for c in ("new_monthly_bill_rs", "monthly_bill_rs", "bill_rs") if c in work.columns), "new_monthly_bill_rs")
    sav_col = next((c for c in ("monthly_savings_rs", "savings_rs") if c in work.columns), "monthly_savings_rs")

    if name_col not in work.columns:
        return _empty_figure("Solar & Battery Comparison", "Missing solar case labels.")

    bills = _safe_series(work, bill_col).clip(lower=0.0)
    savings = _safe_series(work, sav_col).clip(lower=0.0)
    names = work[name_col].astype(str)

    fig = go.Figure(
        data=[
            go.Bar(
                name="Remaining Grid Bill (₹/mo)",
                x=names,
                y=bills,
                marker_color=PALETTE["slate"],
                text=[format_inr(v) for v in bills],
                textposition="inside",
                hovertemplate="%{x}<br>Remaining Bill: ₹%{y:,.0f}/mo<extra></extra>",
            ),
            go.Bar(
                name="Monthly Savings (₹/mo)",
                x=names,
                y=savings,
                marker_color=PALETTE["teal"],
                text=[format_inr(v) if v > 0 else "" for v in savings],
                textposition="inside",
                hovertemplate="%{x}<br>Monthly Savings: ₹%{y:,.0f}/mo<extra></extra>",
            ),
        ]
    )
    fig.update_layout(barmode="stack")
    fig.update_yaxes(title_text="Monthly Equivalent (₹)", tickprefix="₹", gridcolor="rgba(148,163,184,0.2)")
    return _apply_mobile_layout(fig, title="Three-Case Monthly Bill & Savings", height=340, show_legend=True)


def solar_payback_curve_chart(curve_df: pd.DataFrame) -> go.Figure:
    """Cumulative net cashflow curve (₹) over years showing payback breakeven at ₹0."""
    if curve_df is None or curve_df.empty or "year" not in curve_df.columns:
        return _empty_figure("Solar Payback Curve", "Payback curve data unavailable.")

    work = curve_df.copy().sort_values("year")
    fig = go.Figure()

    series_specs = [
        ("solar_only_net_rs", "Solar Only (Net Cashflow)", PALETTE["teal"], "solid"),
        ("solar_battery_net_rs", "Solar + Battery (Net Cashflow)", PALETTE["sky"], "dash"),
    ]
    plotted = False
    for col, label, color, dash_style in series_specs:
        if col in work.columns:
            vals = _safe_series(work, col)
            fig.add_trace(
                go.Scatter(
                    x=work["year"],
                    y=vals,
                    mode="lines+markers",
                    name=label,
                    line={"color": color, "width": 3, "dash": dash_style},
                    marker={"size": 6},
                    hovertemplate=f"Year %{{x}}<br>{label}: ₹%{{y:,.0f}}<extra></extra>",
                )
            )
            plotted = True

    if not plotted:
        # Fallback if external module returns long format: case, year, net_cashflow_rs
        if {"case", "net_cashflow_rs"}.issubset(work.columns):
            for idx, (case_name, grp) in enumerate(work.groupby("case")):
                fig.add_trace(
                    go.Scatter(
                        x=grp["year"],
                        y=_safe_series(grp, "net_cashflow_rs"),
                        mode="lines+markers",
                        name=str(case_name),
                        line={"color": CATEGORY_COLORS[idx % len(CATEGORY_COLORS)], "width": 3},
                    )
                )
            plotted = True

    if not plotted:
        return _empty_figure("Solar Payback Curve", "Unsupported payback curve format.")

    fig.add_hline(
        y=0,
        line_dash="dot",
        line_color=PALETTE["amber"],
        annotation_text="Breakeven (₹0)",
        annotation_position="top left",
    )
    fig.update_xaxes(title_text="Year", dtick=2, gridcolor="rgba(148,163,184,0.2)")
    fig.update_yaxes(title_text="Cumulative Net Position (₹)", tickprefix="₹", gridcolor="rgba(148,163,184,0.2)")
    return _apply_mobile_layout(fig, title="Cumulative Net Cashflow & Breakeven", height=350, show_legend=True)


def action_impact_chart(actions: Iterable[dict[str, Any]]) -> go.Figure:
    """Compact horizontal bar chart summarizing top 3-5 prioritized action savings."""
    items = [a for a in (actions or []) if float(a.get("monthly_savings_rs", 0) or 0) > 0]
    if not items:
        return _empty_figure("Action Impact", "No savings actions generated yet.", height=240)

    items = list(reversed(items[:5]))
    labels = [f"#{a.get('rank', i + 1)} {str(a.get('short_label', a.get('action', '')))[:34]}" for i, a in enumerate(items)]
    values = [float(a.get("monthly_savings_rs", 0) or 0) for a in items]
    paybacks = [float(a.get("payback_months", 0) or 0) for a in items]

    texts = [
        f"{format_inr(v)}/mo ({'Free/Instant' if p <= 0 else f'{p:.0f}m payback'})"
        for v, p in zip(values, paybacks)
    ]
    colors = [PALETTE["teal"] if p <= 3 else (PALETTE["sky"] if p <= 18 else PALETTE["amber"]) for p in paybacks]

    fig = go.Figure(
        go.Bar(
            y=labels,
            x=values,
            orientation="h",
            marker_color=colors,
            text=texts,
            textposition="outside",
            cliponaxis=False,
            hovertemplate="<b>%{y}</b><br>Saves ₹%{x:,.0f}/month<extra></extra>",
        )
    )
    max_val = max(values) if values else 100
    fig.update_xaxes(
        title_text="Estimated Savings (₹/month)",
        tickprefix="₹",
        range=[0, max_val * 1.45],
        gridcolor="rgba(148,163,184,0.2)",
    )
    fig.update_yaxes(automargin=True)
    height = max(240, 80 + 46 * len(items))
    return _apply_mobile_layout(fig, title="Top Action Savings (₹/month)", height=height, show_legend=False)
