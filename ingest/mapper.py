"""
mapper.py

Suggests a column mapping between a new, unknown CSV and the existing
telecom schema (vw_customer_360 / subscriptions / billing / usage columns).

This does NOT auto-apply the mapping. It proposes candidate matches using
name similarity + semantic type compatibility, and writes them to a YAML-like
JSON file for a human to review and correct before anything is loaded.

This mirrors how real ETL/schema-mapping tools (Fivetran, Airbyte, dbt seeds)
work: automate the mechanical matching, keep a human in the loop for meaning,
because column names alone can't reliably tell you that "cancelled_flag" in
one company's export means the same thing as "churn_flag" in another's.

Usage:
    python ingest/mapper.py path/to/new_data.csv --target customer
    python ingest/mapper.py path/to/new_data.csv --target customer --out mapping.json

Then:
    python ingest/apply_mapping.py path/to/new_data.csv mapping.json --into data/customers_new.csv
"""

import argparse
import json
import difflib
import pandas as pd

from profiler import profile_csv, guess_semantic_type


# The existing target schemas in this project. Add more as the warehouse grows.
TARGET_SCHEMAS = {
    "customer": {
        "customer_id": "identifier",
        "gender": "categorical",
        "senior_citizen": "boolean/flag",
        "has_partner": "boolean/flag",
        "has_dependents": "boolean/flag",
        "tenure_months": "numeric",
        "region": "categorical",
        "signup_date": "date/time",
    },
    "subscription": {
        "customer_id": "identifier",
        "phone_service": "boolean/flag",
        "internet_service": "categorical",
        "contract_type": "categorical",
        "payment_method": "categorical",
        "paperless_billing": "boolean/flag",
        "churn_flag": "boolean/flag",
    },
    "billing": {
        "invoice_id": "identifier",
        "customer_id": "identifier",
        "billing_month": "date/time",
        "amount_due": "currency/numeric",
        "amount_paid": "currency/numeric",
        "payment_status": "categorical",
    },
    "usage": {
        "customer_id": "identifier",
        "usage_month": "date/time",
        "data_used_gb": "numeric",
        "voice_minutes": "numeric",
        "sms_count": "numeric",
        "dropped_call_pct": "percentage/numeric",
        "support_tickets": "numeric",
    },
}

# Compatible semantic-type groups: a source column matches a target if its
# guessed type falls in the same compatibility group.
TYPE_GROUPS = [
    {"identifier", "identifier (inferred: high cardinality)"},
    {"date/time", "date/time (inferred from format)"},
    {"boolean/flag"},
    {"categorical", "categorical (numeric-coded)"},
    {"currency/numeric", "numeric"},
    {"percentage/numeric", "numeric"},
    {"numeric"},
    {"free text", "categorical"},
]


def types_compatible(guessed: str, target: str) -> bool:
    if guessed == target:
        return True
    for group in TYPE_GROUPS:
        if guessed in group and target in group:
            return True
    return False


def name_similarity(a: str, b: str) -> float:
    a_norm = a.lower().replace("_", " ").replace("-", " ")
    b_norm = b.lower().replace("_", " ").replace("-", " ")
    return difflib.SequenceMatcher(None, a_norm, b_norm).ratio()


def suggest_mapping(csv_path: str, target: str, top_n: int = 3) -> dict:
    if target not in TARGET_SCHEMAS:
        raise ValueError(f"Unknown target '{target}'. Choose from: {list(TARGET_SCHEMAS)}")

    schema = TARGET_SCHEMAS[target]
    profile = profile_csv(csv_path)
    source_cols = profile["columns"]

    suggestions = {}
    for target_col, target_type in schema.items():
        scored = []
        for sc in source_cols:
            name_score = name_similarity(sc["column"], target_col)
            type_ok = types_compatible(sc["guessed_semantic_type"], target_type)
            # weighted score: name similarity matters most, type match is a bonus/penalty
            score = name_score + (0.25 if type_ok else -0.15)
            scored.append({
                "source_column": sc["column"],
                "guessed_type": sc["guessed_semantic_type"],
                "name_similarity": round(name_score, 3),
                "type_compatible": type_ok,
                "score": round(score, 3),
                "sample_values": sc["sample_values"],
            })
        scored.sort(key=lambda x: x["score"], reverse=True)
        suggestions[target_col] = {
            "target_type": target_type,
            "candidates": scored[:top_n],
            "best_guess": scored[0]["source_column"] if scored and scored[0]["score"] > 0.3 else None,
            "confidence": "high" if scored and scored[0]["score"] > 0.75 else
                          "medium" if scored and scored[0]["score"] > 0.45 else "low",
        }

    return {
        "source_file": csv_path,
        "target_schema": target,
        "mapping_suggestions": suggestions,
    }


def print_mapping(result: dict):
    print(f"\nSource: {result['source_file']}")
    print(f"Target schema: {result['target_schema']}\n")
    print(f"{'Target column':<20} {'Best guess':<22} {'Confidence':<10} Top alternatives")
    print("-" * 100)
    for target_col, info in result["mapping_suggestions"].items():
        alts = [c["source_column"] for c in info["candidates"][1:3]]
        best = info["best_guess"] or "-- NO MATCH FOUND --"
        print(f"{target_col:<20} {best:<22} {info['confidence']:<10} {', '.join(alts)}")

    low_conf = [t for t, i in result["mapping_suggestions"].items() if i["confidence"] in ("low",)]
    no_match = [t for t, i in result["mapping_suggestions"].items() if i["best_guess"] is None]
    if no_match:
        print(f"\n⚠ No confident match found for: {', '.join(no_match)} — these will need manual mapping or don't exist in the source file.")
    if low_conf:
        print(f"⚠ Low-confidence matches, review carefully: {', '.join(low_conf)}")
    print("\nThis is a SUGGESTION only. Review and correct before applying — see apply_mapping.py.")


def main():
    parser = argparse.ArgumentParser(description="Suggest a column mapping from a new CSV to an existing schema.")
    parser.add_argument("csv_path", help="Path to the new/unknown CSV file")
    parser.add_argument("--target", required=True, choices=list(TARGET_SCHEMAS.keys()),
                         help="Which existing schema to map into")
    parser.add_argument("--out", default=None, help="Optional path to save the suggested mapping as JSON")
    args = parser.parse_args()

    result = suggest_mapping(args.csv_path, args.target)
    print_mapping(result)

    if args.out:
        with open(args.out, "w") as f:
            json.dump(result, f, indent=2)
        print(f"\nSuggested mapping saved to {args.out}")
        print("Edit this file to correct any wrong guesses, then run apply_mapping.py.")


if __name__ == "__main__":
    main()
