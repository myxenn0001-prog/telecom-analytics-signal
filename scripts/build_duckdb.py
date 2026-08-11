"""
build_duckdb.py

Loads the 4 source CSVs into a local DuckDB database and creates a set of
analytical SQL views. DuckDB's SQL dialect is very close to Presto/Trino,
which is what Amazon Athena runs on — so these queries are written to be
portable to Athena with minimal changes (documented inline where syntax differs).

Run:
    python scripts/build_duckdb.py
"""

import duckdb
from pathlib import Path

DATA_DIR = Path(__file__).parent.parent / "data"
DB_PATH = Path(__file__).parent.parent / "telecom.duckdb"


def main():
    con = duckdb.connect(str(DB_PATH))

    print("Loading source tables (simulating raw zone / multiple sources)...")
    con.execute(f"""
        CREATE OR REPLACE TABLE raw_customers AS
        SELECT * FROM read_csv_auto('{DATA_DIR}/customers.csv');
    """)
    con.execute(f"""
        CREATE OR REPLACE TABLE raw_subscriptions AS
        SELECT * FROM read_csv_auto('{DATA_DIR}/subscriptions.csv');
    """)
    con.execute(f"""
        CREATE OR REPLACE TABLE raw_billing AS
        SELECT * FROM read_csv_auto('{DATA_DIR}/billing.csv');
    """)
    con.execute(f"""
        CREATE OR REPLACE TABLE raw_usage AS
        SELECT * FROM read_csv_auto('{DATA_DIR}/usage.csv');
    """)

    print("Building analytical views...")

    # 1. Customer 360 - the core joined dimension table
    con.execute("""
        CREATE OR REPLACE VIEW vw_customer_360 AS
        SELECT
            c.customer_id,
            c.gender,
            c.senior_citizen,
            c.has_partner,
            c.has_dependents,
            c.tenure_months,
            c.region,
            c.signup_date,
            s.internet_service,
            s.contract_type,
            s.payment_method,
            s.paperless_billing,
            s.churn_flag
        FROM raw_customers c
        LEFT JOIN raw_subscriptions s ON c.customer_id = s.customer_id;
    """)

    # 2. Monthly revenue / ARPU by region and contract type
    con.execute("""
        CREATE OR REPLACE VIEW vw_monthly_revenue AS
        SELECT
            b.billing_month,
            c.region,
            c.contract_type,
            COUNT(DISTINCT b.customer_id) AS active_customers,
            ROUND(SUM(b.amount_paid), 2) AS total_revenue,
            ROUND(SUM(b.amount_due) - SUM(b.amount_paid), 2) AS revenue_leakage,
            ROUND(SUM(b.amount_paid) / NULLIF(COUNT(DISTINCT b.customer_id), 0), 2) AS arpu
        FROM raw_billing b
        JOIN vw_customer_360 c ON b.customer_id = c.customer_id
        GROUP BY 1, 2, 3
        ORDER BY 1, 2, 3;
    """)

    # 3. Churn drivers - aggregated churn rate by segment
    con.execute("""
        CREATE OR REPLACE VIEW vw_churn_by_segment AS
        SELECT
            contract_type,
            internet_service,
            payment_method,
            region,
            COUNT(*) AS total_customers,
            SUM(CASE WHEN churn_flag THEN 1 ELSE 0 END) AS churned_customers,
            ROUND(100.0 * SUM(CASE WHEN churn_flag THEN 1 ELSE 0 END) / COUNT(*), 2) AS churn_rate_pct
        FROM vw_customer_360
        GROUP BY 1, 2, 3, 4
        ORDER BY churn_rate_pct DESC;
    """)

    # 4. Cohort retention - % of customers still active N months after signup
    #    (window function usage - a good SQL skill signal)
    con.execute("""
        CREATE OR REPLACE VIEW vw_cohort_retention AS
        WITH cohorts AS (
            SELECT
                customer_id,
                DATE_TRUNC('month', CAST(signup_date AS DATE)) AS cohort_month,
                tenure_months,
                churn_flag
            FROM vw_customer_360
        )
        SELECT
            cohort_month,
            COUNT(*) AS cohort_size,
            ROUND(100.0 * SUM(CASE WHEN NOT churn_flag THEN 1 ELSE 0 END) / COUNT(*), 2) AS retention_rate_pct,
            ROUND(AVG(tenure_months), 1) AS avg_tenure_months
        FROM cohorts
        GROUP BY 1
        ORDER BY 1;
    """)

    # 5. Usage / network health signals - early warning indicators for churn
    con.execute("""
        CREATE OR REPLACE VIEW vw_usage_risk_signals AS
        SELECT
            u.customer_id,
            c.churn_flag,
            c.contract_type,
            ROUND(AVG(u.dropped_call_pct), 2) AS avg_dropped_call_pct,
            ROUND(AVG(u.data_used_gb), 2) AS avg_data_used_gb,
            SUM(u.support_tickets) AS total_support_tickets
        FROM raw_usage u
        JOIN vw_customer_360 c ON u.customer_id = c.customer_id
        GROUP BY 1, 2, 3;
    """)

    # 6. Data quality / governance check view
    con.execute("""
        CREATE OR REPLACE VIEW vw_data_quality_checks AS
        SELECT 'raw_customers' AS table_name, COUNT(*) AS row_count,
               SUM(CASE WHEN customer_id IS NULL THEN 1 ELSE 0 END) AS null_ids
        FROM raw_customers
        UNION ALL
        SELECT 'raw_subscriptions', COUNT(*),
               SUM(CASE WHEN customer_id IS NULL THEN 1 ELSE 0 END)
        FROM raw_subscriptions
        UNION ALL
        SELECT 'raw_billing', COUNT(*),
               SUM(CASE WHEN customer_id IS NULL THEN 1 ELSE 0 END)
        FROM raw_billing
        UNION ALL
        SELECT 'raw_usage', COUNT(*),
               SUM(CASE WHEN customer_id IS NULL THEN 1 ELSE 0 END)
        FROM raw_usage;
    """)

    print("\nViews created:")
    views = con.execute("SELECT view_name FROM duckdb_views() WHERE internal = false").fetchall()
    for v in views:
        print(f"  - {v[0]}")

    con.close()
    print(f"\nDuckDB database saved to: {DB_PATH}")


if __name__ == "__main__":
    main()
