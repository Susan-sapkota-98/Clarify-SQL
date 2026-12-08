"""Small result-formatting helpers used by the Streamlit interface."""

from __future__ import annotations

import pandas as pd


def get_chart_configuration(dataframe: pd.DataFrame):
    """Return a useful categorical/numeric column pair, or None."""
    if dataframe is None or dataframe.empty or len(dataframe.columns) < 2:
        return None

    categorical_columns = [
        column for column in dataframe.columns
        if (
            not pd.api.types.is_numeric_dtype(dataframe[column])
            and not column.lower().endswith("_id")
        )
    ]
    numeric_columns = [
        column for column in dataframe.columns
        if (
            pd.api.types.is_numeric_dtype(dataframe[column])
            and not column.lower().endswith("_id")
        )
    ]

    if not categorical_columns or not numeric_columns:
        return None

    return categorical_columns[0], numeric_columns[0]
