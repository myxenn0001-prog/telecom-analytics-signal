"""
profiler.py

Profiles an arbitrary CSV: column names, dtypes, null %, cardinality,
sample values, and a best-effort guess at the semantic type of each
column (id, date, boolean/flag, categorical, currency, percentage, free text).

This is the "read and understand" step that has to happen before any new
dataset can be mapped into the existing DuckDB schema. It does not guess
business meaning (e.g. "is this churn?") — only structural/semantic shape.

Usage:
    python ingest/profiler.py path/to/new_data.csv
    python ingest/profiler.py path/to/new_data.csv --json profile.json
"""

import sys
import json
import argparse
import re
import pandas as pd
import numpy as np


DATE_PATTERNS = [
    r"^\d{4}-\d{2}-\d{2}$",
    r"^\d{2}/\d{2}/\d{4}$",
    r"^\d{4}/\d{2}/\d{2}$",
    r"^\d{2}-\d{2}-\d{4}$",
    r"^\d{1,2}/\d{1,2}/\d{4}$",
]
CURRENCY_HINTS = {"price", "amount", "revenue", "charge", "cost", "fee", "arpu", "total", "paid", "due", "invoice"}
PCT_HINTS = {"pct", "percent", "rate", "%"}
ID_HINTS = {"id", "customer_id", "cust_id", "account", "uuid"}
DATE_HINTS = {"signup_date", "created_date", "start_date", "timestamp", "_dt", "date_of"}
COUNT_HINTS = {"months_active", "tenure", "duration", "count", "num_", "_count", "qty"}
FLAG_HINTS = {"flag", "is_", "has_", "churn", "cancelled", "active", "status"}


def guess_semantic_type(col_name: str, series: pd.Series) -> str:
    name_lower = col_name.lower()
    non_null = series.dropna()

    if len(non_null) == 0:
        return "empty"

    # Boolean-like: 2 unique values
    unique_vals = set(str(v).strip().lower() for v in non_null.unique()[:10])
    bool_sets = [
        {"yes", "no"}, {"true", "false"}, {"1", "0"}, {"y", "n"}, {"active", "inactive"}
    ]
    if non_null.nunique() <= 2 and any(unique_vals.issubset(b) or unique_vals == b for b in bool_sets):
        return "boolean/flag"
    if any(hint in name_lower for hint in FLAG_HINTS) and non_null.nunique() <= 3:
        return "boolean/flag"

    # ID: unique hint in name, or near-100% uniqueness
    if any(hint in name_lower for hint in ID_HINTS):
        return "identifier"

    # Numeric count columns (check before date/id fallback, since names like
    # "months_active" contain "month" but hold a count, not a date)
    if pd.api.types.is_numeric_dtype(series) and any(hint in name_lower for hint in COUNT_HINTS):
        return "numeric"

    # Date: strong name hints first, then format-based detection
    if any(hint in name_lower for hint in DATE_HINTS):
        return "date/time"
    sample_str = non_null.astype(str).head(20)
    if sample_str.apply(lambda x: any(re.match(p, x) for p in DATE_PATTERNS)).mean() > 0.7:
        return "date/time (inferred from format)"

    if non_null.nunique() / max(len(non_null), 1) > 0.95 and len(non_null) > 20:
        return "identifier (inferred: high cardinality)"

    # Numeric checks
    if pd.api.types.is_numeric_dtype(series):
        if any(hint in name_lower for hint in CURRENCY_HINTS):
            return "currency/numeric"
        if any(hint in name_lower for hint in PCT_HINTS):
            return "percentage/numeric"
        if non_null.nunique() <= 15:
            return "categorical (numeric-coded)"
        return "numeric"

    # Categorical vs free text
    if non_null.nunique() <= 25:
        return "categorical"
    return "free text"


def profile_csv(path: str) -> dict:
    df = pd.read_csv(path, low_memory=False)
    n_rows = len(df)

    columns = []
    for col in df.columns:
        series = df[col]
        n_null = int(series.isna().sum())
        n_unique = int(series.nunique(dropna=True))
        samples = series.dropna().astype(str).unique()[:5].tolist()

        columns.append({
            "column": col,
            "dtype": str(series.dtype),
            "null_pct": round(100 * n_null / n_rows, 2) if n_rows else 0.0,
            "unique_count": n_unique,
            "sample_values": samples,
            "guessed_semantic_type": guess_semantic_type(col, series),
        })

    return {
        "file": path,
        "row_count": n_rows,
        "column_count": len(df.columns),
        "columns": columns,
    }


def print_profile(profile: dict):
    print(f"\nFile: {profile['file']}")
    print(f"Rows: {profile['row_count']:,}  |  Columns: {profile['column_count']}\n")
    print(f"{'Column':<28} {'Type':<10} {'Null%':<8} {'Unique':<8} {'Guessed':<28} Sample")
    print("-" * 120)
    for c in profile["columns"]:
        sample_str = ", ".join(c["sample_values"][:3])
        print(f"{c['column']:<28} {c['dtype']:<10} {c['null_pct']:<8} {c['unique_count']:<8} "
              f"{c['guessed_semantic_type']:<28} {sample_str[:40]}")


def main():
    parser = argparse.ArgumentParser(description="Profile a CSV file's structure and semantic types.")
    parser.add_argument("csv_path", help="Path to the CSV file to profile")
    parser.add_argument("--json", help="Optional path to save the profile as JSON", default=None)
    args = parser.parse_args()

    profile = profile_csv(args.csv_path)
    print_profile(profile)

    if args.json:
        with open(args.json, "w") as f:
            json.dump(profile, f, indent=2)
        print(f"\nProfile saved to {args.json}")


if __name__ == "__main__":
    main()
