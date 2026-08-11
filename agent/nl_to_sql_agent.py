"""
nl_to_sql_agent.py

A small local "agent" that turns a plain-English analytics question into
a SQL query against the telecom DuckDB warehouse, executes it, and
summarizes the result — entirely offline, CPU-only, via Ollama.

Requirements (run locally, NOT in this sandbox):
    1. Install Ollama: https://ollama.com/download
    2. Pull a small model:   ollama pull qwen2.5:3b
       (alternatives: llama3.2:3b, phi3:mini — all run fine on CPU, ~2-4GB RAM)
    3. Start the server:     ollama serve   (usually auto-starts)
    4. pip install ollama duckdb pandas

Usage (CLI):
    python agent/nl_to_sql_agent.py "Which region has the highest churn rate?"

Usage (from dashboard):
    from agent.nl_to_sql_agent import ask
    result = ask("Which region has the highest churn rate?", db_path="telecom.duckdb")
"""

import sys
import re
import json
import duckdb
import pandas as pd
from pathlib import Path

MODEL_NAME = "qwen2.5:3b"  # swap for llama3.2:3b or phi3:mini if preferred

SCHEMA_DESCRIPTION = """
You are a SQL analyst assistant for a telecom company. You write DuckDB SQL
(Athena/Presto-compatible syntax) against the following views. Only write
SELECT statements. Never write INSERT, UPDATE, DELETE, DROP, or ALTER.

VIEW: vw_customer_360
  customer_id, gender, senior_citizen, has_partner, has_dependents,
  tenure_months, region, signup_date, internet_service, contract_type,
  payment_method, paperless_billing, churn_flag (boolean)

VIEW: vw_monthly_revenue
  billing_month, region, contract_type, active_customers,
  total_revenue, revenue_leakage, arpu

VIEW: vw_churn_by_segment
  contract_type, internet_service, payment_method, region,
  total_customers, churned_customers, churn_rate_pct

VIEW: vw_cohort_retention
  cohort_month, cohort_size, retention_rate_pct, avg_tenure_months

VIEW: vw_usage_risk_signals
  customer_id, churn_flag, contract_type, avg_dropped_call_pct,
  avg_data_used_gb, total_support_tickets

VIEW: vw_data_quality_checks
  table_name, row_count, null_ids

Respond with ONLY the SQL query. No explanation, no markdown fences, no
commentary — just the raw SQL statement ending in a semicolon.
"""

FORBIDDEN_PATTERN = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|ATTACH|COPY|PRAGMA)\b",
    re.IGNORECASE,
)


def _generate_sql(question: str) -> str:
    """Call the local Ollama model to translate a question into SQL."""
    import ollama

    response = ollama.chat(
        model=MODEL_NAME,
        messages=[
            {"role": "system", "content": SCHEMA_DESCRIPTION},
            {"role": "user", "content": question},
        ],
        options={"temperature": 0.1},
    )
    sql = response["message"]["content"].strip()
    # Strip markdown fences if the model adds them anyway
    sql = re.sub(r"^```sql\s*|```$", "", sql, flags=re.MULTILINE).strip()
    return sql


def _summarize(question: str, df: pd.DataFrame) -> str:
    """Ask the local model to summarize the result in plain English."""
    import ollama

    preview = df.head(10).to_string(index=False)
    response = ollama.chat(
        model=MODEL_NAME,
        messages=[
            {"role": "system", "content": "You are a data analyst. Summarize this query "
                                           "result in 1-3 plain-English sentences for a "
                                           "business stakeholder. Be specific and cite numbers."},
            {"role": "user", "content": f"Question: {question}\n\nResult:\n{preview}"},
        ],
        options={"temperature": 0.2},
    )
    return response["message"]["content"].strip()


def ask(question: str, db_path: str = "telecom.duckdb") -> dict:
    """
    Full pipeline: question -> SQL -> execute -> summarize.
    Returns dict with keys: sql, data (DataFrame), answer (str)
    """
    sql = _generate_sql(question)

    if FORBIDDEN_PATTERN.search(sql):
        raise ValueError(f"Generated SQL contained a forbidden statement, refusing to execute:\n{sql}")
    if not sql.strip().upper().startswith("SELECT") and not sql.strip().upper().startswith("WITH"):
        raise ValueError(f"Generated SQL did not start with SELECT/WITH, refusing to execute:\n{sql}")

    con = duckdb.connect(db_path, read_only=True)
    try:
        df = con.execute(sql).df()
    finally:
        con.close()

    answer = _summarize(question, df)
    return {"sql": sql, "data": df, "answer": answer}


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python agent/nl_to_sql_agent.py \"your question here\"")
        sys.exit(1)

    q = " ".join(sys.argv[1:])
    db = str(Path(__file__).parent.parent / "telecom.duckdb")

    print(f"Question: {q}\n")
    result = ask(q, db_path=db)
    print("Generated SQL:")
    print(result["sql"])
    print("\nResult:")
    print(result["data"].to_string(index=False))
    print("\nAnswer:")
    print(result["answer"])
