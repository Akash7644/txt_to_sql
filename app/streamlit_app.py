"""Executive-grade Streamlit + Plotly UI for the Text-to-SQL Analytics Agent.

Run locally:
    streamlit run app/streamlit_app.py
"""

from __future__ import annotations

import html
import os

import pandas as pd
import plotly.express as px
import requests
import sqlglot
import streamlit as st

API_URL = os.getenv("AGENT_API_URL", "http://127.0.0.1:8000")

st.set_page_config(
    page_title="Olist Copilot • Text-to-SQL",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

# --- Executive Dark SaaS Theme CSS ---
st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap');

    html, body, [class*="css"] {
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
    }
    .stApp {
        background: radial-gradient(circle at 12% 8%, rgba(16, 185, 129, 0.08), transparent 35%),
                    radial-gradient(circle at 88% 12%, rgba(56, 189, 248, 0.07), transparent 38%),
                    #0b0f17;
    }
    section[data-testid="stSidebar"] {
        background-color: #0f1522;
        border-right: 1px solid rgba(255, 255, 255, 0.07);
    }
    .block-container {
        padding-top: 1.8rem;
        padding-bottom: 3rem;
        max-width: 1220px;
    }
    .brand-pill {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        padding: 4px 11px;
        border-radius: 999px;
        font-size: 0.72rem;
        font-weight: 600;
        letter-spacing: 0.06em;
        text-transform: uppercase;
        color: #34d399;
        background: rgba(16, 185, 129, 0.12);
        border: 1px solid rgba(16, 185, 129, 0.28);
        margin-bottom: 0.65rem;
    }
    .hero-title {
        font-size: 2.35rem;
        font-weight: 700;
        letter-spacing: -0.03em;
        line-height: 1.15;
        background: linear-gradient(90deg, #f8fafc 0%, #cbd5e1 100%);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        margin-bottom: 0.35rem;
    }
    .hero-sub {
        color: #94a3b8;
        font-size: 0.98rem;
        margin-bottom: 1.4rem;
    }
    .kpi-card {
        background: rgba(15, 23, 42, 0.72);
        border: 1px solid rgba(148, 163, 184, 0.14);
        border-radius: 14px;
        padding: 0.85rem 1.05rem;
        backdrop-filter: blur(8px);
    }
    .kpi-label {
        font-size: 0.70rem;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.08em;
        color: #64748b;
        margin-bottom: 0.25rem;
    }
    .kpi-value {
        font-size: 1.3rem;
        font-weight: 700;
        color: #f1f5f9;
        letter-spacing: -0.01em;
    }
    .badge-answer { color: #34d399; }
    .badge-clarify { color: #60a5fa; }
    .badge-refuse { color: #fbbf24; }

    .insight-card {
        background: linear-gradient(135deg, rgba(16, 185, 129, 0.10), rgba(14, 165, 233, 0.05));
        border: 1px solid rgba(16, 185, 129, 0.28);
        border-left: 4px solid #10b981;
        border-radius: 12px;
        padding: 1.05rem 1.3rem;
        margin: 1rem 0 1.2rem 0;
        color: #e2e8f0;
        line-height: 1.65;
        font-size: 0.98rem;
    }
    .insight-card.clarify {
        background: rgba(59, 130, 246, 0.09);
        border-color: rgba(59, 130, 246, 0.30);
        border-left-color: #3b82f6;
    }
    .insight-card.refuse {
        background: rgba(245, 158, 11, 0.09);
        border-color: rgba(245, 158, 11, 0.30);
        border-left-color: #f59e0b;
    }
    .insight-tag {
        font-size: 0.70rem;
        font-weight: 700;
        text-transform: uppercase;
        letter-spacing: 0.08em;
        color: #34d399;
        margin-bottom: 0.3rem;
    }
    .insight-tag.clarify { color: #60a5fa; }
    .insight-tag.refuse { color: #fbbf24; }

    div[data-baseweb="input"] input {
        background-color: rgba(15, 23, 42, 0.85) !important;
        border-radius: 10px !important;
        padding: 0.7rem 0.9rem !important;
        font-size: 0.97rem !important;
    }
    .stButton > button[kind="primary"] {
        background: linear-gradient(135deg, #10b981 0%, #059669 100%);
        border: none;
        border-radius: 10px;
        font-weight: 600;
        padding: 0.6rem 1rem;
        box-shadow: 0 4px 16px rgba(16, 185, 129, 0.25);
    }
    .stButton > button[kind="primary"]:hover {
        filter: brightness(1.08);
    }
    code, pre {
        font-family: 'JetBrains Mono', monospace !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


def _format_sql(sql: str) -> str:
    try:
        return sqlglot.transpile(sql, read="mysql", write="mysql", pretty=True)[0]
    except Exception:
        return sql


def _render_kpi(col, label: str, value: str, value_class: str = "") -> None:
    cls = f"kpi-value {value_class}".strip()
    col.markdown(
        f'<div class="kpi-card"><div class="kpi-label">{html.escape(label)}</div>'
        f'<div class="{cls}">{html.escape(value)}</div></div>',
        unsafe_allow_html=True,
    )


if "history" not in st.session_state:
    st.session_state["history"] = []

SAMPLE_QUESTIONS = [
    "List the top 10 product categories by delivered revenue.",
    "Show monthly delivered revenue ordered chronologically.",
    "What is the total revenue from delivered orders?",
    "What is the late order rate by customer state for states with at least 100 delivered orders?",
    "What was our net profit margin last quarter?",
]

with st.sidebar:
    st.markdown("### Olist Analytics Copilot")
    st.caption("Safe Text-to-SQL • ~100K Orders (2016–2018)")
    st.divider()

    st.markdown("##### Agent Configuration")
    mode = st.selectbox("Pipeline mode", ["v4_repair", "v3_examples", "v2_retrieval"], index=0)
    include_explanation = st.checkbox("Row-grounded explanation", value=True)
    st.divider()

    st.markdown("##### Quick Prompts")
    for q in SAMPLE_QUESTIONS:
        if st.button(q, use_container_width=True, key=f"sample_{q[:18]}"):
            st.session_state["question_input"] = q

    if st.session_state["history"]:
        st.divider()
        st.markdown("##### Recent Queries")
        for idx, item in enumerate(reversed(st.session_state["history"][-5:])):
            label = item["question"][:42] + ("..." if len(item["question"]) > 42 else "")
            if st.button(f"↩ {label}", use_container_width=True, key=f"hist_{idx}"):
                st.session_state["last_result"] = item["result"]
                st.session_state["question_input"] = item["question"]

    st.divider()
    st.caption("🔒 Read-only MySQL • `sqlglot` AST allowlist • 10s timeout • `LIMIT 1000`")

# --- Hero Header ---
st.markdown('<div class="brand-pill">● Live • Read-Only Guardrails Active</div>', unsafe_allow_html=True)
st.markdown('<div class="hero-title">Text-to-SQL Analytics Agent</div>', unsafe_allow_html=True)
st.markdown(
    '<div class="hero-sub">Ask business questions in plain English over the Olist e-commerce star schema. '
    'Every query is AST-validated, read-only, and answered strictly from returned rows.</div>',
    unsafe_allow_html=True,
)

# --- Search bar ---
input_col, btn_col = st.columns([5.2, 1], vertical_alignment="bottom")
with input_col:
    question = st.text_input(
        "Ask a business question",
        key="question_input",
        placeholder="Ask anything... e.g., List the top 10 product categories by delivered revenue.",
        label_visibility="collapsed",
    )
with btn_col:
    run_clicked = st.button("Ask Agent", type="primary", use_container_width=True, disabled=not question.strip())

if run_clicked:
    with st.spinner("Routing → retrieving context → validating SQL → querying MySQL..."):
        try:
            r = requests.post(
                f"{API_URL}/ask",
                json={
                    "question": question.strip(),
                    "mode": mode,
                    "include_explanation": include_explanation,
                },
                timeout=60,
            )
            r.raise_for_status()
            res_json = r.json()
            st.session_state["last_result"] = res_json
            st.session_state["history"].append({"question": question.strip(), "result": res_json})
        except Exception as exc:
            st.error(f"API request failed: {exc}")
            st.stop()

data = st.session_state.get("last_result")
if data:
    action = data["action"].lower()
    badge_cls = f"badge-{action}" if action in {"answer", "clarify", "refuse"} else ""

    # --- KPI Strip ---
    c1, c2, c3, c4 = st.columns(4)
    _render_kpi(c1, "Action", action.upper(), badge_cls)
    _render_kpi(c2, "Latency", f"{data['latency_ms']:.0f} ms")
    _render_kpi(c3, "SQL Retries", str(data["retries"]))
    _render_kpi(c4, "Rows Returned", f"{data['row_count']:,}")

    # --- Grounded Insight Card (HTML escaped so `$` never triggers broken KaTeX!) ---
    safe_msg = html.escape(data["message"])
    if action == "clarify":
        st.markdown(
            f'<div class="insight-card clarify"><div class="insight-tag clarify">Clarification Needed</div>{safe_msg}</div>',
            unsafe_allow_html=True,
        )
    elif action == "refuse":
        st.markdown(
            f'<div class="insight-card refuse"><div class="insight-tag refuse">Out of Scope for Dataset</div>{safe_msg}</div>',
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            f'<div class="insight-card"><div class="insight-tag">Grounded Insight</div>{safe_msg}</div>',
            unsafe_allow_html=True,
        )

    # --- Tabbed Results ---
    rows = data.get("rows") or []
    columns = data.get("columns") or []
    sql_text = data.get("sql")

    tab_chart, tab_table, tab_sql = st.tabs(["📈 Visualization", "🗂️ Data Table", "🔍 Validated SQL"])

    with tab_chart:
        if rows and columns:
            df = pd.DataFrame(rows, columns=columns)
            num_cols = df.select_dtypes(include="number").columns.tolist()
            if len(df) >= 2 and num_cols:
                y_col = num_cols[0]
                x_col = next((c for c in df.columns if c != y_col), None)
                if x_col:
                    default_idx = 1 if any(k in x_col.lower() for k in ("month", "quarter", "year", "date")) else 0
                    chart_type = st.radio(
                        "Chart style",
                        ["Bar", "Line", "Horizontal Bar"],
                        index=default_idx,
                        horizontal=True,
                        label_visibility="collapsed",
                    )
                    plot_df = df.head(20) if chart_type != "Line" else df
                    if chart_type == "Line":
                        fig = px.line(plot_df, x=x_col, y=y_col, markers=True, template="plotly_dark")
                        fig.update_traces(line=dict(color="#10b981", width=3), marker=dict(size=7))
                    elif chart_type == "Horizontal Bar":
                        fig = px.bar(
                            plot_df.iloc[::-1], x=y_col, y=x_col, orientation="h",
                            template="plotly_dark", color=y_col, color_continuous_scale="Tealgrn",
                        )
                        fig.update_layout(coloraxis_showscale=False)
                    else:
                        fig = px.bar(
                            plot_df, x=x_col, y=y_col,
                            template="plotly_dark", color=y_col, color_continuous_scale="Tealgrn",
                        )
                        fig.update_layout(coloraxis_showscale=False)

                    fig.update_layout(
                        title=dict(text=f"{y_col} by {x_col}", font=dict(size=16, color="#f1f5f9")),
                        paper_bgcolor="rgba(0,0,0,0)",
                        plot_bgcolor="rgba(15,23,42,0.45)",
                        margin=dict(l=16, r=16, t=52, b=16),
                        xaxis=dict(gridcolor="rgba(148,163,184,0.12)"),
                        yaxis=dict(gridcolor="rgba(148,163,184,0.12)"),
                        height=410,
                    )
                    st.plotly_chart(fig, use_container_width=True)
            else:
                st.info("Single-row result — check the Data Table tab or the insight card above.")
        else:
            st.info("No chartable rows returned for this question.")

    with tab_table:
        if rows and columns:
            df = pd.DataFrame(rows, columns=columns)
            st.dataframe(df, use_container_width=True, hide_index=True)
            st.download_button(
                label="⬇ Download CSV",
                data=df.to_csv(index=False).encode("utf-8"),
                file_name="olist_query_results.csv",
                mime="text/csv",
            )
            if data.get("truncated"):
                st.caption("Showing the first 1,000 rows (safety limit).")
        else:
            st.info("No rows returned.")

    with tab_sql:
        if sql_text:
            st.caption("✅ Passed `sqlglot` AST validation • single `SELECT` • approved tables only")
            st.code(_format_sql(sql_text), language="sql")
        else:
            st.info("No SQL was executed for this request.")
else:
    st.markdown(
        '<div class="kpi-card" style="text-align:center; padding: 2.2rem 1.5rem; margin-top: 1.5rem;">'
        '<div style="font-size:1.05rem; font-weight:600; color:#e2e8f0; margin-bottom:0.35rem;">Ready to explore Olist data</div>'
        '<div style="font-size:0.9rem; color:#94a3b8;">Type a question above or pick a quick prompt from the sidebar to see validated SQL, charts, and row-grounded insights.</div>'
        '</div>',
        unsafe_allow_html=True,
    )
