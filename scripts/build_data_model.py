"""
build_data_model.py

Transforms the flat IBM Telco Customer Churn CSV into a realistic
multi-source telecom data model:

  1. customers.csv        -> CRM / customer master data
  2. subscriptions.csv     -> plan & contract data (what Sage/billing systems would hold)
  3. usage.csv              -> simulated monthly CDR-style usage (data/voice/sms)
  4. billing.csv            -> simulated monthly invoices (Sage/ERP-style billing export)

This mirrors a real analyst's job: source data rarely arrives as one clean table.
It comes from CRM, network usage systems, and finance/billing (Sage) systems,
and has to be joined and reconciled.

Run:
    python scripts/build_data_model.py
"""

import pandas as pd
import numpy as np
from pathlib import Path
from datetime import datetime, timedelta
import random

RAW_PATH = Path(__file__).parent.parent / "data" / "telco_churn.csv"
OUT_DIR = Path(__file__).parent.parent / "data"
OUT_DIR.mkdir(parents=True, exist_ok=True)

random.seed(42)
np.random.seed(42)


def load_raw():
    df = pd.read_csv(RAW_PATH)
    # TotalCharges has some blank strings for tenure=0 customers; coerce
    df["TotalCharges"] = pd.to_numeric(df["TotalCharges"], errors="coerce").fillna(0.0)
    return df


def build_customers(df: pd.DataFrame) -> pd.DataFrame:
    """CRM-style customer master table."""
    regions = ["Northeast", "Southeast", "Midwest", "Southwest", "West"]
    signup_base = datetime(2023, 1, 1)

    customers = pd.DataFrame({
        "customer_id": df["customerID"],
        "gender": df["gender"],
        "senior_citizen": df["SeniorCitizen"].astype(bool),
        "has_partner": df["Partner"].map({"Yes": True, "No": False}),
        "has_dependents": df["Dependents"].map({"Yes": True, "No": False}),
        "tenure_months": df["tenure"],
        "region": [random.choice(regions) for _ in range(len(df))],
    })

    # derive a signup_date consistent with tenure (as of a fixed "today")
    today = datetime(2026, 8, 1)
    customers["signup_date"] = customers["tenure_months"].apply(
        lambda t: (today - timedelta(days=int(t) * 30)).date().isoformat()
    )
    return customers


def build_subscriptions(df: pd.DataFrame) -> pd.DataFrame:
    """Plan/contract data - the kind of structured plan data a billing/ERP (Sage) export would hold."""
    subs = pd.DataFrame({
        "customer_id": df["customerID"],
        "phone_service": df["PhoneService"].map({"Yes": True, "No": False}),
        "multiple_lines": df["MultipleLines"],
        "internet_service": df["InternetService"],
        "online_security": df["OnlineSecurity"],
        "online_backup": df["OnlineBackup"],
        "device_protection": df["DeviceProtection"],
        "tech_support": df["TechSupport"],
        "streaming_tv": df["StreamingTV"],
        "streaming_movies": df["StreamingMovies"],
        "contract_type": df["Contract"],
        "paperless_billing": df["PaperlessBilling"].map({"Yes": True, "No": False}),
        "payment_method": df["PaymentMethod"],
        "churn_flag": df["Churn"].map({"Yes": True, "No": False}),
    })
    return subs


def build_billing(df: pd.DataFrame) -> pd.DataFrame:
    """Simulated Sage/ERP-style monthly billing export.
    One row per customer per month of tenure, with monthly charge + a
    running invoice-like structure (invoice_id, amount_due, amount_paid, status).
    """
    rows = []
    today = datetime(2026, 8, 1)
    for _, r in df.iterrows():
        cust = r["customerID"]
        monthly = r["MonthlyCharges"]
        tenure = int(r["tenure"])
        churned = r["Churn"] == "Yes"

        for m in range(tenure):
            billing_month = (today - timedelta(days=(tenure - m) * 30)).strftime("%Y-%m")
            # small random noise in charges (late fees, proration) like real billing data
            amount_due = round(monthly * np.random.uniform(0.97, 1.05), 2)
            is_last_month = (m == tenure - 1)
            # churned customers occasionally have a failed/late final payment
            if churned and is_last_month and np.random.rand() < 0.35:
                status = "failed"
                amount_paid = 0.0
            else:
                status = "paid"
                amount_paid = amount_due

            rows.append({
                "invoice_id": f"{cust}-{billing_month}",
                "customer_id": cust,
                "billing_month": billing_month,
                "amount_due": amount_due,
                "amount_paid": amount_paid,
                "payment_status": status,
            })
    return pd.DataFrame(rows)


def build_usage(df: pd.DataFrame) -> pd.DataFrame:
    """Simulated CDR-style monthly network usage per customer.
    Ties usage patterns loosely to churn risk (e.g., dropped-call spikes
    before churn) so the dashboard/agent has something meaningful to surface.
    """
    rows = []
    today = datetime(2026, 8, 1)
    for _, r in df.iterrows():
        cust = r["customerID"]
        tenure = int(r["tenure"])
        churned = r["Churn"] == "Yes"
        has_internet = r["InternetService"] != "No"
        has_phone = r["PhoneService"] == "Yes"

        base_data_gb = np.random.uniform(2, 25) if has_internet else 0
        base_voice_min = np.random.uniform(100, 600) if has_phone else 0
        base_drop_rate = np.random.uniform(0.5, 2.0)  # % dropped calls

        for m in range(tenure):
            usage_month = (today - timedelta(days=(tenure - m) * 30)).strftime("%Y-%m")
            months_from_end = tenure - m

            # simulate rising dropped-call rate / declining usage in final 3 months before churn
            if churned and months_from_end <= 3:
                drop_multiplier = 1 + (4 - months_from_end) * 0.6
                usage_multiplier = 1 - (4 - months_from_end) * 0.12
            else:
                drop_multiplier = 1.0
                usage_multiplier = 1.0

            rows.append({
                "customer_id": cust,
                "usage_month": usage_month,
                "data_used_gb": round(max(base_data_gb * usage_multiplier * np.random.uniform(0.85, 1.15), 0), 2),
                "voice_minutes": round(max(base_voice_min * usage_multiplier * np.random.uniform(0.85, 1.15), 0), 1),
                "sms_count": int(max(np.random.poisson(30) * usage_multiplier, 0)),
                "dropped_call_pct": round(min(base_drop_rate * drop_multiplier, 25.0), 2),
                "support_tickets": int(np.random.poisson(0.3 * drop_multiplier)),
            })
    return pd.DataFrame(rows)


def main():
    print("Loading raw Telco churn data...")
    df = load_raw()

    print("Building customers.csv (CRM source)...")
    customers = build_customers(df)
    customers.to_csv(OUT_DIR / "customers.csv", index=False)

    print("Building subscriptions.csv (plan/contract source)...")
    subs = build_subscriptions(df)
    subs.to_csv(OUT_DIR / "subscriptions.csv", index=False)

    print("Building billing.csv (Sage/ERP-style billing source)... this may take a moment")
    billing = build_billing(df)
    billing.to_csv(OUT_DIR / "billing.csv", index=False)

    print("Building usage.csv (network/CDR source)... this may take a moment")
    usage = build_usage(df)
    usage.to_csv(OUT_DIR / "usage.csv", index=False)

    print("\nDone. Row counts:")
    print(f"  customers.csv:     {len(customers):,}")
    print(f"  subscriptions.csv: {len(subs):,}")
    print(f"  billing.csv:       {len(billing):,}")
    print(f"  usage.csv:         {len(usage):,}")


if __name__ == "__main__":
    main()
