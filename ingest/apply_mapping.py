"""
apply_mapping.py

Takes a mapping JSON (produced by mapper.py and reviewed/corrected by a human)
and transforms the source CSV into a new CSV matching the target schema's
column names and, where possible, its data types.

This is the deliberately "boring and safe" step: it does exactly what the
mapping file says, nothing clever, so mistakes are visible and correctable
rather than hidden behind automation.

Usage:
    python ingest/apply_mapping.py path/to/new_data.csv mapping.json --into data/customers_new.csv
"""

import argparse
import json
import pandas as pd
import sys


BOOL_TRUE = {"yes", "true", "1", "y", "active"}
BOOL_FALSE = {"no", "false", "0", "n", "inactive"}


def coerce_column(series: pd.Series, target_type: str) -> pd.Series:
    if target_type == "boolean/flag":
        return series.astype(str).str.strip().str.lower().map(
            lambda v: True if v in BOOL_TRUE else (False if v in BOOL_FALSE else None)
        )
    if target_type in ("currency/numeric", "percentage/numeric", "numeric"):
        return pd.to_numeric(
            series.astype(str).str.replace(r"[$,%]", "", regex=True).str.strip(),
            errors="coerce",
        )
    if target_type in ("date/time", "date/time (inferred from format)"):
        return pd.to_datetime(series, errors="coerce").dt.date.astype(str)
    return series  # identifier, categorical, free text -> leave as-is


def apply_mapping(csv_path: str, mapping_path: str) -> pd.DataFrame:
    with open(mapping_path) as f:
        mapping = json.load(f)

    df = pd.read_csv(csv_path, low_memory=False)
    suggestions = mapping["mapping_suggestions"]

    out = pd.DataFrame()
    skipped = []
    for target_col, info in suggestions.items():
        source_col = info.get("best_guess")
        if not source_col or source_col not in df.columns:
            skipped.append(target_col)
            out[target_col] = pd.NA
            continue
        out[target_col] = coerce_column(df[source_col], info["target_type"])

    if skipped:
        print(f"⚠ Columns with no source mapping (filled as empty, edit mapping.json to fix): {', '.join(skipped)}")

    return out


def main():
    parser = argparse.ArgumentParser(description="Apply a reviewed column mapping to transform a CSV into the target schema.")
    parser.add_argument("csv_path", help="Path to the original source CSV")
    parser.add_argument("mapping_path", help="Path to the (human-reviewed) mapping JSON from mapper.py")
    parser.add_argument("--into", required=True, help="Output path for the transformed CSV")
    args = parser.parse_args()

    out_df = apply_mapping(args.csv_path, args.mapping_path)
    out_df.to_csv(args.into, index=False)

    print(f"\nTransformed {len(out_df):,} rows -> {args.into}")
    print(f"Columns: {list(out_df.columns)}")
    print("\nReview the output before loading it into the DuckDB warehouse.")


if __name__ == "__main__":
    main()
