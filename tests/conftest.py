"""Shared pytest helpers for WattWise core engine tests."""

from __future__ import annotations

import pandas as pd


def make_appliance_df(rows: list[dict]) -> pd.DataFrame:
    """Create a DataFrame with the shared WattWise appliance schema."""
    columns = [
        "name",
        "watts",
        "qty",
        "hours_per_day",
        "peak_hours",
        "after_hours",
        "category",
    ]
    if not rows:
        return pd.DataFrame(columns=columns)
    return pd.DataFrame(rows, columns=columns)
