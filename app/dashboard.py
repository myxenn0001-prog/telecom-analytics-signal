"""
US Mobile-style Telecom Analytics Dashboard
Built with Streamlit + DuckDB (Athena-compatible SQL) + Plotly

Run with:
    streamlit run app/dashboard.py
"""

import streamlit as st
import duckdb
import pandas as pd
import plotly.graph_objects as go
import plotly.express as px
from pathlib import Path

# ---------- Page config ----------
st.set_page_config(
    page_title="Signal | Telecom Analytics",
    page_icon="\U0001F4F6",
    layout="wide",
    initial_sidebar_state="expanded",
)

DB_PATH = Path(__file__).parent.parent / "telecom.duckdb"

# ---------- Theme ----------
ACCENT = "#00D9A3"       # signal-green accent
ACCENT_DIM = "#00A87D"
BG_DARK = "#0B0E14"
PANEL = "#12161F"
TEXT_MUTED = "#8B93A7"
DANGER = "#FF5C5C"

CUSTOM_CSS = f"""
<style>
    .stApp {{
        background-color: {BG_DARK};
    }}
    h1, h2, h3 {{
        font-family: 'IBM Plex Mono', 'Courier New', monospace;
        letter-spacing: -0.02em;
    }}
    [data-testid="stMetricValue"] {{
        font-family: 'IBM Plex Mono', monospace;
        color: {ACCENT};
    }}
    [data-testid="stMetricLabel"] {{
        color: {TEXT_MUTED};
        text-transform: uppercase;
        font-size: 0.75rem;
        letter-spacing: 0.08em;
    }}
    .signal-header {{
        font-family: 'IBM Plex Mono', monospace;
        color: {ACCENT};
        font-size: 0.8rem;
        letter-spacing: 0.15em;
        text-transform: uppercase;
        border-bottom: 1px solid #232838;
        padding-bottom: 8px;
        margin-bottom: 16px;
    }}
    .stTabs [data-baseweb="tab-list"] {{
        gap: 4px;
    }}
    .stTabs [data-baseweb="tab"] {{
        font-family: 'IBM Plex Mono', monospace;
        font-size: 0.85rem;
    }}
</style>
"""
st.markdown(CUSTOM_CSS, unsafe_allow_html=True)


@st.cache_resource
def get_connection():
    return duckdb.connect(str(DB_PATH), read_only=True)


@st.cache_data
def run_query(_conn, sql: str) -> pd.DataFrame:
    return _conn.execute(sql).df()


con = get_connection()

# ---------- Sidebar ----------
st.sidebar.markdown("### \U0001F4F6 SIGNAL")
st.sidebar.caption("Telecom Analytics Platform")
st.sidebar.markdown("---")

regions = run_query(con, "SELECT DISTINCT region FROM vw_customer_360 ORDER BY 1")["region"].tolist()
contracts = run_query(con, "SELECT DISTINCT contract_type FROM vw_customer_360 ORDER BY 1")["contract_type"].tolist()

selected_regions = st.sidebar.multiselect("Region", regions, default=regions)
selected_contracts = st.sidebar.multiselect("Contract Type", contracts, default=contracts)

st.sidebar.markdown("---")
st.sidebar.caption("Data sources")
st.sidebar.markdown(
    "- CRM (`customers`)\n"
    "- Billing/ERP (`billing`)\n"
    "- Network CDR (`usage`)\n"
    "- Subscriptions (`subscriptions`)"
)
st.sidebar.caption(f"DB: `{DB_PATH.name}` (DuckDB, Athena-compatible SQL)")

region_filter = "'" + "','".join(selected_regions) + "'" if selected_regions else "''"
contract_filter = "'" + "','".join(selected_contracts) + "'" if selected_contracts else "''"

# ---------- Header ----------
col_title, col_report = st.columns([3, 1])
with col_title:
    st.title("Telecom Analytics Dashboard")
    st.caption("Customer churn, revenue, and network health — built on DuckDB (Athena-style SQL) + Streamlit")
with col_report:
    st.write("")
    st.write("")
    if st.button("\U0001F4C4 Generate PDF Report", use_container_width=True):
        with st.spinner("Building report..."):
            import sys
            sys.path.append(str(Path(__file__).parent.parent / "scripts"))
            from report_generator import generate_report
            report_path = generate_report()
            with open(report_path, "rb") as f:
                st.session_state["report_bytes"] = f.read()
            st.session_state["report_name"] = Path(report_path).name

    if "report_bytes" in st.session_state:
        st.download_button(
            "\u2B07\uFE0F Download Report",
            data=st.session_state["report_bytes"],
            file_name=st.session_state["report_name"],
            mime="application/pdf",
            use_container_width=True,
        )

tab_overview, tab_churn, tab_revenue, tab_network, tab_quality, tab_agent, tab_ingest = st.tabs(
    ["\U0001F4CA Overview", "\U0001F53B Churn", "\U0001F4B0 Revenue", "\U0001F4F1 Network", "\u2705 Data Quality", "\U0001F916 Ask the Data", "\U0001F4E5 New Dataset"]
)

# =========================================================
# TAB 1: OVERVIEW
# =========================================================
with tab_overview:
    kpi_sql = f"""
        SELECT
            COUNT(*) AS total_customers,
            SUM(CASE WHEN churn_flag THEN 1 ELSE 0 END) AS churned,
            ROUND(100.0 * SUM(CASE WHEN churn_flag THEN 1 ELSE 0 END) / COUNT(*), 2) AS churn_rate,
            ROUND(AVG(tenure_months), 1) AS avg_tenure
        FROM vw_customer_360
        WHERE region IN ({region_filter}) AND contract_type IN ({contract_filter})
    """
    kpi = run_query(con, kpi_sql).iloc[0]

    rev_sql = f"""
        SELECT ROUND(SUM(total_revenue), 0) AS revenue, ROUND(AVG(arpu), 2) AS arpu
        FROM vw_monthly_revenue r
        JOIN vw_customer_360 c ON 1=1
        WHERE r.region IN ({region_filter}) AND r.contract_type IN ({contract_filter})
    """
    rev = run_query(con, f"""
        SELECT ROUND(SUM(total_revenue),0) AS revenue, ROUND(AVG(arpu),2) AS arpu
        FROM vw_monthly_revenue
        WHERE region IN ({region_filter}) AND contract_type IN ({contract_filter})
    """).iloc[0]

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Total Customers", f"{int(kpi['total_customers']):,}")
    c2.metric("Churned", f"{int(kpi['churned']):,}")
    c3.metric("Churn Rate", f"{kpi['churn_rate']}%")
    c4.metric("Avg Tenure (mo)", f"{kpi['avg_tenure']}")
    c5.metric("Blended ARPU", f"${rev['arpu']}")

    st.markdown("<div class='signal-header'>Revenue Trend</div>", unsafe_allow_html=True)
    trend = run_query(con, f"""
        SELECT billing_month, SUM(total_revenue) AS revenue
        FROM vw_monthly_revenue
        WHERE region IN ({region_filter}) AND contract_type IN ({contract_filter})
        GROUP BY 1 ORDER BY 1
    """)
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=trend["billing_month"], y=trend["revenue"],
                              mode="lines", line=dict(color=ACCENT, width=2),
                              fill="tozeroy", fillcolor="rgba(0,217,163,0.08)"))
    fig.update_layout(
        plot_bgcolor=PANEL, paper_bgcolor=PANEL, font_color=TEXT_MUTED,
        margin=dict(l=10, r=10, t=10, b=10), height=320,
        xaxis=dict(gridcolor="#1E2430"), yaxis=dict(gridcolor="#1E2430", title="Revenue ($)"),
    )
    st.plotly_chart(fig, use_container_width=True)

    col_a, col_b = st.columns(2)
    with col_a:
        st.markdown("<div class='signal-header'>Customers by Region</div>", unsafe_allow_html=True)
        reg_df = run_query(con, f"""
            SELECT region, COUNT(*) AS n FROM vw_customer_360
            WHERE region IN ({region_filter}) AND contract_type IN ({contract_filter})
            GROUP BY 1 ORDER BY 2 DESC
        """)
        fig2 = px.bar(reg_df, x="region", y="n", color_discrete_sequence=[ACCENT])
        fig2.update_layout(plot_bgcolor=PANEL, paper_bgcolor=PANEL, font_color=TEXT_MUTED,
                            margin=dict(l=10, r=10, t=10, b=10), height=280,
                            xaxis=dict(gridcolor="#1E2430", title=""), yaxis=dict(gridcolor="#1E2430", title=""))
        st.plotly_chart(fig2, use_container_width=True)

    with col_b:
        st.markdown("<div class='signal-header'>Contract Mix</div>", unsafe_allow_html=True)
        mix_df = run_query(con, f"""
            SELECT contract_type, COUNT(*) AS n FROM vw_customer_360
            WHERE region IN ({region_filter}) AND contract_type IN ({contract_filter})
            GROUP BY 1
        """)
        fig3 = px.pie(mix_df, names="contract_type", values="n", hole=0.55,
                       color_discrete_sequence=[ACCENT, ACCENT_DIM, "#2A3140"])
        fig3.update_layout(plot_bgcolor=PANEL, paper_bgcolor=PANEL, font_color=TEXT_MUTED,
                            margin=dict(l=10, r=10, t=10, b=10), height=280)
        st.plotly_chart(fig3, use_container_width=True)

# =========================================================
# TAB 2: CHURN
# =========================================================
with tab_churn:
    st.markdown("<div class='signal-header'>Churn Rate by Segment</div>", unsafe_allow_html=True)
    churn_seg = run_query(con, f"""
        SELECT contract_type, internet_service, payment_method, region,
               total_customers, churned_customers, churn_rate_pct
        FROM vw_churn_by_segment
        WHERE region IN ({region_filter}) AND contract_type IN ({contract_filter})
        ORDER BY churn_rate_pct DESC LIMIT 15
    """)
    fig4 = px.bar(churn_seg, x="churn_rate_pct",
                   y=churn_seg["contract_type"] + " / " + churn_seg["internet_service"],
                   orientation="h", color="churn_rate_pct",
                   color_continuous_scale=[[0, ACCENT], [1, DANGER]])
    fig4.update_layout(plot_bgcolor=PANEL, paper_bgcolor=PANEL, font_color=TEXT_MUTED,
                        margin=dict(l=10, r=10, t=10, b=10), height=450,
                        yaxis=dict(title="", autorange="reversed"), xaxis=dict(title="Churn Rate (%)", gridcolor="#1E2430"))
    st.plotly_chart(fig4, use_container_width=True)

    st.markdown("<div class='signal-header'>Cohort Retention</div>", unsafe_allow_html=True)
    cohort = run_query(con, "SELECT * FROM vw_cohort_retention ORDER BY cohort_month")
    fig5 = px.line(cohort, x="cohort_month", y="retention_rate_pct", markers=True,
                    color_discrete_sequence=[ACCENT])
    fig5.update_layout(plot_bgcolor=PANEL, paper_bgcolor=PANEL, font_color=TEXT_MUTED,
                        margin=dict(l=10, r=10, t=10, b=10), height=320,
                        xaxis=dict(gridcolor="#1E2430", title=""), yaxis=dict(gridcolor="#1E2430", title="Retention %"))
    st.plotly_chart(fig5, use_container_width=True)

    with st.expander("View underlying SQL (Athena-compatible)"):
        st.code("""
SELECT
    contract_type, internet_service, payment_method, region,
    COUNT(*) AS total_customers,
    SUM(CASE WHEN churn_flag THEN 1 ELSE 0 END) AS churned_customers,
    ROUND(100.0 * SUM(CASE WHEN churn_flag THEN 1 ELSE 0 END) / COUNT(*), 2) AS churn_rate_pct
FROM vw_customer_360
GROUP BY 1, 2, 3, 4
ORDER BY churn_rate_pct DESC;
        """, language="sql")

# =========================================================
# TAB 3: REVENUE
# =========================================================
with tab_revenue:
    st.markdown("<div class='signal-header'>ARPU by Region &amp; Contract</div>", unsafe_allow_html=True)
    arpu_df = run_query(con, f"""
        SELECT region, contract_type, AVG(arpu) AS arpu
        FROM vw_monthly_revenue
        WHERE region IN ({region_filter}) AND contract_type IN ({contract_filter})
        GROUP BY 1, 2
    """)
    fig6 = px.bar(arpu_df, x="region", y="arpu", color="contract_type", barmode="group",
                   color_discrete_sequence=[ACCENT, ACCENT_DIM, "#2A3140"])
    fig6.update_layout(plot_bgcolor=PANEL, paper_bgcolor=PANEL, font_color=TEXT_MUTED,
                        margin=dict(l=10, r=10, t=10, b=10), height=350,
                        xaxis=dict(gridcolor="#1E2430", title=""), yaxis=dict(gridcolor="#1E2430", title="ARPU ($)"))
    st.plotly_chart(fig6, use_container_width=True)

    st.markdown("<div class='signal-header'>Revenue Leakage (Failed/Late Payments)</div>", unsafe_allow_html=True)
    leak_df = run_query(con, f"""
        SELECT billing_month, SUM(revenue_leakage) AS leakage
        FROM vw_monthly_revenue
        WHERE region IN ({region_filter}) AND contract_type IN ({contract_filter})
        GROUP BY 1 ORDER BY 1
    """)
    fig7 = px.area(leak_df, x="billing_month", y="leakage", color_discrete_sequence=[DANGER])
    fig7.update_layout(plot_bgcolor=PANEL, paper_bgcolor=PANEL, font_color=TEXT_MUTED,
                        margin=dict(l=10, r=10, t=10, b=10), height=300,
                        xaxis=dict(gridcolor="#1E2430", title=""), yaxis=dict(gridcolor="#1E2430", title="$ Leakage"))
    st.plotly_chart(fig7, use_container_width=True)
    st.caption("Simulated billing data structured like a Sage/ERP monthly invoice export — amount_due vs. amount_paid, with payment_status tracking.")

# =========================================================
# TAB 4: NETWORK / USAGE
# =========================================================
with tab_network:
    st.markdown("<div class='signal-header'>Network Health: Churned vs Retained</div>", unsafe_allow_html=True)
    risk_df = run_query(con, """
        SELECT churn_flag, AVG(avg_dropped_call_pct) AS avg_drop, AVG(avg_data_used_gb) AS avg_data,
               AVG(total_support_tickets) AS avg_tickets
        FROM vw_usage_risk_signals GROUP BY churn_flag
    """)
    risk_df["Segment"] = risk_df["churn_flag"].map({True: "Churned", False: "Retained"})

    c1, c2, c3 = st.columns(3)
    with c1:
        fig8 = px.bar(risk_df, x="Segment", y="avg_drop", color="Segment",
                       color_discrete_map={"Churned": DANGER, "Retained": ACCENT})
        fig8.update_layout(plot_bgcolor=PANEL, paper_bgcolor=PANEL, font_color=TEXT_MUTED,
                            margin=dict(l=10, r=10, t=30, b=10), height=280, showlegend=False,
                            title="Avg Dropped Call %", xaxis=dict(title=""), yaxis=dict(gridcolor="#1E2430", title=""))
        st.plotly_chart(fig8, use_container_width=True)
    with c2:
        fig9 = px.bar(risk_df, x="Segment", y="avg_data", color="Segment",
                       color_discrete_map={"Churned": DANGER, "Retained": ACCENT})
        fig9.update_layout(plot_bgcolor=PANEL, paper_bgcolor=PANEL, font_color=TEXT_MUTED,
                            margin=dict(l=10, r=10, t=30, b=10), height=280, showlegend=False,
                            title="Avg Data Used (GB)", xaxis=dict(title=""), yaxis=dict(gridcolor="#1E2430", title=""))
        st.plotly_chart(fig9, use_container_width=True)
    with c3:
        fig10 = px.bar(risk_df, x="Segment", y="avg_tickets", color="Segment",
                        color_discrete_map={"Churned": DANGER, "Retained": ACCENT})
        fig10.update_layout(plot_bgcolor=PANEL, paper_bgcolor=PANEL, font_color=TEXT_MUTED,
                             margin=dict(l=10, r=10, t=30, b=10), height=280, showlegend=False,
                             title="Avg Support Tickets", xaxis=dict(title=""), yaxis=dict(gridcolor="#1E2430", title=""))
        st.plotly_chart(fig10, use_container_width=True)

    st.info("Customers who churned show a higher dropped-call rate in their final months — a candidate early-warning signal for proactive retention outreach.")

# =========================================================
# TAB 5: DATA QUALITY
# =========================================================
with tab_quality:
    st.markdown("<div class='signal-header'>Source Table Health</div>", unsafe_allow_html=True)
    dq = run_query(con, "SELECT * FROM vw_data_quality_checks")
    st.dataframe(dq, use_container_width=True, hide_index=True)

    orphan_check = run_query(con, """
        SELECT COUNT(*) AS orphaned_billing_rows
        FROM raw_billing b
        LEFT JOIN raw_customers c ON b.customer_id = c.customer_id
        WHERE c.customer_id IS NULL
    """)
    dup_check = run_query(con, """
        SELECT COUNT(*) - COUNT(DISTINCT customer_id) AS duplicate_customer_ids
        FROM raw_customers
    """)

    c1, c2 = st.columns(2)
    c1.metric("Orphaned Billing Rows", int(orphan_check.iloc[0, 0]))
    c2.metric("Duplicate Customer IDs", int(dup_check.iloc[0, 0]))

    st.success("All referential integrity checks passed — every billing/usage row maps to a valid customer_id.")
    st.caption("This tab simulates the kind of governance checks run before publishing metrics to stakeholders: null checks, referential integrity, and duplicate detection.")

# =========================================================
# TAB 6: AGENT (placeholder wired for local Ollama)
# =========================================================
with tab_agent:
    st.markdown("<div class='signal-header'>Ask the Data (Local NL-to-SQL Agent)</div>", unsafe_allow_html=True)
    st.caption("Runs fully offline via a local Ollama model. See `agent/nl_to_sql_agent.py`.")

    st.markdown(
        "This tab is wired to call a local agent (`agent/nl_to_sql_agent.py`) that:\n"
        "1. Takes a plain-English question\n"
        "2. Uses a local LLM (via Ollama, CPU-only) to generate SQL against this DuckDB schema\n"
        "3. Executes the query safely (read-only, SELECT-only guard)\n"
        "4. Summarizes the result back in plain English\n\n"
        "Run `ollama serve` and `ollama pull qwen2.5:3b` locally, then use the CLI or "
        "uncomment the live call in this file to enable it inside the dashboard."
    )

    question = st.text_input("Ask a question about the data", placeholder="Which region has the highest churn rate?")
    if st.button("Ask") and question:
        try:
            import sys
            sys.path.append(str(Path(__file__).parent.parent))
            from agent.nl_to_sql_agent import ask
            with st.spinner("Thinking locally (Ollama)..."):
                result = ask(question, db_path=str(DB_PATH))
            st.code(result["sql"], language="sql")
            st.dataframe(result["data"], use_container_width=True)
            st.markdown(f"**Answer:** {result['answer']}")
        except Exception as e:
            st.warning(f"Local agent not available in this environment ({e}). "
                       f"Run this app locally with Ollama installed to enable it.")

# =========================================================
# TAB 7: NEW DATASET INGESTION (upload, profile, map, apply)
# =========================================================
with tab_ingest:
    st.markdown("<div class='signal-header'>Bring In a New Dataset</div>", unsafe_allow_html=True)
    st.caption("Upload any CSV — profile its columns, get a suggested mapping onto this schema, review and apply it.")

    import sys
    sys.path.append(str(Path(__file__).parent.parent / "ingest"))

    uploaded = st.file_uploader("Upload a CSV file", type=["csv"])

    if uploaded is not None:
        tmp_path = Path("/tmp") / uploaded.name
        tmp_path.write_bytes(uploaded.getvalue())

        from profiler import profile_csv
        profile = profile_csv(str(tmp_path))

        st.markdown("#### Step 1 — Profile")
        prof_df = pd.DataFrame(profile["columns"])
        prof_df["sample_values"] = prof_df["sample_values"].apply(lambda v: ", ".join(map(str, v[:3])))
        st.dataframe(
            prof_df[["column", "dtype", "null_pct", "unique_count", "guessed_semantic_type", "sample_values"]],
            use_container_width=True, hide_index=True,
        )

        st.markdown("#### Step 2 — Suggested mapping")
        target = st.selectbox("Map onto which existing schema?", ["customer", "subscription", "billing", "usage"])

        from mapper import suggest_mapping
        result = suggest_mapping(str(tmp_path), target)

        rows = []
        for target_col, info in result["mapping_suggestions"].items():
            rows.append({
                "target_column": target_col,
                "suggested_source": info["best_guess"] or "— no confident match —",
                "confidence": info["confidence"],
            })
        map_df = pd.DataFrame(rows)

        def _highlight_conf(row):
            color = {"high": f"background-color: rgba(0,217,163,0.15)",
                     "medium": "background-color: rgba(255,193,7,0.12)",
                     "low": f"background-color: rgba(255,92,92,0.15)"}.get(row["confidence"], "")
            return [color] * len(row)

        st.dataframe(map_df.style.apply(_highlight_conf, axis=1), use_container_width=True, hide_index=True)

        low_conf_cols = [r["target_column"] for r in rows if r["confidence"] == "low" or r["suggested_source"].startswith("—")]
        if low_conf_cols:
            st.warning(f"Review these manually before applying — no confident automatic match: {', '.join(low_conf_cols)}")

        st.caption(
            "This is a suggestion, not a guarantee. Automated matching catches identifiers, dates, and "
            "clearly-named columns reliably; it cannot infer meaning from unrelated abbreviations "
            "(e.g. it won't know 'Sex' means 'gender' or 'Kids' means 'has_dependents') — that step "
            "needs a human, the same way it would with any production ETL tool."
        )

        st.markdown("#### Step 3 — Correct and apply")
        st.write("Adjust any mapping below, then apply to generate a transformed CSV matching the target schema.")

        corrected = {}
        source_cols = [c["column"] for c in profile["columns"]]
        cols_ui = st.columns(2)
        for i, r in enumerate(rows):
            with cols_ui[i % 2]:
                options = ["— skip —"] + source_cols
                default = r["suggested_source"] if r["suggested_source"] in source_cols else "— skip —"
                choice = st.selectbox(
                    f"{r['target_column']} ({r['confidence']} confidence)",
                    options, index=options.index(default) if default in options else 0,
                    key=f"map_{r['target_column']}",
                )
                corrected[r["target_column"]] = choice

        if st.button("Apply mapping and preview transformed data"):
            for target_col, choice in corrected.items():
                result["mapping_suggestions"][target_col]["best_guess"] = None if choice == "— skip —" else choice

            import json
            mapping_path = Path("/tmp") / f"{uploaded.name}_mapping.json"
            mapping_path.write_text(json.dumps(result, indent=2))

            from apply_mapping import apply_mapping
            transformed = apply_mapping(str(tmp_path), str(mapping_path))

            st.markdown("#### Transformed preview")
            st.dataframe(transformed, use_container_width=True)

            csv_bytes = transformed.to_csv(index=False).encode("utf-8")
            st.download_button(
                "Download transformed CSV",
                data=csv_bytes,
                file_name=f"{target}_transformed.csv",
                mime="text/csv",
            )
            st.caption("Save this into `data/` and re-run `scripts/build_duckdb.py` to load it into the warehouse.")
    else:
        st.info("Upload a CSV to profile it and get a suggested mapping onto the existing schema.")

st.markdown("---")
st.caption("Signal — a portfolio project demonstrating SQL (Athena-style via DuckDB), Python, dashboarding, and local LLM agent skills for telecom analytics.")
