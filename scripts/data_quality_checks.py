"""
data_quality_checks.py

Standalone governance script — run before publishing dashboards/reports.
Checks: null keys, duplicate IDs, referential integrity, out-of-range values.
Exits non-zero if any check fails, so it can be used in a CI/scheduled pipeline.

Run:
    python scripts/data_quality_checks.py
"""

import duckdb
import sys
from pathlib import Path

DB_PATH = Path(__file__).parent.parent / "telecom.duckdb"


CHECKS = [
    {
        "name": "No null customer_id in raw_customers",
        "sql": "SELECT COUNT(*) FROM raw_customers WHERE customer_id IS NULL",
        "expect_zero": True,
    },
    {
        "name": "No duplicate customer_id in raw_customers",
        "sql": "SELECT COUNT(*) - COUNT(DISTINCT customer_id) FROM raw_customers",
        "expect_zero": True,
    },
    {
        "name": "All billing rows reference a valid customer",
        "sql": """SELECT COUNT(*) FROM raw_billing b
                  LEFT JOIN raw_customers c ON b.customer_id = c.customer_id
                  WHERE c.customer_id IS NULL""",
        "expect_zero": True,
    },
    {
        "name": "All usage rows reference a valid customer",
        "sql": """SELECT COUNT(*) FROM raw_usage u
                  LEFT JOIN raw_customers c ON u.customer_id = c.customer_id
                  WHERE c.customer_id IS NULL""",
        "expect_zero": True,
    },
    {
        "name": "No negative billing amounts",
        "sql": "SELECT COUNT(*) FROM raw_billing WHERE amount_due < 0 OR amount_paid < 0",
        "expect_zero": True,
    },
    {
        "name": "Dropped call % within plausible range (0-100)",
        "sql": "SELECT COUNT(*) FROM raw_usage WHERE dropped_call_pct < 0 OR dropped_call_pct > 100",
        "expect_zero": True,
    },
    {
        "name": "Tenure is non-negative",
        "sql": "SELECT COUNT(*) FROM raw_customers WHERE tenure_months < 0",
        "expect_zero": True,
    },
]


def main():
    con = duckdb.connect(str(DB_PATH), read_only=True)
    failures = 0

    print(f"Running {len(CHECKS)} data quality checks against {DB_PATH.name}\n")
    for check in CHECKS:
        result = con.execute(check["sql"]).fetchone()[0]
        passed = (result == 0) if check["expect_zero"] else (result > 0)
        status = "PASS" if passed else "FAIL"
        if not passed:
            failures += 1
        print(f"  [{status}] {check['name']} (value={result})")

    con.close()
    print(f"\n{len(CHECKS) - failures}/{len(CHECKS)} checks passed.")

    if failures:
        print(f"\n{failures} check(s) FAILED. Investigate before publishing reports.")
        sys.exit(1)
    else:
        print("\nAll data quality checks passed.")
        sys.exit(0)


if __name__ == "__main__":
    main()
