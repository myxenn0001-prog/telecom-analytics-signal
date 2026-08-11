# Signal — Telecom Analytics Platform

A local, end-to-end analytics platform for a telecom business: multi-source data modeling, SQL analysis (Athena-compatible via DuckDB), an interactive Streamlit dashboard, automated data quality checks, and an offline local LLM agent for natural-language queries.

Built as a self-contained portfolio project simulating the data stack of a mobile carrier — customer, billing, and network usage data joined and analyzed the way a real analyst would.

## Why this project

This maps directly to a telecom Data Analyst role's core stack:

| Requirement | What's here |
|---|---|
| SQL / Amazon Athena | SQL views in `sql/`, written in Presto/Trino-compatible syntax, run locally via DuckDB (same dialect family as Athena) |
| Python (mandatory) | Data pipeline, transformation, and automation scripts in `scripts/` |
| Looker-style dashboarding | Interactive Streamlit dashboard in `app/` with KPI tracking, filters, and drill-downs |
| Sage / billing & finance data | Simulated ERP-style billing export (`billing.csv`) with invoice IDs, amounts due/paid, payment status |
| Data quality & governance | Automated referential-integrity and null/duplicate checks in `scripts/data_quality_checks.py` |
| Cross-functional reporting | Dashboard tabs organized the way stakeholders in product, finance, and support would consume them |

## Business questions this answers

The dashboard and SQL layer are built around the questions a telecom analyst is actually asked, not just generic charts:

- **Which customer segments churn most, and why?** (contract type, internet service, payment method combinations)
- **What's driving revenue leakage?** (failed/late payments by month, region, contract type)
- **Is retention improving or declining across signup cohorts?** (cohort retention curve, window-function based)
- **What network conditions precede churn?** (dropped-call rate and support ticket volume rise in the 3 months before a customer leaves — a candidate early-warning signal)
- **Can a non-technical stakeholder self-serve an answer without waiting on an analyst?** (the local NL-to-SQL agent tab)

## Screenshots

_Add screenshots of the running dashboard here — Overview, Churn, and Revenue tabs are the most useful to show. Save images into a `screenshots/` folder and reference them like:_

```markdown
![Overview tab](screenshots/overview.png)
![Churn analysis](screenshots/churn.png)
![Revenue analysis](screenshots/revenue.png)

```

## PDF report

Click "Generate PDF Report" in the dashboard header to produce a 3-page stakeholder-ready PDF: KPIs, an executive summary, churn drivers, cohort retention, network health signals, and a data-quality appendix — the kind of deliverable an analyst sends to people who won't open a dashboard.

Can also be run standalone:

```bash
python scripts/report_generator.py --out reports/telecom_report.pdf
```

## Ingesting a new/unknown dataset

`ingest/` contains a 3-step toolkit for bringing in data from a different source (e.g. a real company's export) that won't match this schema out of the box:

```bash
cd ingest

# 1. Profile the new file — column types, nulls, guessed semantic type
python profiler.py path/to/new_data.csv

# 2. Suggest a column mapping onto an existing target schema
#    (targets: customer, subscription, billing, usage)
python mapper.py path/to/new_data.csv --target customer --out mapping.json

# 3. Review mapping.json by hand, correct any wrong guesses, then apply it
python apply_mapping.py path/to/new_data.csv mapping.json --into ../data/customers_new.csv
```

**Honest scope of this tool:** the mapper suggests matches using column-name similarity and semantic-type compatibility (numeric vs. date vs. boolean, etc.) — it reliably catches identifiers, dates in any common format, and columns with recognizable naming. It does **not** infer meaning from unrelated abbreviations (e.g. it won't automatically know a column called `Sex` maps to `gender`, or `Kids` maps to `has_dependents`) — no name-matching approach can do that reliably, and a tool that claimed otherwise would be misleading. Low-confidence and unmatched columns are flagged explicitly in the output for a human to correct before anything is loaded. This mirrors how production ETL tools (Fivetran, Airbyte, dbt) are actually built: automate the mechanical matching, keep a human in the loop for meaning.

## Architecture

```
Raw sources (simulated multi-system exports)
  ├── customers.csv       CRM
  ├── subscriptions.csv   Plan/contract system
  ├── billing.csv         Sage/ERP-style billing export
  └── usage.csv           Network CDR (call detail records)
        │
        ▼
  scripts/build_duckdb.py  →  telecom.duckdb (warehouse layer)
        │
        ├── vw_customer_360        (joined customer dimension)
        ├── vw_monthly_revenue     (revenue, ARPU, leakage by region/contract)
        ├── vw_churn_by_segment    (churn rate by segment)
        ├── vw_cohort_retention    (retention by signup cohort, window functions)
        ├── vw_usage_risk_signals  (network health vs. churn)
        └── vw_data_quality_checks (row counts, null checks)
        │
        ▼
  app/dashboard.py (Streamlit)          agent/nl_to_sql_agent.py (Ollama, local LLM)
  Interactive dashboard, 6 tabs         Natural-language → SQL → summary, fully offline
```

## Dataset

Built on the [IBM Telco Customer Churn dataset](https://github.com/IBM/telco-customer-churn-on-icp4d) (7,043 customers), extended into a realistic 4-table schema. The CSVs in `data/` are generated output, not hand-crafted — run `scripts/build_data_model.py` to regenerate them from the raw source at any time (this is the point: the pipeline is the deliverable, not the static files).

- **customers.csv** — CRM master data (demographics, tenure, region, signup date)
- **subscriptions.csv** — plan/contract details (contract type, services, payment method, churn flag)
- **billing.csv** — ~228K simulated monthly invoices (amount due/paid, payment status) — modeled after a Sage/ERP billing export
- **usage.csv** — ~228K simulated monthly network usage records (data/voice/SMS, dropped-call %, support tickets), with usage patterns that degrade in the months before churn — designed as an early-warning signal for the dashboard and agent to surface

## Dashboard

Run locally:

```bash
pip install -r requirements.txt
python scripts/build_data_model.py   # generates the 4 CSVs from the raw dataset
python scripts/build_duckdb.py       # builds telecom.duckdb + analytical views
streamlit run app/dashboard.py
```

Six tabs:

1. **Overview** — KPIs (customers, churn rate, ARPU), revenue trend, region/contract mix
2. **Churn** — churn rate by segment, cohort retention curve, underlying SQL shown inline
3. **Revenue** — ARPU by region/contract, revenue leakage from failed/late payments
4. **Network** — usage and network-health signals compared between churned and retained customers
5. **Data Quality** — live referential-integrity and null checks, rendered as a governance panel
6. **Ask the Data** — natural-language question box wired to the local LLM agent

## Local NL-to-SQL agent (offline, CPU-only)

`agent/nl_to_sql_agent.py` turns a plain-English question into SQL, runs it against the warehouse, and summarizes the result — using a small local model via [Ollama](https://ollama.com), no GPU required.

```bash
# one-time setup
ollama pull qwen2.5:3b     # ~2GB, runs fine on CPU
ollama serve                # usually starts automatically

# ask a question from the CLI
python agent/nl_to_sql_agent.py "Which region has the highest churn rate?"
```

The agent is read-only by design: generated SQL is checked against a blocklist (no `INSERT`/`UPDATE`/`DELETE`/`DROP`/etc.) and must start with `SELECT`/`WITH` before it's executed against the DuckDB warehouse.

## Data quality / governance

```bash
python scripts/data_quality_checks.py
```

Runs 7 automated checks (null keys, duplicate IDs, referential integrity across tables, value-range sanity checks) and exits non-zero on failure — designed to slot into a scheduled pipeline or CI step before dashboards are refreshed.

## Why DuckDB instead of Athena

Amazon Athena isn't practical to spin up for a local portfolio project (it requires an AWS account, S3, and Glue Catalog setup). DuckDB was chosen because:

- It uses the same SQL dialect family as Presto/Trino, which Athena runs on — window functions, CTEs, and aggregate syntax used here are portable to Athena with minimal changes
- It runs entirely locally with no cloud dependency, so the project is fully reproducible
- It's genuinely used in production analytics stacks as an embedded OLAP engine

The SQL in `scripts/build_duckdb.py` is written with Athena portability in mind and is annotated where relevant.

## Project structure

```
telecom_project/
├── data/                     generated CSVs (customers, subscriptions, billing, usage)
├── scripts/
│   ├── build_data_model.py   raw CSV → 4-table schema
│   ├── build_duckdb.py       loads DuckDB, creates analytical views
│   ├── data_quality_checks.py  governance checks
│   └── report_generator.py    generates the stakeholder PDF report
├── reports/                   generated PDF reports (gitignored, created on demand)
├── ingest/
│   ├── profiler.py             profiles any new CSV (types, nulls, semantic guesses)
│   ├── mapper.py                suggests a column mapping onto the existing schema
│   └── apply_mapping.py         applies a human-reviewed mapping, transforms the CSV
├── app/
│   └── dashboard.py           Streamlit dashboard
├── agent/
│   └── nl_to_sql_agent.py     local Ollama NL-to-SQL agent
├── telecom.duckdb             generated warehouse (after running build scripts)
├── requirements.txt
└── README.md
```

## Tech stack

Python · DuckDB (Athena-compatible SQL) · Streamlit · Plotly · Ollama (local LLM, CPU-only)
